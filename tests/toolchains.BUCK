load("@prelude//toolchains:cxx.bzl", "system_cxx_toolchain")
load("@prelude//toolchains:python.bzl", "system_python_bootstrap_toolchain")

_COMPILER = read_root_config("cxx", "compiler", "clang")
_CC, _CXX = {
    "clang": ("clang", "clang++"),
    "gcc": ("gcc", "g++"),
}[_COMPILER]

system_cxx_toolchain(
    name = "cxx",
    compiler_type = _COMPILER,
    compiler = _CC,
    cxx_compiler = _CXX,
    linker = _CXX,
    archiver = "ar",
    link_flags = ["-fuse-ld=lld"],
    cxx_flags = ["-g"],
    visibility = ["PUBLIC"],
)

system_python_bootstrap_toolchain(name = "python_bootstrap", visibility = ["PUBLIC"])
