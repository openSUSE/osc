# Copyright (C) 2006 Novell Inc.  All rights reserved.
# This program is free software; it may be used, copied, modified
# and distributed under the terms of the GNU General Public Licence,
# either version 2, or (at your option) any later version.

"""
Local build support for ``osc build``.

This module orchestrates building a recipe on the local machine: it fetches
the resolved dependencies (buildinfo) from the server, prepares the package
cache and the build root, and delegates the actual compilation to an external
build tool (see the ``build-cmd`` configuration option).

The individual steps are implemented in the :mod:`osc._private.build`
subpackage. The names imported below are re-exported for backwards
compatibility - they used to be implemented in this module directly.
"""

import os
import re
import shutil
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import HTTPError

from . import conf
from . import connection
from . import core
from . import oscerr
from ._private.build.buildinfo import Buildinfo
from ._private.build.buildinfo import Pac  # noqa: F401
from ._private.build.deps import create_deps  # noqa: F401
from ._private.build.deps import get_prefer_pkgs  # noqa: F401
from ._private.build.deps import get_repo  # noqa: F401
from ._private.build.descr import create_build_descr_data
from ._private.build.image_repos import prepare_image_repos
from ._private.build.kiwi import expand_obsrepositories
from ._private.build.kiwi import get_kiwipath_from_buildinfo
from ._private.build.oldpackages import prepare_old_packages
from ._private.build.preinstall import get_preinstall_image
from ._private.build.root import build_as_user
from ._private.build.root import calculate_build_root
from ._private.build.root import calculate_build_root_user
from ._private.build.root import calculate_prj_pac  # noqa: F401
from ._private.build.root import run_build  # noqa: F401
from ._private.build.root import su_wrapper
from ._private.build.rpmlist import write_rpmlist
from ._private.build.trust import check_trusted_projects
from ._private.build.trust import trustprompt  # noqa: F401
from ._private.build.types import BUILD_TYPES  # noqa: F401
from ._private.build.types import BuildType  # noqa: F401
from ._private.build.types import find_build_recipes  # noqa: F401
from ._private.build.types import get_built_files
from ._private.build.types import get_build_type  # noqa: F401
from ._private.build.types import get_build_type_from_recipe_path
from ._private.build.verify import verify_packages
from ._private.build.vmoptions import collect_vm_options
from .core import get_buildconfig
from .core import get_buildinfo
from .core import meta_exists
from .core import return_external
from .core import run_external
from .fetch import Fetcher
from .util.helper import decode_it


change_personality = {
    'i686': 'linux32',
    'i586': 'linux32',
    'i386': 'linux32',
    'ppc': 'powerpc32',
    's390': 's390',
    'sparc': 'linux32',
    'sparcv8': 'linux32',
}

can_also_build = {
    'aarch64': ['aarch64'],  # only needed due to used heuristics in build parameter evaluation
    'armv6l': ['armv4l', 'armv5l', 'armv6l', 'armv5el', 'armv6el'],
    'armv7l': ['armv4l', 'armv5l', 'armv6l', 'armv7l', 'armv5el', 'armv6el', 'armv7el'],
    'armv5el': ['armv4l', 'armv5l', 'armv5el'],  # not existing arch, just for compatibility
    'armv6el': ['armv4l', 'armv5l', 'armv6l', 'armv5el', 'armv6el'],  # not existing arch, just for compatibility
    'armv6hl': ['armv4l', 'armv5l', 'armv6l', 'armv5el', 'armv6el'],
    'armv7el': ['armv4l', 'armv5l', 'armv6l', 'armv7l', 'armv5el', 'armv6el', 'armv7el'],  # not existing arch, just for compatibility
    'armv7hl': ['armv7hl'],  # not existing arch, just for compatibility
    'armv8el': ['armv4l', 'armv5el', 'armv6el', 'armv7el', 'armv8el'],  # not existing arch, just for compatibility
    'armv8l': ['armv4l', 'armv5el', 'armv6el', 'armv7el', 'armv8el'],  # not existing arch, just for compatibility
    'armv5tel': ['armv4l', 'armv5el', 'armv5tel'],
    's390x': ['s390'],
    'ppc64': ['ppc', 'ppc64', 'ppc64p7', 'ppc64le'],
    'ppc64le': ['ppc64le', 'ppc64'],
    'i586': ['i386'],
    'i686': ['i586', 'i386'],
    'x86_64': ['i686', 'i586', 'i386'],
    'sparc64': ['sparc64v', 'sparcv9v', 'sparcv9', 'sparcv8', 'sparc'],
    'parisc': ['hppa'],
}

# real arch of this machine
hostarch = os.uname()[4]
if hostarch == 'i686':  # FIXME
    hostarch = 'i586'

if hostarch == 'parisc':
    hostarch = 'hppa'


class _BuildContext:
    """Holds the state shared between the individual build steps."""

    def __init__(self, apiurl, store, opts, argv):
        self.apiurl = apiurl
        self.store = store
        self.opts = opts
        self.repo = argv[0]
        self.arch = argv[1]
        self.build_descr = os.path.abspath(argv[2])

        # filled in by the build steps
        self.build_type = None
        self.buildargs = []
        self.xp = []
        self.vm_memory = None
        self.vm_disk_size = None
        self.vm_type = None
        self.vm_telnet = None
        self.prj = None
        self.pac = None
        self.pacname = None
        self.apihost = None
        self.build_root = None
        self.bi_file = None
        self.bc_file = None
        self.bi_filename = None
        self.bc_filename = None
        self.cache_dir = None
        self.extra_pkgs = []
        self.build_descr_data = None
        self.prefer_pkgs = {}
        self.specialcmdopts = []
        self.binary_type = None
        self.bi = None
        self.rpmlist_prefers = []
        self.imagefile = ""
        self.imagesource = ""
        self.imageinfo = ""
        self.imagebins = []
        self.old_pkg_dir = None
        self.vm_options = []
        self.rpmlist_file = None
        self.rpmlist_filename = None


def _prepare_buildargs(ctx):
    """
    Translate CLI options and configuration into arguments for the external
    build tool. Also resolves the project/package, the build root and the VM
    settings.

    Returns an exit code when an option is invalid, otherwise ``None``.
    """
    opts = ctx.opts
    config = conf.config
    buildargs = ctx.buildargs
    xp = ctx.xp

    buildargs.append('--statistics')
    if not opts.userootforbuild:
        buildargs.append('--norootforbuild')
    if opts.clean:
        buildargs.append('--clean')
    if opts.checks:
        buildargs.append('--checks')
    if opts.nochecks:
        buildargs.append('--no-checks')
    if not opts.no_changelog:
        buildargs.append('--changelog')
    if opts.root:
        ctx.build_root = opts.root
    if opts.target:
        buildargs.append('--target=%s' % opts.target)
    if opts.threads:
        buildargs.append('--threads=%s' % opts.threads)
    if opts.jobs:
        buildargs.append('--jobs=%s' % opts.jobs)
    elif config['build-jobs'] > 0:
        buildargs.append('--jobs=%s' % config['build-jobs'])
    if opts.icecream or config['icecream'] != '0':
        if opts.icecream:
            num = opts.icecream
        else:
            num = config['icecream']

        if int(num) > 0:
            buildargs.append('--icecream=%s' % num)
            xp.append('icecream')
            xp.append('gcc-c++')
    if opts.ccache or config['ccache']:
        buildargs.append('--ccache')
        xp.append('ccache')
    if opts.pkg_ccache:
        buildargs.append('--pkg-ccache=%s' % opts.pkg_ccache)
        xp.append('ccache')
    if opts.linksources:
        buildargs.append('--linksources')
    if opts.baselibs:
        buildargs.append('--baselibs')
    if opts.debuginfo:
        buildargs.append('--debug')
    if opts._with:
        for o in opts._with:
            buildargs.append('--with=%s' % o)
    if opts.without:
        for o in opts.without:
            buildargs.append('--without=%s' % o)
    if opts.define:
        for o in opts.define:
            buildargs.append("--define=%s" % o)
    build_uid = config["build-uid"]
    if opts.build_uid:
        build_uid = opts.build_uid
    if build_uid:
        buildidre = re.compile('^[0-9]+:[0-9]+$')
        if build_uid == 'caller':
            buildargs.append('--uid=%s:%s' % (os.getuid(), os.getgid()))
        elif buildidre.match(build_uid):
            buildargs.append('--uid=%s' % build_uid)
        else:
            print('Error: build-uid arg must be 2 colon separated numerics: "uid:gid" or "caller"', file=sys.stderr)
            return 1
    build_shell_after_fail = config["build-shell-after-fail"]
    if opts.shell_after_fail:
        build_shell_after_fail = opts.shell_after_fail
    if opts.vm_memory:
        ctx.vm_memory = opts.vm_memory
    else:
        ctx.vm_memory = config["build-memory"]
    if opts.vm_disk_size:
        ctx.vm_disk_size = opts.vm_disk_size
    else:
        ctx.vm_disk_size = config["build-vmdisk-rootsize"]
    if opts.vm_type:
        ctx.vm_type = opts.vm_type
    else:
        ctx.vm_type = config["build-type"]
    if opts.vm_telnet:
        ctx.vm_telnet = opts.vm_telnet
    if opts.alternative_project:
        ctx.prj = opts.alternative_project
        ctx.pac = "_repository"
    else:
        ctx.prj = ctx.store.project
        if opts.local_package:
            ctx.pac = "_repository"
        else:
            ctx.pac = ctx.store.package
    if opts.multibuild_package:
        buildargs.append('--buildflavor=%s' % opts.multibuild_package)
        ctx.pac = ctx.pac + ":" + opts.multibuild_package
    if opts.verbose_mode:
        buildargs.append('--verbose=%s' % opts.verbose_mode)
    if opts.no_timestamps:
        buildargs.append('--no-timestamps')
    if opts.wipe:
        buildargs.append("--wipe")

    pacname = ctx.pac
    if pacname == '_repository':
        if not opts.local_package:
            try:
                pacname = ctx.store.package
            except oscerr.NoWorkingCopy:
                opts.local_package = True
        if opts.local_package:
            pacname = os.path.splitext(os.path.basename(ctx.build_descr))[0]
    ctx.pacname = pacname
    ctx.apihost = urlsplit(ctx.apiurl)[1]
    if not ctx.build_root:
        user = calculate_build_root_user(ctx.vm_type)
        ctx.build_root = calculate_build_root(ctx.apihost, ctx.prj, pacname, ctx.repo, ctx.arch, user)

    # We configure sccache after pacname, so that in default cases we can have an sccache for each
    # package to prevent cross-cache polutions. It helps to make the local-use case a bit nicer.
    if opts.sccache_uri or config['sccache_uri'] or opts.sccache or config['sccache']:
        if opts.pkg_ccache or opts.ccache or config['ccache']:
            raise oscerr.WrongArgs('Error: sccache and ccache can not be enabled at the same time')
        sccache_arg = "--sccache-uri=/var/tmp/osbuild-sccache-{pkgname}.tar"
        if opts.sccache_uri:
            sccache_arg = '--sccache-uri=%s' % opts.sccache_uri
        elif config['sccache_uri']:
            sccache_arg = '--sccache-uri=%s' % config['sccache_uri']
        # Format the package name.
        sccache_arg = sccache_arg.format(pkgname=pacname)
        buildargs.append(sccache_arg)
        xp.append('sccache')

    if opts.shell:
        buildargs.append("--shell")

    if build_shell_after_fail:
        buildargs.append("--shell-after-fail")

    if opts.shell_cmd:
        buildargs.append("--shell-cmd")
        buildargs.append(opts.shell_cmd)

    if opts.noinit:
        buildargs.append('--noinit')


def _setup_cache_files(ctx):
    """Determine where to cache the buildinfo and buildconfig files."""
    store = ctx.store
    bi_filename = "_buildinfo-%s-%s.xml" % (ctx.repo, ctx.arch)
    bc_filename = "_buildconfig-%s-%s" % (ctx.repo, ctx.arch)
    if store is not None and hasattr(store, "cache_get_path"):
        bi_filename = store.cache_get_path(bi_filename, makedirs=True)
        bc_filename = store.cache_get_path(bc_filename, makedirs=True)
    elif store is not None and store.is_package and os.access(core.store, os.W_OK):
        bi_filename = os.path.join(os.getcwd(), core.store, bi_filename)
        bc_filename = os.path.join(os.getcwd(), core.store, bc_filename)
    elif not os.access(".", os.W_OK):
        ctx.bi_file = NamedTemporaryFile(prefix=bi_filename)
        bi_filename = ctx.bi_file.name
        ctx.bc_file = NamedTemporaryFile(prefix=bc_filename)
        bc_filename = ctx.bc_file.name
    else:
        bi_filename = os.path.abspath(bi_filename)
        bc_filename = os.path.abspath(bc_filename)
    ctx.bi_filename = bi_filename
    ctx.bc_filename = bc_filename


def _prepare_local_inputs(ctx):
    """
    Run the local source services and assemble the data sent to the server
    (recipe payload, extra packages, rsync/overlay options).
    """
    opts = ctx.opts
    config = conf.config

    if opts.local_package or not ctx.store.is_package:
        opts.skip_local_service_run = True

    # check for source services
    if not opts.offline and not opts.skip_local_service_run:
        p = core.Package(os.curdir)
        r = p.run_source_services(verbose=True)
        if r:
            raise oscerr.ServiceRuntimeError('Source service run failed!')

    ctx.cache_dir = config["packagecachedir"] % {"apihost": ctx.apihost}

    extra_pkgs = []
    if not opts.extra_pkgs:
        extra_pkgs = config.get('extra-pkgs', [])
    elif opts.extra_pkgs != ['']:
        extra_pkgs = opts.extra_pkgs

    if opts.extra_pkgs_from:
        for filename in opts.extra_pkgs_from:
            with open(filename, encoding="utf-8") as f:
                for line in f:
                    extra_pkgs.append(line.rstrip('\n'))

    if ctx.xp:
        extra_pkgs += ctx.xp
    ctx.extra_pkgs = extra_pkgs

    ctx.build_descr_data, ctx.prefer_pkgs = create_build_descr_data(
        ctx.build_descr,
        build_type=ctx.build_type,
        repo=ctx.repo,
        arch=ctx.arch,
        prefer_pkgs=opts.prefer_pkgs,
        define=opts.define,
        define_with=opts._with,
        define_without=opts.without,
    )

    # special handling for overlay and rsync-src/dest
    if opts.rsyncsrc or opts.rsyncdest:
        if not opts.rsyncsrc or not opts.rsyncdest:
            raise oscerr.WrongOptions('When using --rsync-{src,dest} both parameters have to be specified.')
        myrsyncsrc = os.path.abspath(os.path.expanduser(os.path.expandvars(opts.rsyncsrc)))
        if not os.path.isdir(myrsyncsrc):
            raise oscerr.WrongOptions('--rsync-src %s is no valid directory!' % opts.rsyncsrc)
        # can't check destination - its in the target chroot ;) - but we can check for sanity
        myrsyncdest = os.path.expandvars(opts.rsyncdest)
        if not os.path.isabs(myrsyncdest):
            raise oscerr.WrongOptions("--rsync-dest %s is no absolute path (starting with '/')!" % opts.rsyncdest)
        ctx.specialcmdopts = ["--rsync-src=" + myrsyncsrc, "--rsync-dest=" + myrsyncdest]
    if opts.overlay:
        myoverlay = os.path.abspath(os.path.expanduser(os.path.expandvars(opts.overlay)))
        if not os.path.isdir(myoverlay):
            raise oscerr.WrongOptions("--overlay %s is no valid directory!" % opts.overlay)
        ctx.specialcmdopts += ["--overlay=" + myoverlay]


def _fetch_buildinfo_and_config(ctx):
    """Fetch (or reuse) the buildconfig and buildinfo from the server."""
    opts = ctx.opts
    config = conf.config

    try:
        if opts.noinit:
            if not os.path.isfile(ctx.bi_filename):
                raise oscerr.WrongOptions("--noinit is not possible, no local buildinfo file")
            print("Use local '%s' file as buildinfo" % ctx.bi_filename)
            if not os.path.isfile(ctx.bc_filename):
                raise oscerr.WrongOptions("--noinit is not possible, no local buildconfig file")
            print("Use local '%s' file as buildconfig" % ctx.bc_filename)
        elif opts.offline:
            if not os.path.isfile(ctx.bi_filename):
                raise oscerr.WrongOptions("--offline is not possible, no local buildinfo file")
            print("Use local '%s' file as buildinfo" % ctx.bi_filename)
            if not os.path.isfile(ctx.bc_filename):
                raise oscerr.WrongOptions('--offline is not possible, no local buildconfig file')
        else:
            print("Getting buildconfig from server and store to %s" % ctx.bc_filename)
            bc = get_buildconfig(ctx.apiurl, ctx.prj, ctx.repo)
            if not ctx.bc_file:
                ctx.bc_file = open(ctx.bc_filename, "w")
            ctx.bc_file.write(decode_it(bc))
            ctx.bc_file.flush()
            if os.path.exists(config.queryconfig_cmd) and not opts.nodebugpackages:
                debug_pkgs = decode_it(
                    return_external(
                        config.queryconfig_cmd, "--dist", ctx.bc_filename, "substitute", "obs:cli_debug_packages"
                    )
                )
                if len(debug_pkgs) > 0:
                    ctx.extra_pkgs.extend(debug_pkgs.strip().split(" "))

            print("Getting buildinfo from server and store to %s" % ctx.bi_filename)
            bi_text = decode_it(
                get_buildinfo(
                    ctx.apiurl,
                    ctx.prj,
                    ctx.pac,
                    ctx.repo,
                    ctx.arch,
                    specfile=ctx.build_descr_data,
                    addlist=ctx.extra_pkgs,
                    debug=opts.buildinfo_debug,
                )
            )
            if opts.buildinfo or opts.buildinfo_debug:
                print(bi_text)
                sys.exit(0)
            if not ctx.bi_file:
                ctx.bi_file = open(ctx.bi_filename, "w")
            # maybe we should check for errors before saving the file
            ctx.bi_file.write(bi_text)
            ctx.bi_file.flush()
            if ctx.build_type == "kiwi":
                bi = Buildinfo(ctx.bi_filename, ctx.apiurl, "kiwi", list(ctx.prefer_pkgs.keys()))
                kiwipath = get_kiwipath_from_buildinfo(bi, ctx.prj, ctx.repo)
                bc = get_buildconfig(ctx.apiurl, ctx.prj, ctx.repo, kiwipath)
                ctx.bc_file.seek(0)
                ctx.bc_file.write(decode_it(bc))
                ctx.bc_file.flush()
    except HTTPError as e:
        if e.code == 404:
            # check what caused the 404
            if meta_exists(
                metatype="prj", path_args=(ctx.prj,), template_args=None, create_new=False, apiurl=ctx.apiurl
            ):
                pkg_meta_e = None
                try:
                    # take care, not to run into double trouble.
                    pkg_meta_e = meta_exists(
                        metatype="pkg",
                        path_args=(ctx.prj, ctx.pac),
                        template_args=None,
                        create_new=False,
                        apiurl=ctx.apiurl,
                    )
                except Exception:
                    pass

                if pkg_meta_e:
                    print('ERROR: Either wrong repo/arch as parameter or a parse error of .spec/.dsc/.kiwi file due to syntax error', file=sys.stderr)
                else:
                    print(
                        "The package '%s' does not exist - please rerun with '--local-package'" % ctx.pac,
                        file=sys.stderr,
                    )
            else:
                print(
                    "The project '%s' does not exist - please "
                    "rerun with '--alternative-project <alternative_project>'" % ctx.prj,
                    file=sys.stderr,
                )
            sys.exit(1)
        else:
            raise


def _parse_buildinfo(ctx):
    """Parse the buildinfo file and append the related build arguments."""
    opts = ctx.opts
    config = conf.config

    # Set default binary type if cannot be detected
    binary_type = 'rpm'
    if os.path.exists(config.queryconfig_cmd):
        binary_type = decode_it(
            return_external(config.queryconfig_cmd, "--dist", ctx.bc_filename, "binarytype")
        ).strip()
    # If binary type is set to a useless value, reset to 'rpm'
    if binary_type == 'UNDEFINED':
        binary_type = 'rpm'
    ctx.binary_type = binary_type

    ctx.bi = Buildinfo(ctx.bi_filename, ctx.apiurl, ctx.build_type, list(ctx.prefer_pkgs.keys()), binary_type)

    if ctx.bi.debuginfo and not (opts.disable_debuginfo or "--debug" in ctx.buildargs):
        ctx.buildargs.append("--debug")

    if opts.release:
        ctx.bi.release = opts.release

    if ctx.bi.release:
        ctx.buildargs.append("--release")
        ctx.buildargs.append(ctx.bi.release)

    if opts.stage:
        ctx.buildargs.append("--stage")
        ctx.buildargs.append(opts.stage)

    if opts.build_opt:
        ctx.buildargs += opts.build_opt

    if opts.buildtool_opt:
        ctx.buildargs += [f"--buildtool-opt={opt}" for opt in opts.buildtool_opt]


def _check_host_arch(ctx):
    """
    Check if the architecture of this machine matches the requested one.

    Returns an exit code when the build is impossible, otherwise ``None``.
    """
    # real arch of this machine
    # vs.
    # arch we are supposed to build for
    if ctx.vm_type != "emulator" and ctx.vm_type != "qemu":
        if ctx.bi.hostarch is not None:
            if hostarch != ctx.bi.hostarch and ctx.bi.hostarch not in can_also_build.get(hostarch, []):
                print("Error: hostarch '%s' is required." % (ctx.bi.hostarch), file=sys.stderr)
                return 1
        elif hostarch != ctx.bi.buildarch:
            if ctx.bi.buildarch not in can_also_build.get(hostarch, []):
                print(
                    "WARNING: It is guessed to build on hostarch '%s' for '%s' via QEMU user emulation."
                    % (hostarch, ctx.bi.buildarch),
                    file=sys.stderr,
                )
    return None


def _evaluate_prefer_pkgs(ctx):
    """Replace matching build dependencies with locally preferred packages."""
    ctx.rpmlist_prefers = []
    if ctx.prefer_pkgs:
        print('Evaluating preferred packages')
        for name, path in ctx.prefer_pkgs.items():
            if ctx.bi.has_dep(name):
                # We remove a preferred package from the buildinfo, so that the
                # fetcher doesn't take care about them.
                # Instead, we put it in a list which is appended to the rpmlist later.
                # At the same time, this will make sure that these packages are
                # not verified.
                ctx.bi.remove_dep(name)
                ctx.rpmlist_prefers.append((name, path))
                print(' - %s (%s)' % (name, path))


def _update_package_cache(ctx):
    """Download the packages required for the build into the local cache."""
    opts = ctx.opts
    config = conf.config

    print('Updating cache of required packages')

    urllist = []
    if not opts.download_api_only:
        # transform 'url1, url2, url3' form into a list
        if 'urllist' in config:
            if isinstance(config['urllist'], str):
                re_clist = re.compile('[, ]+')
                urllist = [i.strip() for i in re_clist.split(config['urllist'].strip())]
            else:
                urllist = config['urllist']

        # OBS 1.5 and before has no downloadurl defined in buildinfo, but it is obsolete again meanwhile.
        # we have now specific download repositories per repository. Could be removed IMHO, since the api fallback
        # is there. In worst case it'd fetch the wrong rpm...
        if ctx.bi.downloadurl:
            urllist.append(
                ctx.bi.downloadurl.replace("%", "%%") + "/%(extproject)s/%(extrepository)s/%(arch)s/%(filename)s"
            )
    if opts.disable_cpio_bulk_download:
        urllist.append('%(apiurl)s/build/%(project)s/%(repository)s/%(repoarch)s/%(repopackage)s/%(repofilename)s')

    fetcher = Fetcher(
        ctx.cache_dir,
        urllist=urllist,
        offline=opts.noinit or opts.offline,
        http_debug=config["http_debug"],
        modules=ctx.bi.modules,
        enable_cpio=not opts.disable_cpio_bulk_download and ctx.bi.enable_cpio,
        cookiejar=connection.CookieJarAuthHandler(ctx.apiurl, os.path.expanduser(config["cookiejar"]))._cookiejar,
        download_api_only=opts.download_api_only,
    )

    if not opts.trust_all_projects:
        # implicitly trust the project we are building for
        check_trusted_projects(ctx.apiurl, [i for i in ctx.bi.projects.keys() if not i == ctx.prj])

    imagefile = ""
    imagesource = ""
    imageinfo = ""
    imagebins = []
    # Check if using container preinstallimage for podman
    using_container_preinstall = (
        ctx.vm_type == "podman"
        and opts.build_opt
        and any("--vm-use-container-preinstallimage" in opt for opt in opts.build_opt)
    )

    if build_as_user(ctx.vm_type) and not using_container_preinstall:
        # preinstallimage extraction will fail because unprivileged user cannot chroot or extract devices from the tarball
        ctx.bi.preinstallimage = None
    if ctx.build_type == "preinstallimage":
        # preinstallimage would repackage just the previously built preinstallimage
        ctx.bi.preinstallimage = None

    if (
        not config["no_preinstallimage"]
        and not opts.nopreinstallimage
        and ctx.bi.preinstallimage
        and not opts.noinit
        and (
            opts.clean
            or (
                not os.path.exists(ctx.build_root + "/installed-pkg")
                and not os.path.exists(ctx.build_root + "/.build/init_buildsystem.data")
            )
        )
    ):
        (imagefile, imagesource, imageinfo, imagebins) = get_preinstall_image(
            ctx.apiurl, ctx.arch, ctx.cache_dir, ctx.bi.preinstallimage, opts.offline
        )
        if imagefile:
            # remove binaries from build deps which are included in preinstall image
            for i in ctx.bi.deps:
                if i.name in imagebins:
                    ctx.bi.remove_dep(i.name)

    ctx.imagefile = imagefile
    ctx.imagesource = imagesource
    ctx.imageinfo = imageinfo
    ctx.imagebins = imagebins

    # now update the package cache
    fetcher.run(ctx.bi)


def _run_build_cmd(ctx):
    """Assemble and run the external build tool command."""
    config = conf.config

    print('Running build')
    cmd = [
        config['build-cmd'],
        f"--root={ctx.build_root}",
        f"--rpmlist={ctx.rpmlist_filename}",
        f"--dist={ctx.bc_filename}",
        f"--arch={ctx.bi.buildarch}",
    ]
    cmd += ctx.specialcmdopts + ctx.vm_options + ctx.buildargs
    cmd += [ctx.build_descr]

    # determine if we're building under root (user == None) and use su_wrapper accordingly
    if calculate_build_root_user(ctx.vm_type) is None:
        cmd = su_wrapper(cmd)

    # change personality, if needed
    if hostarch != ctx.bi.buildarch and ctx.bi.buildarch in change_personality:
        cmd = [change_personality[ctx.bi.buildarch]] + cmd

    # record our settings for later builds
    if ctx.store and ctx.store.is_package:
        ctx.store.last_buildroot = ctx.repo, ctx.arch, ctx.vm_type

    try:
        rc = run_external(cmd[0], *cmd[1:])
        if rc:
            print()
            print(f"Build failed with exit code {rc}")
            print(f"The buildroot was: {ctx.build_root}")
            print()
            print("Cleaning the build root may fix the problem or allow you to start debugging from a well-defined state:")
            print("  - add '--clean' option to your 'osc build' command")
            print("  - run 'osc wipe [--vm-type=...]' prior running your 'osc build' command again")
            sys.exit(rc)
    except KeyboardInterrupt as keyboard_interrupt_exception:
        print("keyboard interrupt, killing build ...")
        cmd.append('--kill')
        run_external(cmd[0], *cmd[1:])
        raise keyboard_interrupt_exception


def _report_results(ctx):
    """List the packages produced by the build and optionally copy them away."""
    opts = ctx.opts
    pacdir = os.path.join(ctx.build_root, ".build.packages")
    if os.path.islink(pacdir):
        pacdir = os.readlink(pacdir)
        pacdir = os.path.join(ctx.build_root, pacdir)

    if os.path.exists(pacdir):
        (s_built, b_built) = get_built_files(pacdir, ctx.bi.buildtype, binary_type=ctx.binary_type)

        print()
        if s_built:
            print(decode_it(s_built))
        print()
        print(decode_it(b_built))

        if opts.keep_pkgs:
            for i in b_built.splitlines() + s_built.splitlines():
                shutil.copy2(i, os.path.join(opts.keep_pkgs, os.path.basename(decode_it(i))))


def main(apiurl, store, opts, argv):
    ctx = _BuildContext(apiurl, store, opts, argv)

    if not os.path.isfile(ctx.build_descr):
        raise oscerr.WrongArgs("Error: build description file named '%s' does not exist." % ctx.build_descr)

    ctx.build_type = get_build_type_from_recipe_path(ctx.build_descr).name

    ret = _prepare_buildargs(ctx)
    if ret is not None:
        return ret

    _setup_cache_files(ctx)
    _prepare_local_inputs(ctx)
    _fetch_buildinfo_and_config(ctx)
    _parse_buildinfo(ctx)

    ret = _check_host_arch(ctx)
    if ret is not None:
        return ret

    _evaluate_prefer_pkgs(ctx)
    _update_package_cache(ctx)

    ctx.old_pkg_dir = prepare_old_packages(
        ctx.opts, ctx.apiurl, ctx.prj, ctx.pacname, ctx.repo, ctx.arch, ctx.cache_dir
    )
    if ctx.old_pkg_dir is not None:
        ctx.buildargs.append("--oldpackages=%s" % ctx.old_pkg_dir)

    prepare_image_repos(ctx.bi, ctx.build_type, ctx.prefer_pkgs, ctx.opts, ctx.buildargs)
    if ctx.build_type == "kiwi":
        ctx.build_descr = expand_obsrepositories(ctx.build_descr, ctx.bi, ctx.buildargs)

    verify_packages(ctx.bi, ctx.apiurl, ctx.vm_type, ctx.opts)

    ctx.rpmlist_file, ctx.rpmlist_filename = write_rpmlist(
        ctx.bi, ctx.build_type, ctx.imagefile, ctx.imagesource, ctx.imageinfo, ctx.imagebins, ctx.rpmlist_prefers
    )

    ctx.vm_options, ctx.build_root = collect_vm_options(
        ctx.vm_type,
        ctx.vm_telnet,
        ctx.vm_memory,
        ctx.vm_disk_size,
        ctx.build_root,
        ctx.prj,
        ctx.pacname,
        ctx.repo,
        ctx.arch,
    )

    if ctx.opts.preload:
        print("Preload done for selected repo/arch.")
        sys.exit(0)

    _run_build_cmd(ctx)
    _report_results(ctx)

    if ctx.bi_file:
        ctx.bi_file.close()
    if ctx.bc_file:
        ctx.bc_file.close()
    ctx.rpmlist_file.close()

# vim: sw=4 et
