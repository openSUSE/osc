import os
import shutil


def prepare_image_repos(bi, build_type, prefer_pkgs, opts, buildargs):
    """
    Make packages from buildinfo available as repos for kiwi/docker/fissile.

    Builds the ``repos/`` and ``containers/`` directory trees (as symlinks
    into the package cache) and appends the required arguments to
    ``buildargs``.
    """
    # FIXME: add a new attribute to BuildType and decide based on it
    if build_type in ('kiwi', 'docker', 'podman', 'fissile', 'productcompose'):
        if os.path.lexists('repos'):
            shutil.rmtree('repos')
        if os.path.lexists('containers'):
            shutil.rmtree('containers')
        os.mkdir('repos')
        for i in bi.deps:
            if not i.extproject:
                # remove
                bi.deps.remove(i)
                continue
            if i.notmeta:
                continue
            # project
            pdir = str(i.extproject).replace(':/', ':')
            # repo
            rdir = str(i.extrepository).replace(':/', ':')
            # arch
            adir = i.repoarch
            if i.binary == 'updateinfo.xml':
                adir = 'updateinfo'
            elif i.binary == '_modulemd.yaml':
                adir = 'modulemd'
            # source fullfilename
            sffn = i.fullfilename
            filename = sffn.split("/")[-1]
            # project/repo
            if i.name.startswith("container:"):
                prdir = "containers/" + pdir + "/" + rdir
                pradir = prdir
                filename = filename[10:]
                if build_type == 'kiwi':
                    buildargs.append('--kiwi-parameter')
                    buildargs.append('--set-container-derived-from=dir://./' + prdir + "/" + filename)
            else:
                prdir = "repos/" + pdir + "/" + rdir
                # project/repo/arch
                pradir = prdir + "/" + adir
            # target fullfilename
            tffn = pradir + "/" + filename
            if not os.path.exists(os.path.join(pradir)):
                os.makedirs(os.path.join(pradir))
            if not os.path.exists(tffn):
                print("Using package: " + sffn)
                if opts.linksources:
                    os.link(sffn, tffn)
                else:
                    os.symlink(sffn, tffn)
            if prefer_pkgs:
                for name, path in prefer_pkgs.items():
                    if name == filename:
                        print("Using prefered package: " + path + "/" + filename)
                        os.unlink(tffn)

        if bi.containerannotation:
            if not os.path.exists("containers"):
                os.makedirs("containers")
            with open("containers/annotation", "wb") as f:
                f.write(bi.containerannotation.encode())

        if prefer_pkgs:
            localpkgdir = "repos/_local/"
            os.mkdir(localpkgdir)
            buildargs.append("--kiwi-parameter")
            buildargs.append("--add-repo")
            buildargs.append("--kiwi-parameter")
            buildargs.append(f"dir://./{localpkgdir}")
            buildargs.append("--kiwi-parameter")
            buildargs.append("--add-repotype")
            buildargs.append("--kiwi-parameter")
            buildargs.append("rpm-md")
            for name, path in prefer_pkgs.items():
                tffn = os.path.join(localpkgdir, os.path.basename(path))
                if opts.linksources:
                    os.link(path, tffn)
                else:
                    os.symlink(path, tffn)

    else:
        buildargs.append("--repos-directory=-")
        buildargs.append("--containers-directory=-")
