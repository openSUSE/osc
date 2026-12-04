import fnmatch
import glob
import os
from typing import List
from typing import Optional
from typing import Tuple

from ... import oscerr
from ...util.models import BaseModel
from ...util.models import Field


class BuildType(BaseModel):
    name: str = Field()
    binary_type: Optional[str] = Field()
    recipes: List[str] = Field()
    package_suffix: Optional[str] = Field()
    binary_packages_paths: List[str] = Field()
    source_packages_paths: List[str] = Field()
    prefer_packages_paths: List[str] = Field(default=[])
    prefer_packages_exclude_paths: List[str] = Field(default=[])

    def _get_files(self, topdir: str, patterns: List[str]) -> List[str]:
        result = []
        for pattern in patterns:
            path = os.path.join(topdir, pattern.lstrip("/"))
            for i in glob.glob(path, recursive=True):
                if not os.path.isfile(i):
                    continue
                result.append(i)
        return result

    def get_binaries(self, topdir: str) -> List[str]:
        return self._get_files(topdir, self.binary_packages_paths)

    def get_sources(self, topdir: str) -> List[str]:
        return self._get_files(topdir, self.source_packages_paths)

    def get_recipes(self, topdir: str) -> List[str]:
        result = []
        for fn in os.listdir(topdir):
            for pattern in self.recipes:
                if fnmatch.fnmatch(fn, pattern):
                    result.append(fn)
        result.sort()
        return result


BUILD_TYPES: List[BuildType] = [
    BuildType(
        name="appimage",
        recipes=["appimage.yml"],
        binary_packages_paths=["OTHER/**/*.AppImage"],
        source_packages_paths=[],
    ),
    BuildType(
        name="arch",
        recipes=["PKGBUILD"],
        package_suffix="arch",
        binary_packages_paths=["ARCHPKGS/**/*.pkg.tar*"],
        source_packages_paths=[],
        prefer_packages_paths=["**/*.pkg.tar*"],
    ),
    BuildType(
        name="collax",
        recipes=["build.collax"],
        package_suffix="deb",
        binary_packages_paths=["DEBS/**/*.deb"],
        source_packages_paths=["SOURCES.DEB/**"],
        prefer_packages_paths=["**/*.deb"],
    ),
    BuildType(
        # IMPORTANT: keep in sync with "podman"
        name="docker",
        recipes=["Containerfile", "Dockerfile", "Containerfile.*", "Dockerfile.*"],
        binary_packages_paths=["DOCKER/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="dsc",
        recipes=["*.dsc"],
        package_suffix="deb",
        binary_packages_paths=["DEBS/**/*.deb"],
        source_packages_paths=["SOURCES.DEB/**"],
        prefer_packages_paths=["**/*.deb"],
    ),
    BuildType(
        name="fissile",
        recipes=["fissile.yml"],
        binary_packages_paths=["FISSILE/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="flatpak",
        recipes=["*flatpak.yaml", "*flatpak.yml", "*flatpak.json"],
        binary_packages_paths=["OTHER/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="helm",
        recipes=["Chart.yaml"],
        binary_packages_paths=["HELM/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="kiwi",
        recipes=["*.kiwi"],
        binary_packages_paths=["KIWI/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="livebuild",
        recipes=["*.livebuild"],
        package_suffix="deb",
        binary_packages_paths=["OTHER/**/*.iso"],
        source_packages_paths=[],
        prefer_packages_paths=["**/*.deb"],
    ),
    BuildType(
        name="mkosi",
        recipes=["mkosi.*"],
        binary_packages_paths=["OTHER/**"],
        source_packages_paths=[],
    ),
    BuildType(
        # IMPORTANT: keep in sync with "docker"
        name="podman",
        recipes=["Containerfile", "Dockerfile", "Containerfile.*", "Dockerfile.*"],
        binary_packages_paths=["DOCKER/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="preinstallimage",
        recipes=["_preinstallimage"],
        binary_packages_paths=["OTHER/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="productcompose",
        recipes=["*.productcompose"],
        binary_packages_paths=["PRODUCT/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="simpleimage",
        recipes=["simpleimage"],
        binary_packages_paths=["OTHER/**"],
        source_packages_paths=[],
    ),
    BuildType(
        name="snapcraft",
        recipes=["snapcraft.yaml"],
        package_suffix="deb",
        binary_packages_paths=["OTHER/**/*.snap"],
        source_packages_paths=[],
    ),
    BuildType(
        name="spec",
        binary_type="rpm",
        recipes=["*.spec"],
        package_suffix="rpm",
        binary_packages_paths=["RPMS/**/*.rpm"],
        source_packages_paths=["SRPMS/**/*.src.rpm"],
        prefer_packages_paths=["**/*.rpm"],
        prefer_packages_exclude_paths=["*.src.rpm", "*.nosrc.rpm", "*.patch.rpm", "*.delta.rpm"],
    ),
    BuildType(
        name="spec",
        binary_type="deb",
        recipes=["*.spec"],
        package_suffix="deb",
        binary_packages_paths=["DEBS/**/*.deb"],
        source_packages_paths=["SDEBS/**/*.sdeb"],
        prefer_packages_paths=["**/*.deb"],
    ),
]


def get_build_type(name: str, *, binary_type: Optional[str] = None) -> BuildType:
    for build_type in BUILD_TYPES:
        # compare the binary type only if it's specified in the build_type
        if binary_type and build_type.binary_type:
            if build_type.name == name and build_type.binary_type == binary_type:
                return build_type
        elif build_type.name == name:
            return build_type
    raise oscerr.OscValueError(f"Unknown build type: {name}")


def get_build_type_from_recipe_path(recipe_path: str) -> BuildType:
    recipe_filename = os.path.basename(recipe_path)
    for build_type in BUILD_TYPES:
        for pattern in build_type.recipes:
            if fnmatch.fnmatch(recipe_filename, pattern):
                return build_type
    raise oscerr.OscValueError(f"The specified recipe doesn't match any known build type: {recipe_filename}")


def find_build_recipes(topdir: str, build_type: Optional[str] = None) -> List[str]:
    """
    Return all file names in ``topdir`` that match known build recipes.
    """
    topdir = os.path.abspath(topdir)
    result = []
    for fn in os.listdir(topdir):
        recipe_path = os.path.join(topdir, fn)
        try:
            get_build_type_from_recipe_path(recipe_path)
        except oscerr.OscValueError:
            continue
        result.append(fn)
    return result


def get_built_files(pacdir, buildtype, *, binary_type: Optional[str] = None) -> Tuple[str, str]:
    build_type = get_build_type(buildtype, binary_type=binary_type)
    sources = build_type.get_sources(pacdir)
    binaries = build_type.get_binaries(pacdir)
    return "\n".join(sources), "\n".join(binaries)
