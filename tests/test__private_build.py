import getpass
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import URLError

import osc.conf
from osc._private.build.buildinfo import Buildinfo
from osc._private.build.deps import get_repo
from osc._private.build.descr import create_build_descr_data
from osc._private.build.kiwi import get_kiwipath_from_buildinfo
from osc._private.build.oldpackages import prepare_old_packages
from osc._private.build.root import build_as_user
from osc._private.build.root import calculate_build_root
from osc._private.build.root import calculate_build_root_user
from osc._private.build.root import calculate_prj_pac
from osc._private.build.root import su_wrapper
from osc._private.build.rpmlist import write_rpmlist
from osc._private.build.types import find_build_recipes
from osc._private.build.types import get_built_files
from osc._private.build.types import get_build_type
from osc._private.build.types import get_build_type_from_recipe_path
from osc._private.build.vmoptions import collect_vm_options
from osc.oscerr import OscValueError


APIURL = "https://example.com"


def make_config():
    config = osc.conf.Options()
    config["apiurl"] = APIURL
    config.setdefault("api_host_options", {})[APIURL] = {
        "apiurl": APIURL,
        "username": "user",
        "trusted_prj": [],
        "downloadurl": "",
    }
    return config


class TestBuildTypes(unittest.TestCase):
    def test_get_build_type(self):
        self.assertEqual(get_build_type("spec").binary_type, "rpm")
        self.assertEqual(get_build_type("spec").package_suffix, "rpm")
        self.assertEqual(get_build_type("spec", binary_type="deb").package_suffix, "deb")
        self.assertEqual(get_build_type("docker").name, "docker")
        with self.assertRaises(OscValueError):
            get_build_type("nosuchtype")

    def test_get_build_type_from_recipe_path(self):
        self.assertEqual(get_build_type_from_recipe_path("/some/dir/foo.spec").binary_type, "rpm")
        self.assertEqual(get_build_type_from_recipe_path("Dockerfile").name, "docker")
        self.assertEqual(get_build_type_from_recipe_path("foo.kiwi").name, "kiwi")
        with self.assertRaises(OscValueError):
            get_build_type_from_recipe_path("README.md")

    def test_find_build_recipes(self):
        with tempfile.TemporaryDirectory() as topdir:
            for fn in ("a.spec", "Dockerfile", "README.md"):
                open(os.path.join(topdir, fn), "w").close()
            result = sorted(find_build_recipes(topdir))
        self.assertEqual(result, ["Dockerfile", "a.spec"])

    def test_get_built_files(self):
        with tempfile.TemporaryDirectory() as pacdir:
            rpm_dir = os.path.join(pacdir, "RPMS", "x86_64")
            src_dir = os.path.join(pacdir, "SRPMS")
            os.makedirs(rpm_dir)
            os.makedirs(src_dir)
            rpm_file = os.path.join(rpm_dir, "foo-1.0-1.x86_64.rpm")
            src_file = os.path.join(src_dir, "foo-1.0-1.src.rpm")
            open(rpm_file, "w").close()
            open(src_file, "w").close()
            sources, binaries = get_built_files(pacdir, "spec")
        self.assertEqual(sources, src_file)
        self.assertEqual(binaries, rpm_file)


def _dep(name, fullfilename, noinstall=False, sysroot=False):
    return SimpleNamespace(name=name, fullfilename=fullfilename, noinstall=noinstall, sysroot=sysroot)


class TestWriteRpmlist(unittest.TestCase):
    def _bi(self, deps, **lists):
        return SimpleNamespace(
            deps=deps,
            preinstall_list=lists.get("preinstall_list", []),
            vminstall_list=lists.get("vminstall_list", []),
            runscripts_list=lists.get("runscripts_list", []),
            noinstall_list=lists.get("noinstall_list", []),
            installonly_list=lists.get("installonly_list", []),
        )

    def _write(self, bi, build_type, imagefile="", imagesource="", imageinfo="", imagebins=None, rpmlist_prefers=None):
        f, name = write_rpmlist(
            bi, build_type, imagefile, imagesource, imageinfo, imagebins or [], rpmlist_prefers or []
        )
        try:
            f.seek(0)
            return f.read()
        finally:
            f.close()

    def test_spec(self):
        bi = self._bi(
            [_dep("foo", "/cache/foo.rpm"), _dep("bar", "/cache/bar.rpm", sysroot=True)],
            preinstall_list=["pi1"],
            noinstall_list=["ni1"],
            installonly_list=["io1"],
        )
        content = self._write(
            bi,
            "spec",
            imagefile="/img/root.ext4",
            imagesource="p/r/pkg [md5]",
            imageinfo="/info/preinstallimage.info",
            imagebins=["bin1"],
            rpmlist_prefers=[("pref1", "/pp/pref1.rpm")],
        )
        self.assertEqual(
            content.splitlines(keepends=True),
            [
                "foo /cache/foo.rpm\n",
                "sysroot: bar /cache/bar.rpm\n",
                "bin1 preinstallimage\n",
                "pref1 /pp/pref1.rpm\n",
                "preinstallimage: /img/root.ext4\n",
                "preinstallimagesource: p/r/pkg [md5]\n",
                "preinstallimageinfo: /info/preinstallimage.info\n",
                "preinstall: pi1\n",
                "vminstall: \n",
                "runscripts: \n",
                "noinstall: ni1\n",
                "installonly: io1\n",
            ],
        )

    def test_kiwi_skips_noinstall(self):
        bi = self._bi([_dep("foo", "/c/f.rpm"), _dep("skip", "/c/s.rpm", noinstall=True)])
        content = self._write(bi, "kiwi")
        self.assertEqual(
            content.splitlines(keepends=True),
            [
                "foo /c/f.rpm\n",
                "preinstall: \n",
                "vminstall: \n",
                "runscripts: \n",
            ],
        )


class TestCollectVmOptions(unittest.TestCase):
    def setUp(self):
        osc.conf.config = osc.conf.Options()

    def test_no_vm(self):
        options, root = collect_vm_options(None, None, None, None, "/buildroot", "prj", "pac", "standard", "x86_64")
        self.assertEqual(options, [])
        self.assertEqual(root, "/buildroot")

    def test_kvm_defaults(self):
        options, root = collect_vm_options("kvm", None, None, None, "/buildroot", "prj", "pac", "standard", "x86_64")
        self.assertEqual(
            options,
            [
                "--vm-type=kvm",
                "--vm-disk=/buildroot/img",
                "--vm-swap=/buildroot/swap",
                "--logfile=/buildroot/.build.log",
            ],
        )
        self.assertEqual(root, "/buildroot/.mount")

    def test_lxc_has_no_disk(self):
        options, root = collect_vm_options("lxc", 4321, 2048, None, "/buildroot", "prj", "pac", "standard", "x86_64")
        self.assertEqual(options, ["--vm-type=lxc", "--vm-telnet=4321", "--memory=2048"])
        self.assertEqual(root, "/buildroot")

    def test_config_overrides(self):
        config = osc.conf.config
        config.build_vm_disk = "%(project)s-img"
        config.build_vm_swap = "%(arch)s-swap"
        config.build_vm_kernel = "/boot/vmlinuz"
        config.build_vm_initrd = "/boot/initrd.img"
        config.build_vm_swap_size = 512
        config.build_vm_disk_filesystem = "ext4"
        config.build_vm_user = "builder"
        options, root = collect_vm_options("kvm", 4321, 2048, 10240, "/buildroot", "prj", "pac", "standard", "x86_64")
        self.assertEqual(
            options,
            [
                "--vm-type=kvm",
                "--vm-telnet=4321",
                "--memory=2048",
                "--vm-disk=prj-img",
                "--vm-swap=x86_64-swap",
                "--logfile=/buildroot/.build.log",
                "--vm-kernel=/boot/vmlinuz",
                "--vm-initrd=/boot/initrd.img",
                "--vmdisk-rootsize=10240",
                "--vmdisk-swapsize=512",
                "--vmdisk-filesystem=ext4",
                "--vm-user=builder",
            ],
        )
        self.assertEqual(root, "/buildroot/.mount")


class TestRootHelpers(unittest.TestCase):
    def setUp(self):
        osc.conf.config = osc.conf.Options()

    def test_calculate_prj_pac_local_package(self):
        store = SimpleNamespace(project="prj", package="pac", assert_is_package=lambda: None)
        opts = SimpleNamespace(alternative_project=None, local_package=True)
        self.assertEqual(calculate_prj_pac(store, opts, "/tmp/foo.spec"), ("prj", "foo"))

    def test_calculate_prj_pac_alternative_project(self):
        store = SimpleNamespace(project="prj", package="pac", assert_is_package=lambda: None)
        opts = SimpleNamespace(alternative_project="alt", local_package=True)
        self.assertEqual(calculate_prj_pac(store, opts, "/tmp/foo.spec"), ("alt", "foo"))

    def test_calculate_prj_pac_store_package(self):
        store = SimpleNamespace(project="prj", package="pac", assert_is_package=lambda: None)
        opts = SimpleNamespace(alternative_project=None, local_package=False)
        self.assertEqual(calculate_prj_pac(store, opts, "/tmp/foo.spec"), ("prj", "pac"))

    def test_calculate_build_root(self):
        expected = "/var/tmp/build-root/standard-x86_64"
        self.assertEqual(calculate_build_root("api.example.com", "prj", "pac", "standard", "x86_64"), expected)
        expected = "/var/tmp/build-root-bob/standard-x86_64"
        self.assertEqual(
            calculate_build_root("api.example.com", "prj", "pac", "standard", "x86_64", user="bob"), expected
        )
        osc.conf.config.build_root = "%(apihost)s/%(project)s/%(package)s"
        self.assertEqual(
            calculate_build_root("api.example.com", "prj", "pac", "standard", "x86_64"), "api.example.com/prj/pac"
        )

    def test_calculate_build_root_user(self):
        self.assertEqual(calculate_build_root_user("kvm"), getpass.getuser())
        self.assertEqual(calculate_build_root_user("podman"), getpass.getuser())
        self.assertIsNone(calculate_build_root_user("xen"))
        self.assertIsNone(calculate_build_root_user(None))

    def test_build_as_user(self):
        osc.conf.config.su_wrapper = ""
        self.assertTrue(build_as_user(None))
        osc.conf.config.su_wrapper = "sudo"
        self.assertTrue(build_as_user("kvm"))
        self.assertFalse(build_as_user(None))

    def test_su_wrapper_empty(self):
        osc.conf.config.su_wrapper = ""
        self.assertEqual(su_wrapper(["build", "--arg"]), ["build", "--arg"])

    def test_su_wrapper_sudo(self):
        osc.conf.config.su_wrapper = "sudo"
        self.assertEqual(su_wrapper(["build", "--arg"]), ["sudo", "build", "--arg"])

    def test_su_wrapper_su(self):
        osc.conf.config.su_wrapper = "su -c"
        self.assertEqual(su_wrapper(["build", "--arg"]), ["su", "-s", "build", "root", "--", "--arg"])


class TestPrepareOldPackages(unittest.TestCase):
    def _opts(self, oldpackages, offline=False):
        return SimpleNamespace(oldpackages=oldpackages, offline=offline)

    def test_none(self):
        self.assertIsNone(prepare_old_packages(self._opts(None), APIURL, "prj", "pac", "standard", "x86_64", "/cache"))

    def test_absolute_path(self):
        opts = self._opts("/abs/olddir")
        self.assertEqual(
            prepare_old_packages(opts, APIURL, "prj", "pac", "standard", "x86_64", "/cache"), "/abs/olddir"
        )

    def test_relative_offline(self):
        opts = self._opts("_self", offline=True)
        self.assertEqual(prepare_old_packages(opts, APIURL, "prj", "pac", "standard", "x86_64", "/cache"), "_self")

    def test_download(self):
        with tempfile.TemporaryDirectory() as cache_dir:
            opts = self._opts("otherprj/otherpkg/standard/x86_64")
            binary = SimpleNamespace(name="foo-1.0-1.x86_64.rpm", mtime=123, size=456)
            downloaded = []

            def fake_get_binary_file(apiurl, prj, repo, arch, filename, **kwargs):
                downloaded.append((apiurl, prj, repo, arch, filename, kwargs))

            with (
                patch("osc._private.build.oldpackages.get_binarylist", return_value=[binary]),
                patch("osc._private.build.oldpackages.get_binary_file", side_effect=fake_get_binary_file),
            ):
                old_pkg_dir = prepare_old_packages(opts, APIURL, "prj", "pac", "standard", "x86_64", cache_dir)

            self.assertIsNotNone(old_pkg_dir)
            link = os.path.join(str(old_pkg_dir), "foo-1.0-1.x86_64.rpm")
            self.assertTrue(os.path.islink(link))
            target = os.path.join(cache_dir, "otherprj", "standard", "x86_64", "foo-1.0-1.x86_64.rpm")
            self.assertEqual(os.readlink(link), target)
            self.assertEqual(len(downloaded), 1)
            apiurl, prj, repo, arch, filename, kwargs = downloaded[0]
            self.assertEqual(
                (apiurl, prj, repo, arch, filename), (APIURL, "otherprj", "standard", "x86_64", "foo-1.0-1.x86_64.rpm")
            )
            self.assertEqual(kwargs["package"], "otherpkg")
            self.assertEqual(kwargs["target_filename"], target)
            self.assertEqual(kwargs["target_mtime"], 123)


class TestGetRepo(unittest.TestCase):
    def test_finds_nested_repodata(self):
        with tempfile.TemporaryDirectory() as top:
            repodata = os.path.join(top, "a", "b", "repodata")
            os.makedirs(repodata)
            open(os.path.join(repodata, "repomd.xml"), "w").close()
            self.assertEqual(get_repo(top), os.path.join(top, "a", "b"))

    def test_repodata_without_repomd(self):
        with tempfile.TemporaryDirectory() as top:
            os.makedirs(os.path.join(top, "repodata"))
            self.assertIsNone(get_repo(top))

    def test_no_repodata(self):
        with tempfile.TemporaryDirectory() as top:
            self.assertIsNone(get_repo(top))


class TestGetKiwipathFromBuildinfo(unittest.TestCase):
    def test_own_repo_in_paths(self):
        bi = SimpleNamespace(pathes=["prj/repo"])
        self.assertIsNone(get_kiwipath_from_buildinfo(bi, "prj", "repo"))

    def test_prefixes_own_repo(self):
        bi = SimpleNamespace(pathes=["other/repo"])
        self.assertEqual(get_kiwipath_from_buildinfo(bi, "prj", "repo"), ["prj/repo", "other/repo"])


# arch/hostarch are read via findtext(), i.e. they are child elements in the
# buildinfo delivered by the server; bdep data is passed as attributes
BUILDBINFO_XML = """\
<buildinfo>
  <arch>x86_64</arch>
  <hostarch>x86_64</hostarch>
  <bdep name="foo" project="home:user" repository="standard" arch="x86_64" version="1.0" release="1"/>
  <bdep name="bar" project="home:user" repository="standard" arch="noarch" version="2" release="2" epoch="3"/>
</buildinfo>
"""


class TestBuildinfo(unittest.TestCase):
    def setUp(self):
        osc.conf.config = make_config()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.filename = os.path.join(self.tmpdir.name, "_buildinfo-standard-x86_64.xml")

    def _write(self, content):
        with open(self.filename, "w") as f:
            f.write(content)

    def test_parse(self):
        self._write(BUILDBINFO_XML)
        bi = Buildinfo(self.filename, APIURL)
        self.assertEqual(bi.buildtype, "spec")
        self.assertEqual(bi.pacsuffix, "rpm")
        self.assertEqual(bi.buildarch, "x86_64")
        self.assertEqual(bi.hostarch, "x86_64")
        self.assertEqual(bi.projects, {"home:user": 1})
        self.assertEqual(len(bi.deps), 2)
        self.assertEqual(bi.deps[0].canonname, "foo-1.0-1.x86_64.rpm")
        # RpmQuery.filename() intentionally drops the epoch
        self.assertEqual(bi.deps[1].canonname, "bar-2-2.noarch.rpm")
        self.assertEqual(bi.deps[1].epoch, "3")
        self.assertTrue(bi.has_dep("foo"))
        bi.remove_dep("foo")
        self.assertFalse(bi.has_dep("foo"))
        self.assertEqual([d.name for d in bi.deps], ["bar"])

    def test_makeurls(self):
        self._write(BUILDBINFO_XML)
        bi = Buildinfo(self.filename, APIURL)
        dep = bi.deps[0]
        dep.makeurls("/cache", ["https://dl.example.com/%(extproject)s/%(extrepository)s/%(repoarch)s/%(filename)s"])
        self.assertEqual(dep.localdir, "/cache/home:user/standard/x86_64")
        self.assertEqual(dep.fullfilename, "/cache/home:user/standard/x86_64/foo-1.0-1.x86_64.rpm")
        self.assertEqual(dep.urllist, ["https://dl.example.com/home:/user/standard/x86_64/foo-1.0-1.x86_64.rpm"])

    def test_error_exits(self):
        self._write('<buildinfo arch="x86_64"><error>unresolvable: foo,bar</error></buildinfo>')
        with self.assertRaises(SystemExit) as cm:
            Buildinfo(self.filename, APIURL)
        self.assertEqual(cm.exception.code, 1)

    def test_invalid_protocol(self):
        self._write(BUILDBINFO_XML)
        with self.assertRaises(URLError):
            Buildinfo(self.filename, "ftp://example.com")


class TestCreateBuildDescrData(unittest.TestCase):
    def test_with_files_and_defines(self):
        with tempfile.TemporaryDirectory() as topdir:
            with open(os.path.join(topdir, "foo.spec"), "wb") as f:
                f.write(b"Name: foo\n")
            with open(os.path.join(topdir, "extra.inc"), "wb") as f:
                f.write(b"include data\n")
            with open(os.path.join(topdir, "_buildenv.standard.x86_64"), "wb") as f:
                f.write(b"ENV=1\n")
            with open(os.path.join(topdir, "_service"), "wb") as f:
                f.write(b"<services/>\n")
            cpio_data, prefer_pkgs = create_build_descr_data(
                os.path.join(topdir, "foo.spec"),
                build_type="spec",
                repo="standard",
                arch="x86_64",
                define=["distname openSUSE"],
                define_with=["w1"],
                define_without=["w2"],
            )
        self.assertEqual(prefer_pkgs, {})
        for name in (b"foo.spec", b"extra.inc", b"buildenv", b"_service"):
            self.assertIn(name, cpio_data)
        self.assertIn(b"%define distname openSUSE", cpio_data)
        self.assertIn(b"%define _with_w1 1", cpio_data)
        self.assertIn(b"%define _without_w2 1", cpio_data)
        self.assertIn(b"Name: foo", cpio_data)

    def test_empty(self):
        cpio_data, prefer_pkgs = create_build_descr_data(None, build_type="spec")
        self.assertIsNone(cpio_data)
        self.assertEqual(prefer_pkgs, {})


if __name__ == "__main__":
    unittest.main()
