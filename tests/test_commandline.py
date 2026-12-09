import argparse
import os
import shutil
import tempfile
import unittest
import unittest.mock
from urllib.error import HTTPError

from osc.commandline import Command
from osc.commandline import MainCommand
from osc.commandline import OscMainCommand
from osc.commandline import pop_project_package_from_args
from osc.commandline import pop_project_package_repository_arch_from_args
from osc.commandline import pop_project_package_targetproject_targetpackage_from_args
from osc.commandline import pop_repository_arch_from_args
from osc.core import change_request_state
from osc.oscerr import NoWorkingCopy, OscValueError
from osc.store import Store


class TestMainCommand(MainCommand):
    name = "osc-test"

    def init_arguments(self, command=None):
        self.add_argument(
            "-A",
            "--apiurl",
        )


class TestCommand(Command):
    name = "test-cmd"


OSCRC_LOCALHOST = """
[general]
apiurl = https://localhost

[https://localhost]
user=Admin
pass=opensuse
""".lstrip()


class TestCommandClasses(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="osc_test")
        os.chdir(self.tmpdir)
        self.oscrc = None

    def tearDown(self):
        try:
            shutil.rmtree(self.tmpdir)
        except OSError:
            pass

    def write_oscrc_localhost(self):
        self.oscrc = os.path.join(self.tmpdir, "oscrc")
        with open(self.oscrc, "w") as f:
            f.write(OSCRC_LOCALHOST)

    def test_load_commands(self):
        main = TestMainCommand()
        main.load_commands()

    def test_load_command(self):
        main = TestMainCommand()
        cmd = main.load_command(TestCommand, "test.osc.commands")
        self.assertTrue(str(cmd).startswith("<osc plugin test.osc.commands.TestCommand"))

    def test_parent(self):
        class Parent(TestCommand):
            name = "parent"

        class Child(TestCommand):
            name = "child"
            parent = "Parent"

        main = TestMainCommand()
        main.load_command(Parent, "test.osc.commands")
        main.load_command(Child, "test.osc.commands")

        main.parse_args(["parent", "child"])

    def test_invalid_parent(self):
        class Parent(TestCommand):
            name = "parent"

        class Child(TestCommand):
            name = "child"
            parent = "DoesNotExist"

        main = TestMainCommand()
        main.load_command(Parent, "test.osc.commands")
        main.load_command(Child, "test.osc.commands")

    def test_load_twice(self):
        class AnotherCommand(TestCommand):
            name = "another-command"
            aliases = ["test-cmd"]

        main = TestMainCommand()
        main.load_command(TestCommand, "test.osc.commands")

        # conflict between names
        self.assertRaises(argparse.ArgumentError, main.load_command, TestCommand, "test.osc.commands")

        # conflict between a name and an alias
        self.assertRaises(argparse.ArgumentError, main.load_command, AnotherCommand, "test.osc.commands")

    def test_intermixing(self):
        main = TestMainCommand()
        main.load_command(TestCommand, "test.osc.commands")

        args = main.parse_args(["test-cmd", "--apiurl", "https://example.com"])
        self.assertEqual(args.apiurl, "https://example.com")

        args = main.parse_args(["--apiurl", "https://example.com", "test-cmd"])
        self.assertEqual(args.apiurl, "https://example.com")

    def test_unknown_options(self):
        main = TestMainCommand()
        main.load_command(TestCommand, "test.osc.commands")

        args = main.parse_args(["test-cmd", "unknown-arg"])
        self.assertEqual(args.positional_args, ["unknown-arg"])

        self.assertRaises(SystemExit, main.parse_args, ["test-cmd", "--unknown-option"])

    def test_default_apiurl(self):
        class TestMainCommand(OscMainCommand):
            name = "osc-test"

        main = TestMainCommand()
        main.load_command(TestCommand, "test.osc.commands")

        self.write_oscrc_localhost()
        with unittest.mock.patch.dict(os.environ, {"OSC_CONFIG": self.oscrc}):
            args = main.parse_args(["test-cmd"])
            main.post_parse_args(args)
        self.assertEqual(args.apiurl, "https://localhost")


class TestPopProjectPackageFromArgs(unittest.TestCase):
    def _write_store(self, project=None, package=None):
        store = Store(self.tmpdir, check=False)
        store.write_string("_osclib_version", Store.STORE_VERSION)
        store.apiurl = "http://localhost"
        if project:
            store.project = project
            store.is_project = True
        if package:
            store.package = package
            store.is_project = False
            store.is_package = True

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="osc_test")
        os.chdir(self.tmpdir)

    def tearDown(self):
        try:
            shutil.rmtree(self.tmpdir)
        except OSError:
            pass

    def test_individual_args(self):
        args = ["project", "package", "another-arg"]
        project, package = pop_project_package_from_args(args)
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(args, ["another-arg"])

    def test_slash_separator(self):
        args = ["project/package", "another-arg"]
        project, package = pop_project_package_from_args(args)
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(args, ["another-arg"])

        args = ["project/", "another-arg"]
        project, package = pop_project_package_from_args(args)
        self.assertEqual(project, "project")
        self.assertEqual(package, "")
        self.assertEqual(args, ["another-arg"])

        args = ["/", "another-arg"]
        project, package = pop_project_package_from_args(args)
        self.assertEqual(project, "")
        self.assertEqual(package, "")
        self.assertEqual(args, ["another-arg"])

    def test_missing_project(self):
        args = []
        self.assertRaises(
            OscValueError,
            pop_project_package_from_args,
            args,
        )

    def test_optional_project(self):
        args = []
        project, package = pop_project_package_from_args(
            args, project_is_optional=True,
        )
        self.assertEqual(project, None)
        self.assertEqual(package, None)
        self.assertEqual(args, [])

    def test_default_project(self):
        args = []
        project, package = pop_project_package_from_args(
            args, default_project="default-project", package_is_optional=True
        )
        self.assertEqual(project, "default-project")
        self.assertEqual(package, None)
        self.assertEqual(args, [])

    def test_missing_package(self):
        args = ["project"]
        self.assertRaises(
            OscValueError,
            pop_project_package_from_args,
            args,
        )

    def test_optional_package(self):
        args = ["project"]
        project, package = pop_project_package_from_args(
            args, package_is_optional=True,
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, None)
        self.assertEqual(args, [])

    def test_default_package(self):
        args = ["project"]
        project, package = pop_project_package_from_args(
            args, package_is_optional=True, default_package="default-package",
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, None)
        self.assertEqual(args, [])

    def test_default_project_package(self):
        args = []
        project, package = pop_project_package_from_args(
            args,
            default_project="default-project",
            default_package="default-package",
            package_is_optional=True,
        )
        self.assertEqual(project, "default-project")
        self.assertEqual(package, "default-package")
        self.assertEqual(args, [])

    def test_no_working_copy(self):
        args = [".", "."]
        self.assertRaises(NoWorkingCopy, pop_project_package_from_args, args)

        args = [".", "package"]
        self.assertRaises(NoWorkingCopy, pop_project_package_from_args, args)

        args = ["project", "."]
        self.assertRaises(NoWorkingCopy, pop_project_package_from_args, args)

    def test_project_and_package_from_project_working_copy(self):
        self._write_store("store_project")

        args = [".", ".", "another-arg"]
        self.assertRaises(NoWorkingCopy, pop_project_package_from_args, args)

        args = ["."]
        project, package = pop_project_package_from_args(args, package_is_optional=True)
        self.assertEqual(project, "store_project")
        self.assertEqual(package, None)
        self.assertEqual(args, [])

        args = []
        self.assertRaises(
            NoWorkingCopy,
            pop_project_package_from_args,
            args,
            default_project=".",
            default_package=".",
        )

        args = []
        project, package = pop_project_package_from_args(
            args, default_project=".", default_package=".", package_is_optional=True
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, None)
        self.assertEqual(args, [])

    def test_project_and_package_from_package_working_copy(self):
        self._write_store("store_project", "store_package")

        args = [".", ".", "another-arg"]
        project, package = pop_project_package_from_args(args)
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(args, ["another-arg"])

        args = ["."]
        project, package = pop_project_package_from_args(args, package_is_optional=True)
        self.assertEqual(project, "store_project")
        self.assertEqual(package, None)
        self.assertEqual(args, [])

        args = []
        project, package = pop_project_package_from_args(
            args, default_project=".", default_package="."
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(args, [])

        args = []
        project, package = pop_project_package_from_args(
            args, default_project=".", default_package=".", package_is_optional=True
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(args, [])

    def test_project_requires_to_specify_package(self):
        args = ["project"]
        self.assertRaises(
            OscValueError,
            pop_project_package_from_args,
            args,
            default_project=".",
            default_package=".",
        )

        # The project from store is ignored because we've specified one.
        # Specifying a package is expected.
        self._write_store("store_project")
        args = ["project"]
        self.assertRaises(
            OscValueError,
            pop_project_package_from_args,
            args,
            default_project=".",
            default_package=".",
        )


class TestPopRepositoryArchFromArgs(unittest.TestCase):
    def test_individial_args(self):
        args = ["repo", "arch", "another-arg"]
        repo, arch = pop_repository_arch_from_args(args)
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, "arch")
        self.assertEqual(args, ["another-arg"])

    def test_slash_separator(self):
        args = ["repo/arch", "another-arg"]
        repo, arch = pop_repository_arch_from_args(args)
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, "arch")
        self.assertEqual(args, ["another-arg"])

        args = ["repo/", "another-arg"]
        repo, arch = pop_repository_arch_from_args(args)
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, "")
        self.assertEqual(args, ["another-arg"])

        args = ["/", "another-arg"]
        repo, arch = pop_repository_arch_from_args(args)
        self.assertEqual(repo, "")
        self.assertEqual(arch, "")
        self.assertEqual(args, ["another-arg"])

    def test_missing_repository(self):
        args = []
        self.assertRaises(OscValueError, pop_repository_arch_from_args, args)

    def test_optional_repository(self):
        args = []
        repo, arch = pop_repository_arch_from_args(args, repository_is_optional=True)
        self.assertEqual(repo, None)
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_default_repository(self):
        args = []
        repo, arch = pop_repository_arch_from_args(args, default_repository="repo", arch_is_optional=True)
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_missing_arch(self):
        args = ["repo"]
        self.assertRaises(OscValueError, pop_repository_arch_from_args, args)

    def test_optional_arch(self):
        args = ["repo"]
        repo, arch = pop_repository_arch_from_args(args, arch_is_optional=True)
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_default_arch(self):
        args = ["repo"]
        self.assertRaises(OscValueError, pop_repository_arch_from_args, args, default_arch="arch")


class TestPopProjectPackageRepositoryArchFromArgs(unittest.TestCase):
    def _write_store(self, project=None, package=None):
        store = Store(self.tmpdir, check=False)
        store.write_string("_osclib_version", Store.STORE_VERSION)
        store.apiurl = "http://localhost"
        if project:
            store.project = project
            store.is_project = True
        if package:
            store.package = package
            store.is_project = False
            store.is_package = True

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="osc_test")
        os.chdir(self.tmpdir)

    def tearDown(self):
        try:
            shutil.rmtree(self.tmpdir)
        except OSError:
            pass

    def test_individual_args(self):
        args = ["project", "package", "repo", "arch", "another-arg"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, "arch")
        self.assertEqual(args, ["another-arg"])

    def test_slash_separator(self):
        args = ["project/package", "repo/arch", "another-arg"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, "arch")
        self.assertEqual(args, ["another-arg"])

    def test_missing_project(self):
        args = []
        self.assertRaises(
            OscValueError, pop_project_package_repository_arch_from_args, args
        )

    def test_optional_project(self):
        args = []
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args, project_is_optional=True
        )
        self.assertEqual(project, None)
        self.assertEqual(package, None)
        self.assertEqual(repo, None)
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_default_project(self):
        args = []
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args, default_project="project", package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, None)
        self.assertEqual(repo, None)
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_missing_package(self):
        args = ["project"]
        self.assertRaises(
            OscValueError, pop_project_package_repository_arch_from_args, args
        )

    def test_optional_package(self):
        args = ["project"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args, package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, None)
        self.assertEqual(repo, None)
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_default_package(self):
        args = ["project"]
        self.assertRaises(
            OscValueError,
            pop_project_package_repository_arch_from_args,
            args, default_package="package",
            repository_is_optional=True,
        )

    def test_missing_repository(self):
        args = ["project", "package"]
        self.assertRaises(
            OscValueError, pop_project_package_repository_arch_from_args, args
        )

    def test_optional_repository(self):
        args = ["project", "package"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args, repository_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(repo, None)
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_default_repository(self):
        args = ["project", "package"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args, default_repository="repository", arch_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(repo, "repository")
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_missing_arch(self):
        args = ["project", "package", "repo"]
        self.assertRaises(
            OscValueError, pop_project_package_repository_arch_from_args, args
        )

    def test_optional_arch(self):
        args = ["project", "package", "repository"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args, arch_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(repo, "repository")
        self.assertEqual(arch, None)
        self.assertEqual(args, [])

    def test_default_arch(self):
        args = ["project", "package", "repository"]
        self.assertRaises(
            OscValueError,
            pop_project_package_repository_arch_from_args,
            args,
            default_arch="arch",
        )

    def test_no_working_copy(self):
        args = ["repo", "arch"]
        self.assertRaises(
            NoWorkingCopy,
            pop_project_package_repository_arch_from_args,
            args,
            default_project=".",
            default_package=".",
        )

    def test_working_copy(self):
        self._write_store("store_project", "store_package")
        args = ["repo", "arch"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args,
            default_project=".",
            default_package=".",
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(repo, "repo")
        self.assertEqual(arch, "arch")

    def test_working_copy_extra_arg(self):
        self._write_store("store_project", "store_package")
        args = ["repo", "arch", "another-arg"]
        # example of invalid usage, working copy is not used when there's 3+ args; [project, package, ...] are expected
        self.assertRaises(
            OscValueError,
            pop_project_package_repository_arch_from_args,
            args,
            default_project=".",
            default_package=".",
        )

    def test_working_copy_optional_arch(self):
        self._write_store("store_project", "store_package")
        args = ["repository"]
        project, package, repo, arch = pop_project_package_repository_arch_from_args(
            args,
            default_project=".",
            default_package=".",
            arch_is_optional=True,
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(repo, "repository")
        self.assertEqual(arch, None)


class TestPopProjectPackageTargetProjectTargetPackageFromArgs(unittest.TestCase):
    def _write_store(self, project=None, package=None):
        store = Store(self.tmpdir, check=False)
        store.write_string("_osclib_version", Store.STORE_VERSION)
        store.apiurl = "http://localhost"
        if project:
            store.project = project
            store.is_project = True
        if package:
            store.package = package
            store.is_project = False
            store.is_package = True

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="osc_test")
        os.chdir(self.tmpdir)

    def tearDown(self):
        try:
            shutil.rmtree(self.tmpdir)
        except OSError:
            pass

    def test_individual_args(self):
        args = ["project", "package", "target-project", "target-package", "another-arg"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, "target-project")
        self.assertEqual(target_package, "target-package")
        self.assertEqual(args, ["another-arg"])

    def test_slash_separator(self):
        args = ["project/package", "target-project/target-package", "another-arg"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, "target-project")
        self.assertEqual(target_package, "target-package")
        self.assertEqual(args, ["another-arg"])

    def test_missing_project(self):
        args = []
        self.assertRaises(
            OscValueError, pop_project_package_targetproject_targetpackage_from_args, args
        )

    def test_optional_project(self):
        args = []
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, project_is_optional=True
        )
        self.assertEqual(project, None)
        self.assertEqual(package, None)
        self.assertEqual(target_project, None)
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_default_project(self):
        args = []
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, default_project="project", package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, None)
        self.assertEqual(target_project, None)
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_missing_package(self):
        args = ["project"]
        self.assertRaises(
            OscValueError, pop_project_package_targetproject_targetpackage_from_args, args
        )

    def test_optional_package(self):
        args = ["project"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, None)
        self.assertEqual(target_project, None)
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_default_package(self):
        args = ["project"]
        self.assertRaises(
            OscValueError,
            pop_project_package_targetproject_targetpackage_from_args,
            args, default_package="package",
            target_project_is_optional=True,
        )

    def test_missing_target_project(self):
        args = ["project", "package"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, target_project_is_optional=True, target_package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, None)
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_optional_target_project(self):
        args = ["project", "package"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, target_project_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, None)
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_default_target_project(self):
        args = ["project", "package"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, default_target_project="package", target_package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, "package")
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_missing_target_package(self):
        args = ["project", "package", "target-project"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, target_package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, "target-project")
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_optional_target_package(self):
        args = ["project", "package", "target-project"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args, target_package_is_optional=True
        )
        self.assertEqual(project, "project")
        self.assertEqual(package, "package")
        self.assertEqual(target_project, "target-project")
        self.assertEqual(target_package, None)
        self.assertEqual(args, [])

    def test_default_target_package(self):
        args = ["project", "package", "target-project"]

        self.assertRaises(
            OscValueError,
            pop_project_package_targetproject_targetpackage_from_args,
            args,
            default_target_package="target-package",
        )

    def test_no_working_copy(self):
        args = ["target-project", "target-package"]
        self.assertRaises(
            NoWorkingCopy,
            pop_project_package_targetproject_targetpackage_from_args,
            args,
            default_project=".",
            default_package=".",
        )

    def test_working_copy(self):
        self._write_store("store_project", "store_package")
        args = ["target-project", "target-package"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args,
            default_project=".",
            default_package=".",
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(target_project, "target-project")
        self.assertEqual(target_package, "target-package")

    def test_working_copy_missing_target_package(self):
        self._write_store("store_project", "store_package")
        args = ["target-project"]
        project, package, target_project, target_package = pop_project_package_targetproject_targetpackage_from_args(
            args,
            default_project=".",
            default_package=".",
            target_package_is_optional=True,
        )
        self.assertEqual(project, "store_project")
        self.assertEqual(package, "store_package")
        self.assertEqual(target_project, "target-project")
        self.assertEqual(target_package, None)

    def test_working_copy_extra_arg(self):
        self._write_store("store_project", "store_package")
        args = ["target-project", "target-package", "another-arg"]
        # example of invalid usage, working copy is not used when there's 3+ args; [project, package, ...] are expected
        self.assertRaises(
            OscValueError,
            pop_project_package_targetproject_targetpackage_from_args,
            args,
        )


class TestChangeRequestStateCanFail(unittest.TestCase):
    """Regression tests for openSUSE/osc#2130: can_fail kwarg."""

    def _make_http_error(self, code, reqid="1"):
        return HTTPError(
            url=f"https://example.com/request/{reqid}",
            code=code,
            msg="Error",
            hdrs=None,
            fp=None,
        )

    def test_can_fail_suppresses_any_http_error(self):
        """can_fail=True returns None and warns instead of raising."""
        with unittest.mock.patch(
            "osc.core.http_POST", side_effect=self._make_http_error(403),
        ), unittest.mock.patch(
            "osc.output.print_msg",
        ) as warn:
            result = change_request_state("https://api", "815980", "superseded", can_fail=True)

        self.assertIsNone(result)
        self.assertEqual(warn.call_count, 1)
        # call_args is (args, kwargs); .kwargs attr exists on Python >= 3.8
        call_kwargs = warn.call_args[1] if warn.call_args else {}
        self.assertEqual(call_kwargs.get("print_to"), "warning")

    def test_without_can_fail_raises(self):
        """Without can_fail, HTTPErrors still propagate."""
        with unittest.mock.patch(
            "osc.core.http_POST", side_effect=self._make_http_error(403),
        ):
            with self.assertRaises(HTTPError):
                change_request_state("https://api", "1", "superseded")


class TestSubmitRequestGitSync(unittest.TestCase):
    """Regression tests for openSUSE/osc#2251: check git sync in osc sr."""

    def test_modified_wc_dialog_git_store_prompts_and_aborts(self):
        from osc.commandline import Osc
        from osc.oscerr import UserAbort

        cmd = Osc()
        pkg = unittest.mock.MagicMock()
        pkg.is_git_store = True
        pkg.store._git.has_changes = True

        with unittest.mock.patch("osc.core.raw_input", return_value="n"):
            with self.assertRaises(UserAbort):
                cmd.modified_wc_dialog(pkg)

    def test_submitrequest_aborts_when_obs_not_synced_to_git_head(self):
        import io
        from osc.commandline import Osc

        cmd = Osc()
        cmd.get_api_url = unittest.mock.MagicMock(return_value="https://api.opensuse.org")
        cmd._process_project_name = unittest.mock.MagicMock(side_effect=lambda x: x)

        opts = argparse.Namespace(
            cleanup=False,
            no_cleanup=False,
            no_update=False,
            message="test",
            file=None,
            supersede=None,
            diff=False,
            yes=True,
            nodevelproject=True,
            revision=None,
            separate_requests=False,
            update_link=False,
        )

        mock_pkg = unittest.mock.MagicMock()
        mock_pkg.prjname = "home:user:branches:openSUSE:Factory"
        mock_pkg.name = "mypkg"
        mock_pkg.apiurl = "https://api.opensuse.org"
        mock_pkg.is_git_store = True
        mock_pkg.islink.return_value = False
        mock_pkg.store._git.get_branch_head.return_value = "b" * 40

        dir_xml = (
            b'<directory name="mypkg" rev="5" srcmd5="abc">'
            b'<entry name="_scmsync.obsinfo" md5="123" size="100" mtime="1"/>'
            b"</directory>"
        )

        mock_obsinfo = unittest.mock.MagicMock()
        mock_obsinfo.commit = "a" * 40

        with unittest.mock.patch("osc.commandline.Path.cwd", return_value=unittest.mock.MagicMock()), \
             unittest.mock.patch("osc.core.is_project_dir", return_value=False), \
             unittest.mock.patch("osc.core.Package", return_value=mock_pkg), \
             unittest.mock.patch("osc.core.http_GET", side_effect=lambda *a, **kw: io.BytesIO(dir_xml)), \
             unittest.mock.patch("osc.obs_api.scmsync_obsinfo.ScmsyncObsinfo.from_api", return_value=mock_obsinfo):
            with self.assertRaises(SystemExit) as ctx:
                cmd.do_submitrequest("sr", opts, "openSUSE:Factory")

        self.assertIn("OBS is not synced to the current git version yet", str(ctx.exception))

    def test_submitrequest_skips_sync_check_when_revision_given(self):
        import io
        from osc.commandline import Osc

        cmd = Osc()
        cmd.get_api_url = unittest.mock.MagicMock(return_value="https://api.opensuse.org")
        cmd._process_project_name = unittest.mock.MagicMock(side_effect=lambda x: x)

        opts = argparse.Namespace(
            cleanup=False,
            no_cleanup=False,
            no_update=False,
            message="test",
            file=None,
            supersede=None,
            diff=True,
            no_pager=True,
            yes=True,
            nodevelproject=True,
            revision="4",
            separate_requests=False,
            update_link=False,
        )

        mock_pkg = unittest.mock.MagicMock()
        mock_pkg.prjname = "home:user:branches:openSUSE:Factory"
        mock_pkg.name = "mypkg"
        mock_pkg.apiurl = "https://api.opensuse.org"
        mock_pkg.is_git_store = True
        mock_pkg.islink.return_value = False

        dir_xml = b'<directory name="mypkg" rev="5" srcmd5="abc"/>'

        with unittest.mock.patch("osc.commandline.Path.cwd", return_value=unittest.mock.MagicMock()), \
             unittest.mock.patch("osc.core.is_project_dir", return_value=False), \
             unittest.mock.patch("osc.core.Package", return_value=mock_pkg), \
             unittest.mock.patch("osc.core.http_GET", side_effect=lambda *a, **kw: io.BytesIO(dir_xml)), \
             unittest.mock.patch("osc.core.server_diff", return_value=b""), \
             unittest.mock.patch("osc.obs_api.scmsync_obsinfo.ScmsyncObsinfo.from_api") as mock_from_api, \
             unittest.mock.patch("sys.stdout", new_callable=lambda: unittest.mock.MagicMock(buffer=io.BytesIO())):
            cmd.do_submitrequest("sr", opts, "openSUSE:Factory")

        mock_from_api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
