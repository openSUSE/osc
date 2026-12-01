import glob
import os
import sys
from typing import List
from typing import Optional

from ...util import cpio
from .deps import get_prefer_pkgs


def create_build_descr_data(
    build_descr_path: Optional[str],
    *,
    build_type: Optional[str],
    repo: Optional[str] = None,
    arch: Optional[str] = None,
    prefer_pkgs: Optional[List[str]] = None,
    define: Optional[List[str]] = None,
    define_with: Optional[List[str]] = None,
    define_without: Optional[List[str]] = None,
):
    if build_descr_path:
        build_descr_path = os.path.abspath(build_descr_path)
        topdir = os.path.dirname(build_descr_path)
    else:
        topdir = None
    result_data = []

    if build_descr_path:
        print(f"Using local file: {os.path.basename(build_descr_path)}", file=sys.stderr)
        with open(build_descr_path, "rb") as f:
            build_descr_data = f.read()

        # HACK: there's no api to provide custom defines
        # TODO: check if we're working with a spec?
        defines: List[bytes] = []
        for i in define or []:
            defines.append(f"%define {i}".encode("utf-8"))
        for i in define_with or []:
            defines.append(f"%define _with_{i} 1".encode("utf-8"))
        for i in define_without or []:
            defines.append(f"%define _without_{i} 1".encode("utf-8"))
        if defines:
            build_descr_data = b"\n".join(defines) + b"\n\n" + build_descr_data

        # build recipe must go first for compatibility with the older OBS versions
        result_data.append((os.path.basename(build_descr_path).encode("utf-8"), build_descr_data))

    if topdir:
        for include_file in glob.glob(os.path.join(topdir, "*.inc")):
            fn = os.path.basename(include_file)
            print(f"Using local file: {fn}", file=sys.stderr)
            with open(include_file, "rb") as f:
                result_data.append((fn.encode("utf-8"), f.read()))

    if topdir:
        buildenv_file = os.path.join(topdir, f"_buildenv.{repo}.{arch}")
        if not os.path.isfile(buildenv_file):
            buildenv_file = os.path.join(topdir, "_buildenv")
        if os.path.isfile(buildenv_file):
            print(f"Using local file: {os.path.basename(buildenv_file)}", file=sys.stderr)
            with open(buildenv_file, "rb") as f:
                result_data.append((b"buildenv", f.read()))

    if topdir:
        service_file = os.path.join(topdir, "_service")
        if os.path.isfile(service_file):
            print("Using local file: _service", file=sys.stderr)
            with open(service_file, "rb") as f:
                result_data.append((b"_service", f.read()))

    if not result_data and not prefer_pkgs:
        return None, {}

    cpio_data = cpio.CpioWrite()
    for key, value in result_data:
        cpio_data.add(key, value)

    if prefer_pkgs:
        print(f"Scanning the following dirs for local preferred packages: {', '.join(prefer_pkgs)}", file=sys.stderr)
        prefer_pkgs_result = get_prefer_pkgs(prefer_pkgs, arch, build_type, cpio_data)
    else:
        prefer_pkgs_result = {}

    return cpio_data.get(), prefer_pkgs_result
