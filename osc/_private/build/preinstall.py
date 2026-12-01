import os
import sys
from tempfile import NamedTemporaryFile
from urllib.request import HTTPError

from ...fetch import OscFileGrabber
from ...meter import create_text_meter


def get_preinstall_image(apiurl, arch, cache_dir, img_info, offline=False):
    """
    Searches preinstall image according to build info and downloads it to cache
    (unless offline is set to ``True`` (default: ``False``)).
    Returns preinstall image path, source and list of image binaries, which can
    be used to create rpmlist.

    .. note::
        preinstall image can be used only for new build roots!
    """
    imagefile = ""
    imagesource = ""
    info_file = "preinstallimage.info"
    img_bins = []
    for bin in img_info.findall('binary'):
        img_bins.append(bin.text)

    img_project = img_info.get('project')
    img_repository = img_info.get('repository')
    img_arch = arch
    img_pkg = img_info.get('package')
    img_file = img_info.get('filename')
    img_hdrmd5 = img_info.get('hdrmd5')
    if not img_hdrmd5:
        img_hdrmd5 = img_file
    cache_path = "%s/%s/%s/%s" % (cache_dir, img_project, img_repository, img_arch)
    ifile_path = "%s/%s" % (cache_path, img_file)
    info_file_path = "%s/%s" % (cache_path, info_file)

    imagefile = ifile_path
    imagesource = "%s/%s/%s [%s]" % (img_project, img_repository, img_pkg, img_hdrmd5)
    imageinfo = info_file_path

    if not os.path.exists(ifile_path):
        if offline:
            return "", "", "", []
        url = "%s/build/%s/%s/%s/%s/%s" % (apiurl, img_project, img_repository, img_arch, img_pkg, img_file)
        print("downloading preinstall image %s" % imagesource)
        if not os.path.exists(cache_path):
            try:
                os.makedirs(cache_path, mode=0o755)
            except OSError as e:
                print('packagecachedir is not writable for you?', file=sys.stderr)
                print(e, file=sys.stderr)
                sys.exit(1)
        progress_obj = None
        if sys.stdout.isatty():
            progress_obj = create_text_meter(use_pb_fallback=False)
        gr = OscFileGrabber(progress_obj=progress_obj)
        with NamedTemporaryFile(dir=cache_path, delete=False) as temp_file:
            try:
                gr.urlgrab(url, filename=temp_file.name, text="fetching image")
                # download ok, rename temp file to final file name
                os.rename(temp_file.name, ifile_path)
            except HTTPError as e:
                print("Failed to download! ecode:%i reason:%s" % (e.code, e.reason))
                # Clean up temp file if it still exists
                if os.path.exists(temp_file.name):
                    os.unlink(temp_file.name)
                return ("", "", "", [])

        # Also download the corresponding .info file
        if not os.path.exists(info_file_path):
            info_url = "%s/build/%s/%s/%s/%s/%s" % (apiurl, img_project, img_repository, img_arch, img_pkg, info_file)
            print("downloading preinstall image info file")
            with NamedTemporaryFile(dir=cache_path, delete=False) as temp_file:
                try:
                    gr.urlgrab(info_url, filename=temp_file.name, text="fetching image info")
                    # download ok, rename temp file to final file name
                    os.rename(temp_file.name, info_file_path)
                except HTTPError as e:
                    print("Failed to download info file! ecode:%i reason:%s" % (e.code, e.reason))
                    # Clean up temp file if it still exists
                    if os.path.exists(temp_file.name):
                        os.unlink(temp_file.name)

    return (imagefile, imagesource, imageinfo, img_bins)
