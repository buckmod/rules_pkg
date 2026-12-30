"""Build a consumer through an aliased, local Buckmod dependency on Linux."""

import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parent


class PackageRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name) / "consumer"
        cls.work.mkdir()
        cls.launcher = Path(os.environ.get("BUCK2", TESTS / "buck2")).resolve()
        cls.addClassCleanup(
            subprocess.run, [cls.launcher, "kill"], cwd=cls.work, capture_output=True
        )
        shutil.copytree(
            REPO,
            cls.work / "vendor/pkg",
            ignore=shutil.ignore_patterns(
                ".git",
                "tests",
                "buck-out",
                ".buckconfig.local",
                "__pycache__",
                ".ruff_cache",
            ),
        )
        shutil.copy(REPO / ".buckconfig", cls.work / ".buckconfig")
        (cls.work / "MODULE.bzl").write_text(
            'module("consumer", dev_deps = {"pkg": local("vendor/pkg", package = "buckmod/rules_pkg")})\n'
        )
        (cls.work / "toolchains").mkdir()
        shutil.copy(TESTS / "toolchains.BUCK", cls.work / "toolchains/BUCK")
        shutil.copy(TESTS / "consumer.BUCK", cls.work / "BUCK")
        (cls.work / "core.cc").write_text("int core() { return 42; }\n")
        (cls.work / "wrapper.cc").write_text(
            "int core(); int answer() { return core(); }\n"
        )
        (cls.work / "main.cc").write_text(
            "int answer(); int main() { return answer() != 42; }\n"
        )
        (cls.work / "config").mkdir()
        (cls.work / "config/port").write_text("1234")
        (cls.work / "notice.txt").write_text("example")
        (cls.work / "message.txt").write_text("message")
        cls.buck("mod", "resolve")
        cls.buck("mod", "check")

    @classmethod
    def buck(cls, *args, error=None):
        if args[0] == "build":
            args = (*args, "-c", "cxx.compiler=" + os.getenv("CXX_COMPILER", "clang"))
        result = subprocess.run(
            [cls.launcher, *args],
            cwd=cls.work,
            check=False,
            capture_output=True,
            text=True,
        )
        if error is not None:
            if result.returncode == 0 or error not in result.stderr:
                raise AssertionError(result.stderr)
        elif result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout

    def build(self, *names):
        report = self.buck(
            "build",
            *("//:" + name for name in names),
            "--show-json-output",
        )
        targets = json.loads(report)
        return [self.work / targets["root//:" + name] for name in names]

    def test_release(self):
        bundle, symbols, minimal = self.build("bundle", "symbols", "minimal")
        self.assertEqual(
            [p.name for p in (minimal / "lib").iterdir()], ["libcore.so.7"]
        )
        self.assertEqual(bundle.name, "bundle.tar.gz")
        self.assertEqual(symbols.name, "debug.tar")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with tarfile.open(bundle) as archive:
                names = archive.getnames()
                self.assertEqual(len(names), len(set(names)))
                for member in archive:
                    self.assertEqual((member.uid, member.gid, member.mtime), (0, 0, 0))
                    self.assertTrue(member.isfile() or member.isdir())
                archive.extractall(root, filter="data")
            self.assertEqual((root / "etc/config/port").read_text(), "1234")
            self.assertEqual((root / "share/doc/NOTICE").read_text(), "example")
            resources = json.loads((root / "bin/server.resources.json").read_text())
            self.assertEqual(
                (root / "bin" / resources["readme"]).read_text(), "message"
            )
            self.assertEqual(
                {p.name for p in (root / "lib").iterdir()},
                {"libcore.so.7", "libwrapper.so"},
            )
            for exe in ["server", "client"]:
                subprocess.run([root / "bin" / exe], cwd=tmp, env={}, check=True)
            self.assertFalse(list(root.rglob("*.debuginfo")))
            with tarfile.open(symbols) as archive:
                archive.extractall(root, filter="data")
            for name in [
                "bin/server",
                "bin/client",
                "lib/libcore.so.7",
                "lib/libwrapper.so",
            ]:
                binary = root / name
                info = subprocess.check_output(
                    ["readelf", "-p", ".gnu_debuglink", binary]
                )
                matches = [
                    p
                    for p in (binary.parent / ".debug").iterdir()
                    if p.name.encode() in info
                ]
                self.assertEqual(len(matches), 1)
                self.assertIn(
                    b".debug_info",
                    subprocess.check_output(["objdump", "-h", matches[0]]),
                )

    def test_prebuilt(self):
        (minimal,) = self.build("minimal")
        vendor = self.work / "vendor.so"
        shutil.copyfile(minimal / "lib/libcore.so.7", vendor)
        with (self.work / "BUCK").open("a") as f:
            f.write("""
prebuilt_cxx_library(
    name = "vendor",
    shared_lib = "vendor.so",
    soname = "libcore.so.7",
    preferred_linkage = "shared",
)
cxx_binary(
    name = "importer",
    srcs = ["main.cc", "wrapper.cc"],
    deps = [":vendor"],
    link_style = "shared",
    linker_flags = ["-Wl,-rpath,$ORIGIN/../lib64"],
)
package_tree(
    name = "sdk",
    paths = {"bin/app": ":importer"},
    lib_dir = "lib64",
    split_debuginfo = True,
)
""")
        (tree,) = self.build("sdk")
        debug = (
            self.work
            / self.buck("build", "//:sdk[debuginfo]", "--show-simple-output").strip()
        )
        self.assertEqual(
            (tree / "lib64/libcore.so.7").read_bytes(), vendor.read_bytes()
        )
        self.assertFalse((debug / "lib64").exists())
        subprocess.run([tree / "bin/app"], env={}, check=True)

    def test_resources(self):
        message = self.work / "message.txt"
        self.addCleanup(message.write_text, message.read_text())
        (tree,) = self.build("release")
        resources = json.loads((tree / "bin/server.resources.json").read_text())
        readme = tree / "bin" / resources["readme"]
        self.assertFalse(readme.is_symlink())
        self.assertEqual(readme.read_text(), "message")
        message.write_text("new content")
        self.build("release")
        self.assertEqual(readme.read_text(), "new content")

    def test_data_only(self):
        # Identical directory contents must produce the same bytes regardless
        # of archive name, non-executable permissions or source timestamps.
        for name, mode in [("first", 0o600), ("second", 0o644)]:
            (self.work / name).mkdir()
            src = self.work / name / "data"
            src.write_text("value")
            src.chmod(mode)
            os.utime(src, (mode, mode))
            with (self.work / "BUCK").open("a") as f:
                f.write(
                    f'\npackage_tree(name = "{name}_tree", paths = {{"docs": "{name}"}})\n'
                )
                f.write(f'tar_archive(name = "{name}_pkg", src = ":{name}_tree")\n')
        first, second = self.build("first_pkg", "second_pkg")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        original = first.read_bytes()
        (self.work / "first/data").write_text("updated")
        changed, unchanged = self.build("first_pkg", "second_pkg")
        self.assertNotEqual(changed.read_bytes(), original)
        self.assertEqual(unchanged.read_bytes(), original)

    def test_bad_entries(self):
        for name, paths, error in [
            ("escape", {"../etc/passwd": "notice.txt"}, "relative package path"),
            ("absolute", {"/file": "notice.txt"}, "relative package path"),
            (
                "overlap",
                {"etc": "config", "etc/port": "notice.txt"},
                "overlapping package paths",
            ),
            (
                "two_providers",
                {"bin/server": ":server", "bin/other": ":other"},
                "Duplicate library",
            ),
            (
                "clash",
                {"bin/client": ":client", "lib/libcore.so.7": "notice.txt"},
                "conflicting package entries",
            ),
        ]:
            with self.subTest(name=name):
                with (self.work / "BUCK").open("a") as f:
                    f.write(f'\npackage_tree(name = "{name}", paths = {paths!r})\n')
                self.buck("build", "//:" + name, error=error)
