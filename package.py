"""Materialize package inputs and write archives with stable metadata."""

import gzip
import json
import shutil
import stat
import sys
import tarfile
from pathlib import Path


def _copy(src: Path, dest: Path, ancestors: set[Path]) -> None:
    # Resource and filegroup trees link back to other Buck outputs. Follow
    # those links inside the execution root so the staged tree can move.
    if src.is_symlink():
        src = src.resolve(strict=True)
        if not src.is_relative_to(Path.cwd()):
            raise ValueError(f"package link escapes the execution root: {src}")
    mode = src.stat().st_mode
    if stat.S_ISDIR(mode):
        if src in ancestors or src in dest.parents:
            raise ValueError(f"cyclic package directory: {src}")
        dest.mkdir()
        for child in src.iterdir():
            _copy(child, dest / child.name, ancestors | {src})
    elif stat.S_ISREG(mode):
        shutil.copyfile(src, dest)
        dest.chmod(0o755 if mode & 0o111 else 0o644)
    else:
        raise ValueError(f"unsupported package entry {src}")


def stage(manifest: Path, output: Path) -> None:
    files = json.loads(manifest.read_text())
    for dest, src in sorted(files.items()):
        path = output.absolute() / dest
        if any(str(parent) in files for parent in Path(dest).parents):
            raise ValueError(f"overlapping package paths at {dest}")
        path.parent.mkdir(parents=True, exist_ok=True)
        _copy(Path(src).absolute(), path, set())


def write_tar(source: Path, stream) -> None:
    if not source.is_dir():
        raise ValueError(f"expected a directory, got {source}")
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for path in sorted(source.rglob("*")):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError(f"unsupported archive entry {path}")
            entry = tarfile.TarInfo(path.relative_to(source).as_posix())
            if path.is_dir():
                entry.type = tarfile.DIRTYPE
                entry.mode = 0o755
                archive.addfile(entry)
            else:
                metadata = path.stat()
                entry.size = metadata.st_size
                entry.mode = 0o755 if metadata.st_mode & 0o111 else 0o644
                with path.open("rb") as file:
                    archive.addfile(entry, file)


def tar(source: Path, output: Path) -> None:
    with output.open("wb") as file:
        if output.suffix == ".gz":
            with gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as stream:
                write_tar(source, stream)
        else:
            write_tar(source, file)


if __name__ == "__main__":
    _, command, src, out = sys.argv
    {"stage": stage, "tar": tar}[command](Path(src), Path(out))
