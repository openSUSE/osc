from ... import conf


def collect_vm_options(vm_type, vm_telnet, vm_memory, vm_disk_size, build_root, prj, pacname, repo, arch):
    """
    Assemble the command line options for running the build in a VM.

    Returns a tuple of (vm options, build root). Note that the build root
    may be adjusted (a ``/.mount`` suffix is appended for some VM types).
    """
    config = conf.config

    subst = {'repo': repo, 'arch': arch, 'project': prj, 'package': pacname}
    vm_options = []
    # XXX check if build-device present
    my_build_device = ''
    if config['build-device']:
        my_build_device = config['build-device'] % subst
    else:
        # obs worker uses /root here but that collides with the
        # /root directory if the build root was used without vm
        # before
        my_build_device = build_root + '/img'

    if vm_type:
        if config['build-swap']:
            my_build_swap = config['build-swap'] % subst
        else:
            my_build_swap = build_root + '/swap'

        vm_options = [f"--vm-type={vm_type}"]
        if vm_telnet:
            vm_options += [f"--vm-telnet={vm_telnet}"]
        if vm_memory:
            vm_options += [f"--memory={vm_memory}"]
        if vm_type != 'lxc' and vm_type != 'nspawn':
            vm_options += [f"--vm-disk={my_build_device}"]
            vm_options += [f"--vm-swap={my_build_swap}"]
            vm_options += [f"--logfile={build_root}/.build.log"]
            if vm_type == 'kvm':
                if config['build-kernel']:
                    vm_options += [f"--vm-kernel={config['build-kernel']}"]
                if config['build-initrd']:
                    vm_options += [f"--vm-initrd={config['build-initrd']}"]

            build_root += '/.mount'
        if vm_disk_size:
            vm_options += [f"--vmdisk-rootsize={vm_disk_size}"]

        if config['build-vmdisk-swapsize']:
            vm_options += [f"--vmdisk-swapsize={config['build-vmdisk-swapsize']}"]
        if config['build-vmdisk-filesystem']:
            vm_options += [f"--vmdisk-filesystem={config['build-vmdisk-filesystem']}"]
        if config['build-vm-user']:
            vm_options += [f"--vm-user={config['build-vm-user']}"]

    return vm_options, build_root
