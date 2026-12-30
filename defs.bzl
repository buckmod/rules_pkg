"""Build a relocatable directory and reproducible tar archives."""

load("@prelude//:artifacts.bzl", "single_artifact")
load("@prelude//decls:toolchains_common.bzl", "toolchains_common")
load("@prelude//dist:dist_info.bzl", "DistInfo")
load("@prelude//linking:shared_libraries.bzl", "SharedLibraryInfo", "gen_shared_libs_action", "traverse_shared_library_info")
load("@prelude//linking:strip.bzl", "strip_debug_with_gnu_debuglink")
load("@prelude//python_bootstrap:toolchain.bzl", "PythonBootstrapToolchainInfo")

_TOOLS = {
    "_driver": attrs.default_only(attrs.source(default = "//:package.py")),
    "_python": toolchains_common.python_bootstrap(),
}

def _command(ctx):
    return cmd_args(ctx.attrs._python[PythonBootstrapToolchainInfo].interpreter, "-B", ctx.attrs._driver)

def _check_path(path):
    if "\\" in path or any([part in ("", ".", "..") for part in path.split("/")]):
        fail("expected a relative package path, got {}".format(path))

def _add(files, path, artifact):
    _check_path(path)
    if path in files and files[path] != artifact:
        fail("conflicting package entries at {}: {} and {}".format(path, files[path], artifact))
    files[path] = artifact

def _sibling(path, name):
    return "/".join(path.split("/")[:-1] + [name])

def _library_path(lib_dir, name):
    if "/" in name:
        fail("expected a SONAME, got {}".format(name))
    _check_path(name)
    return lib_dir + "/" + name

def _package_tree_impl(ctx):
    files = {}
    debug = {}
    libraries = []
    split = ctx.attrs._cxx_toolchain != None
    lib_dir = ctx.attrs.lib_dir
    _check_path(lib_dir)
    if not ctx.attrs.paths:
        fail("package_tree requires at least one path")

    for dest, entry in ctx.attrs.paths.items():
        _check_path(dest)
        src = single_artifact(entry).default_output
        dist = entry.get(DistInfo) if isinstance(entry, Dependency) else None
        if dist != None:
            libraries.extend(traverse_shared_library_info(SharedLibraryInfo(set = dist.shared_libs), None))
            if dist.relocatable_resources_json != None:
                contents = dist.relocatable_resources_contents
                _add(files, dest + ".resources.json", dist.relocatable_resources_json)
                _add(files, _sibling(dest, contents.basename), contents)
            if split:
                src, symbols = strip_debug_with_gnu_debuglink(ctx, dest, src)
                _add(debug, _sibling(dest, ".debug/" + symbols.basename), symbols)
                dwp = entry[DefaultInfo].sub_targets.get("dwp")
                if dwp != None:
                    _add(debug, dest + ".dwp", dwp[DefaultInfo].default_outputs[0])
        _add(files, dest, src)

    # Prebuilt DSOs can already carry a vendor debug link. Only split libraries
    # for which Prelude recorded a link action in this build.
    stripped = {}
    targets = {}
    if split:
        for lib in libraries:
            obj = lib.lib.output
            if lib.lib.link_args != None and obj not in stripped:
                name = lib.soname.ensure_str() if lib.soname.is_str else obj.basename
                stripped[obj] = strip_debug_with_gnu_debuglink(ctx, _library_path(lib_dir, name), obj)

        def stage_debug(actions, output, by_soname):
            symbols = dict(debug)
            for name, lib in by_soname.items():
                if lib.lib.output in stripped:
                    info = stripped[lib.lib.output][1]
                    _add(symbols, lib_dir + "/.debug/" + info.basename, info)
                if lib.lib.dwp != None:
                    _add(symbols, _library_path(lib_dir, name) + ".dwp", lib.lib.dwp)
            actions.copied_dir(output, symbols)

        symbols = gen_shared_libs_action(ctx.actions, "__symbols__/" + ctx.label.name, libraries, stage_debug, dir = True)
        targets["debuginfo"] = [DefaultInfo(default_output = symbols)]

    driver = _command(ctx)

    def stage(actions, output, by_soname):
        runtime = dict(files)
        for name, lib in by_soname.items():
            obj = lib.lib.output
            if obj in stripped:
                obj = stripped[obj][0]
            _add(runtime, _library_path(lib_dir, name), obj)
        manifest = actions.write_json("__manifest__/paths.json", runtime, with_inputs = True)
        actions.run(cmd_args(driver, "stage", manifest, output.as_output()), category = "package_tree")

    tree = gen_shared_libs_action(ctx.actions, ctx.label.name, libraries, stage, dir = True)
    return [DefaultInfo(default_output = tree, sub_targets = targets)]

_package_tree = rule(
    impl = _package_tree_impl,
    attrs = _TOOLS | {
        "paths": attrs.dict(
            key = attrs.string(),
            value = attrs.one_of(attrs.dep(), attrs.source(allow_directory = True)),
            sorted = True,
        ),
        "lib_dir": attrs.string(default = "lib"),
        "_cxx_toolchain": attrs.option(attrs.toolchain_dep(), default = None),
    },
)

def package_tree(*, name, paths, split_debuginfo = False, **kwargs):
    """Map package paths to files, directories and configured Buck targets."""
    _package_tree(
        name = name,
        paths = paths,
        _cxx_toolchain = select_map(split_debuginfo, lambda split: "toolchains//:cxx" if split else None),
        **kwargs
    )

def _tar_archive_impl(ctx):
    name = ctx.attrs.out if ctx.attrs.out != None else ctx.label.name + ".tar.gz"
    _check_path(name)
    if not (name.endswith(".tar") or name.endswith(".tar.gz")):
        fail("tar_archive out must end in .tar or .tar.gz")
    out = ctx.actions.declare_output(name)
    ctx.actions.run(cmd_args(_command(ctx), "tar", ctx.attrs.src, out.as_output()), category = "tar_archive")
    return [DefaultInfo(default_output = out)]

tar_archive = rule(
    impl = _tar_archive_impl,
    attrs = _TOOLS | {
        "src": attrs.source(allow_directory = True),
        "out": attrs.option(attrs.string(), default = None),
    },
)
