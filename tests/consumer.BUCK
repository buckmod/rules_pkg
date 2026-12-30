load("@pkg//:defs.bzl", "package_tree", "tar_archive")

cxx_library(
    name = "core",
    srcs = ["core.cc"],
    preferred_linkage = "shared",
    soname = "libcore.so.7",
)

cxx_library(
    name = "wrapper",
    srcs = ["wrapper.cc"],
    deps = [":core"],
    linker_flags = ["-Wl,-rpath,$ORIGIN"],
    soname = "libwrapper.so",
)

cxx_binary(
    name = "server",
    srcs = ["main.cc"],
    deps = [":wrapper"],
    resources = {"readme": "message.txt"},
    link_style = "shared",
    linker_flags = ["-Wl,-rpath,$ORIGIN/../lib"],
)

cxx_binary(
    name = "client",
    srcs = ["main.cc"],
    deps = [":wrapper"],
    link_style = "static",
    runtime_dependency_handling = "symlink",
    linker_flags = ["-Wl,-rpath,$ORIGIN/../lib"],
)

package_tree(
    name = "release",
    paths = {
        "bin/server": ":server",
        "bin/client": ":client",
        "etc/config": "config",
        "share/doc/NOTICE": "notice.txt",
    },
    split_debuginfo = True,
)

package_tree(
    name = "minimal",
    paths = {"bin/client": ":client"},
)

tar_archive(name = "bundle", src = ":release")
tar_archive(name = "symbols", src = ":release[debuginfo]", out = "debug.tar")

cxx_library(
    name = "other_core",
    srcs = ["core.cc"],
    soname = "libcore.so.7",
)

cxx_binary(
    name = "other",
    srcs = ["main.cc", "wrapper.cc"],
    deps = [":other_core"],
    link_style = "shared",
)
