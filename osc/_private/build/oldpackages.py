import os
import shutil
from tempfile import mkdtemp

from ... import core
from ... import oscerr
from ...core import get_binary_file
from ...core import get_binarylist


class _tmpdir:
    """ temporary directory that removes itself"""

    def __init__(self, *args, **kwargs):
        self.name = mkdtemp(*args, **kwargs)
    _rmtree = staticmethod(shutil.rmtree)

    def cleanup(self):
        self._rmtree(self.name)

    def __del__(self):
        self.cleanup()

    def __exit__(self, exc_type, exc_value, traceback):
        self.cleanup()

    def __str__(self):
        return self.name or ""


def prepare_old_packages(opts, apiurl, prj, pacname, repo, arch, cache_dir):
    """
    Prepare the packages from a previous build (``--oldpackages``) so they
    can be used as dependencies of the current build.

    Returns the directory to pass via ``--oldpackages``, or ``None``.
    """
    old_pkg_dir = None
    if opts.oldpackages:
        old_pkg_dir = opts.oldpackages
        if not old_pkg_dir.startswith('/') and not opts.offline:
            data = [prj, pacname, repo, arch]
            if old_pkg_dir == '_link':
                p = core.Package(os.curdir)
                if not p.islink():
                    raise oscerr.WrongOptions('package is not a link')
                data[0] = p.linkinfo.project
                data[1] = p.linkinfo.package
                repos = core.get_repositories_of_project(apiurl, data[0])
                # hack for links to e.g. Factory
                if data[2] not in repos and 'standard' in repos:
                    data[2] = 'standard'
            elif old_pkg_dir != '' and old_pkg_dir != '_self':
                a = old_pkg_dir.split('/')
                for i in range(0, len(a)):
                    data[i] = a[i]

            destdir = os.path.join(cache_dir, data[0], data[2], data[3])
            old_pkg_dir = None
            try:
                print("Downloading previous build from %s ..." % '/'.join(data))
                binaries = get_binarylist(apiurl, data[0], data[2], data[3], package=data[1], verbose=True)
            except Exception as e:
                print("Error: failed to get binaries: %s" % str(e))
                binaries = []

            if binaries:
                old_pkg_dir = _tmpdir(prefix='.build.oldpackages', dir=os.path.abspath(os.curdir))
                if not os.path.exists(destdir):
                    os.makedirs(destdir)
            for i in binaries:
                fname = os.path.join(destdir, i.name)
                os.symlink(fname, os.path.join(str(old_pkg_dir), i.name))
                if os.path.exists(fname):
                    st = os.stat(fname)
                    if st.st_mtime == i.mtime and st.st_size == i.size:
                        continue
                get_binary_file(apiurl,
                                data[0],
                                data[2], data[3],
                                i.name,
                                package=data[1],
                                target_filename=fname,
                                target_mtime=i.mtime,
                                progress_meter=True)

    return old_pkg_dir
