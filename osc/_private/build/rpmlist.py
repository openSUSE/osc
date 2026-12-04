from tempfile import NamedTemporaryFile


def write_rpmlist(bi, build_type, imagefile, imagesource, imageinfo, imagebins, rpmlist_prefers):
    """
    Write the list of packages to install into the build root.

    Returns a tuple of (temporary file object, file name).
    The caller is responsible for closing the file.
    """
    print('Writing build configuration')

    if build_type in ('kiwi', 'docker', 'podman', 'fissile', 'productcompose'):
        rpmlist = ['%s %s\n' % (i.name, i.fullfilename) for i in bi.deps if not i.noinstall]
    else:
        rpmlist = []
        for dep in bi.deps:
            if dep.sysroot:
                # packages installed in sysroot subdirectory need to get a prefix for init_buildsystem
                rpmlist.append("sysroot: %s %s\n" % (dep.name, dep.fullfilename))
            else:
                rpmlist.append("%s %s\n" % (dep.name, dep.fullfilename))
    for i in imagebins:
        rpmlist.append("%s preinstallimage\n" % i)
    rpmlist += ["%s %s\n" % (i[0], i[1]) for i in rpmlist_prefers]

    if imagefile:
        rpmlist.append(f"preinstallimage: {imagefile}\n")
    if imagesource:
        rpmlist.append(f"preinstallimagesource: {imagesource}\n")
    if imageinfo:
        rpmlist.append(f"preinstallimageinfo: {imageinfo}\n")

    rpmlist.append('preinstall: ' + ' '.join(bi.preinstall_list) + '\n')
    rpmlist.append('vminstall: ' + ' '.join(bi.vminstall_list) + '\n')
    rpmlist.append('runscripts: ' + ' '.join(bi.runscripts_list) + '\n')
    if build_type != 'kiwi' and build_type != 'docker' and build_type != 'podman' and build_type != 'fissile':
        if bi.noinstall_list:
            rpmlist.append('noinstall: ' + ' '.join(bi.noinstall_list) + '\n')
        if bi.installonly_list:
            rpmlist.append('installonly: ' + ' '.join(bi.installonly_list) + '\n')

    rpmlist_file = NamedTemporaryFile(mode='w+t', prefix='rpmlist.')
    rpmlist_filename = rpmlist_file.name
    rpmlist_file.writelines(rpmlist)
    rpmlist_file.flush()

    return rpmlist_file, rpmlist_filename
