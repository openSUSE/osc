import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import osc.commandline
import osc.conf
import osc.oscerr
from osc.obs_scm.package import Package


class TestServiceCommand(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="osc_service_test_")
        self.orig_cwd = os.getcwd()
        self.oscrc = os.path.join(self.tmpdir, "oscrc")
        with open(self.oscrc, "w", encoding="utf-8") as f:
            f.write("[general]\napiurl = https://api.example.com\n[https://api.example.com]\nuser = user\npass = pass\n")
        osc.conf.get_config(override_conffile=self.oscrc)

    def tearDown(self):
        os.chdir(self.orig_cwd)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_service_mr_without_working_copy_with_service_file(self):
        service_path = os.path.join(self.tmpdir, "_service")
        with open(service_path, "w", encoding="utf-8") as f:
            f.write('<services><service name="tar_scm" mode="manual"/></services>')

        os.chdir(self.tmpdir)
        cli = osc.commandline.Osc()
        with patch("osc.obs_scm.serviceinfo.Serviceinfo.execute", return_value=0) as mock_exec:
            cli.main(argv=["osc", "service", "mr"])

        mock_exec.assert_called_once_with(os.path.realpath(self.tmpdir), "manual", None, False)

    def test_service_mr_without_working_copy_and_without_service_file_raises(self):
        os.chdir(self.tmpdir)
        cli = osc.commandline.Osc()
        with self.assertRaises(osc.oscerr.NoWorkingCopy):
            cli.main(argv=["osc", "service", "mr"])

    def test_service_mr_in_git_repo_without_obs_metadata(self):
        subprocess.run(["git", "init", "-b", "main", self.tmpdir], check=True, stdout=subprocess.DEVNULL)
        service_path = os.path.join(self.tmpdir, "_service")
        with open(service_path, "w", encoding="utf-8") as f:
            f.write('<services><service name="tar_scm" mode="manual"/></services>')

        os.chdir(self.tmpdir)
        cli = osc.commandline.Osc()
        with patch("osc.obs_scm.serviceinfo.Serviceinfo.execute", return_value=0) as mock_exec:
            cli.main(argv=["osc", "service", "mr"])

        mock_exec.assert_called_once_with(os.path.realpath(self.tmpdir), "manual", None, False)

    def test_package_run_source_services_in_git_store_with_obs_metadata(self):
        subprocess.run(["git", "init", "-b", "main", self.tmpdir], check=True, stdout=subprocess.DEVNULL)
        service_path = os.path.join(self.tmpdir, "_service")
        with open(service_path, "w", encoding="utf-8") as f:
            f.write('<services><service name="tar_scm" mode="manual"/></services>')

        os.chdir(self.tmpdir)
        with (
            patch("osc.git_scm.store.LocalGitStore.assert_is_package"),
            patch("osc.git_scm.store.GitStore.project", new="devel:tools:scm"),
            patch("osc.git_scm.store.GitStore.package", new="forge"),
            patch("osc.git_scm.store.GitStore.apiurl", new="https://api.example.com"),
        ):
            pkg = Package(".")
            self.assertTrue(pkg.is_git_store)
            with (
                patch("osc.obs_scm.serviceinfo.Serviceinfo.getProjectGlobalServices") as mock_global,
                patch("osc.obs_scm.serviceinfo.Serviceinfo.execute", return_value=0) as mock_exec,
            ):
                ret = pkg.run_source_services(mode="manual")

        self.assertEqual(ret, 0)
        mock_global.assert_called_once_with("https://api.example.com", "devel:tools:scm", "forge")
        mock_exec.assert_called_once_with(os.path.realpath(self.tmpdir), "manual", None, None)


if __name__ == "__main__":
    unittest.main()
