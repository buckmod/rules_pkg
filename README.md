# rules_pkg

Build an application directory with Buck2 and turn it into a reproducible tar
archive. The application chooses the layout. Executable targets supply their
shared libraries and resources through Prelude's `DistInfo`.

## Install

Add the rules as a development dependency when the root project owns the
packaging targets.

```sh
./buckmod add buckmod/rules_pkg@0.1.0 --dev --yes
./buck2 mod check
```

If dependents need to load a BUCK file that imports these rules, omit
`--dev` so the dependency is visible to them.

Load the rules in a root-owned BUCK file. This example assumes that
`//app:server` and `//app:client` use the Linux layout described below.

```python
load("@rules_pkg//:defs.bzl", "package_tree", "tar_archive")

package_tree(
    name = "dist",
    paths = {
        "bin/server": "//app:server",
        "bin/client": "//app:client",
        "etc/server.toml": "server.toml",
    },
    split_debuginfo = True,
)

tar_archive(name = "release", src = ":dist")
tar_archive(name = "symbols", src = ":dist[debuginfo]", out = "symbols.tar.gz")
```

Build the directory or select each archive independently. Use a fresh output
directory for each release so files from an earlier release cannot linger.

```sh
./buck2 build //:dist --out ./stage
./buck2 build //:release --out ./release.tar.gz
./buck2 build //:symbols --out ./symbols.tar.gz
```

Build each target with the same project configuration. The rules use the
workspace's Prelude Python bootstrap toolchain (Python 3.10 or later).
Symbol splitting also uses `toolchains//:cxx` and its GNU-compatible `objcopy`.

## package_tree

| Attribute | Meaning |
| --- | --- |
| `paths` | Required map from relative destinations to source files, directories or targets with one default output. |
| `lib_dir` | Destination for shared libraries, relative to the tree root. Defaults to `lib`. |
| `split_debuginfo` | Split ELF debug information into the `[debuginfo]` directory. Defaults to `False`. |

A directory occupies its entire destination. Entries must have distinct paths
and cannot overlap a directory or file already mapped at a parent path. The
rule follows resource links into the execution workspace and copies the file
contents, so the result can move away from `buck-out`.

For an executable that supplies `DistInfo`, the rule uses Prelude to merge
declared shared libraries by SONAME. Two programs may share a library. Two
different libraries claiming the same SONAME cause a build error. A relocatable
resource manifest becomes `<executable>.resources.json` next to the executable,
alongside the directory it references. Other inputs contribute their single
output at the requested path.

Declare plugins loaded with `dlopen` and standalone data files explicitly in
`paths`. The target system must supply system libraries and compiler runtimes
that the build graph leaves external. The rule uses declared artifacts and
does not scan the build host for dependencies.

### Linux runtime paths

The project sets the loader search paths at link time. For the default
`bin/` and `lib/` layout use these flags on the targets that need them.

| Target | `linker_flags` |
| --- | --- |
| Executable in `bin/` | `["-Wl,-rpath,$ORIGIN/../lib"]` |
| Shared library with sibling dependencies in `lib/` | `["-Wl,-rpath,$ORIGIN"]` |

ELF `DT_RUNPATH` covers direct dependencies. An intermediate shared library
needs its own search path for its dependencies. Adapt both paths when changing
the layout. The packaging action preserves the linked search paths.

For a static link strategy with shared-only dependencies, set
`runtime_dependency_handling = "symlink"` on the executable or in the
toolchain. This lets Prelude expose the transitive shared libraries.
See the [mixed-linkage example](tests/consumer.BUCK).

### Debug information

With `split_debuginfo = True`, Prelude splits the executables and shared
libraries linked by the build and embeds GNU debug links. Prebuilt shared
libraries keep their original bytes and any vendor debug links. Extract the
symbol archive over the runtime tree to put the debug files in adjacent
`.debug/` directories. When the toolchain emits DWP files the symbol tree
also includes them next to their corresponding binaries. Select a build
configuration that emits debug information to preserve source-level symbols.

## tar_archive

`src` accepts a directory or a target that produces one, including
`:dist[debuginfo]`. The archive contains the directory's contents at its root.
Set `out` to a filename ending in `.tar` or `.tar.gz`. The default is
`<name>.tar.gz`.

The archiver sorts paths, normalizes ownership and timestamps, and uses
`0755` for directories and executables and `0644` for other files. It accepts
regular files and directories. Use `package_tree` first to materialize linked
inputs. Pin the execution environment for byte-identical compressed output.

## Use a local checkout

Place this repository at `vendor/rules_pkg` in a Buckmod workspace. Add the
following entry to the root project's `dev_deps` in `MODULE.bzl` and run
`./buck2 mod resolve`.

```python
"rules_pkg": local("vendor/rules_pkg", package = "buckmod/rules_pkg"),
```

## Test

The Linux integration suite needs DotSlash, Python 3.12+, binutils, LLD and
the selected C++ compiler. It creates a temporary workspace and imports this
checkout under a local Buckmod alias. The launcher in `tests/buck2` pins the
Buck2 release and bundled Prelude. Set `BUCK2` to test another launcher.

```sh
CXX_COMPILER=clang python3 -m unittest discover -s tests -v
CXX_COMPILER=gcc python3 -m unittest discover -s tests -v
```
