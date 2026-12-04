import fnmatch
import glob
import os

from ...util import packagequery
from ...util import repodata
from ...util.helper import decode_it
from .types import BUILD_TYPES


def get_repo(path):
    """
    Walks up path looking for any repodata directories.

    :param path: path to a directory
    :return: path to repository directory containing repodata directory with repomd.xml file
    :rtype: str
    """

    for root, dirs, files in os.walk(path):
        if "repodata" not in dirs:
            continue
        if "repomd.xml" in os.listdir(os.path.join(root, "repodata")):
            return root
    return None


def get_prefer_pkgs(dirs, wanted_arch, type, cpio):
    """
    Gather all packages from directories specified via -p/--prefer-pkgs
    to make them available in the build environment.

    We're gathering all known package types, because they can be used
    for building both packages and containers and we don't know
    what's going to be used in the build recipe in the end.
    """
    paths = []
    repositories = []

    for pkgs_dir in dirs:
        # check for repodata
        repository = get_repo(pkgs_dir)
        if repository:
            repositories.append(repository)
        else:
            for build_type in BUILD_TYPES:
                for pattern in build_type.prefer_packages_paths:
                    for pkg_path in glob.glob(os.path.join(os.path.abspath(pkgs_dir), pattern), recursive=True):
                        use_package = True
                        for exclude_pattern in build_type.prefer_packages_exclude_paths:
                            if fnmatch.fnmatch(pkg_path, exclude_pattern):
                                use_package = False
                                break
                        if use_package:
                            paths.append(pkg_path)

    packageQueries = packagequery.PackageQueries(wanted_arch)

    for repository in repositories:
        repodataPackageQueries = repodata.queries(repository)
        for packageQuery in repodataPackageQueries:
            packageQueries.add(packageQuery)

    for path in paths:
        packageQuery = packagequery.PackageQuery.query(path)
        packageQueries.add(packageQuery)

    prefer_pkgs = {decode_it(name): packageQuery.path()
                   for name, packageQuery in packageQueries.items()}

    depfile = create_deps(packageQueries.values())
    cpio.add(b'deps', b'\n'.join(depfile))
    return prefer_pkgs


def create_deps(pkgqs):
    """
    creates a list of dependencies which corresponds to build's internal
    dependency file format
    """
    depfile = []
    for p in pkgqs:
        id = b'%s.%s-0/0/0: ' % (p.name(), p.arch())
        depfile.append(b'P:%s%s' % (id, b' '.join(p.provides())))
        depfile.append(b'R:%s%s' % (id, b' '.join(p.requires())))
        d = p.conflicts()
        if d:
            depfile.append(b'C:%s%s' % (id, b' '.join(d)))
        d = p.obsoletes()
        if d:
            depfile.append(b'O:%s%s' % (id, b' '.join(d)))
        d = p.recommends()
        if d:
            depfile.append(b'r:%s%s' % (id, b' '.join(d)))
        d = p.supplements()
        if d:
            depfile.append(b's:%s%s' % (id, b' '.join(d)))
        depfile.append(b'I:%s%s-%s 0-%s' % (id, p.name(), p.evr(), p.arch()))
    return depfile
