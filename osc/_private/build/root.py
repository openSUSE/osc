import getpass
import os

from ... import conf
from ...core import run_external


def calculate_prj_pac(store, opts, descr):
    project = opts.alternative_project or store.project
    if opts.local_package:
        package = os.path.splitext(os.path.basename(descr))[0]
    else:
        store.assert_is_package()
        package = store.package
    return project, package


def calculate_build_root_user(vm_type):
    if vm_type in ("kvm", "podman", "qemu"):
        return getpass.getuser()
    return None


def calculate_build_root(apihost, prj, pac, repo, arch, user=None):
    user = user or ""
    dash_user = f"-{user:s}" if user else ""
    buildroot = conf.config["build-root"] % {
        'apihost': apihost,
        'project': prj,
        'package': pac,
        'repo': repo,
        'arch': arch,
        "user": user,
        "dash_user": dash_user,
    }
    return buildroot


def build_as_user(vm_type=None):
    if not conf.config.su_wrapper:
        return True
    if calculate_build_root_user(vm_type):
        return True
    return False


def su_wrapper(cmd):
    sucmd = conf.config['su-wrapper'].split()
    if sucmd:
        if sucmd[0] == 'su':
            if sucmd[-1] == '-c':
                sucmd.pop()
            cmd = sucmd + ['-s', cmd[0], 'root', '--'] + cmd[1:]
        else:
            cmd = sucmd + cmd
    return cmd


def run_build(opts, *args):
    cmd = [conf.config['build-cmd']]
    cmd += args

    if opts.vm_type:
        cmd.extend(["--vm-type", opts.vm_type])

    user = calculate_build_root_user(opts.vm_type)
    if not user:
        cmd = su_wrapper(cmd)

    if not opts.userootforbuild:
        cmd.append('--norootforbuild')
    return run_external(cmd[0], *cmd[1:])
