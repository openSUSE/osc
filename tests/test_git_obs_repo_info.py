import contextlib
import io
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from osc.commands_git.repo_info import RepoInfoCommand
from osc.gitea_api import Branch, Git, Repo


class TestRepoInfo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = tmp.name
        self.data = {
            "owner": {"login": "alice"},
            "name": "widget",
            "clone_url": "https://example.org/alice/widget.git",
            "ssh_url": "git@example.org:alice/widget.git",
        }

    def info(self, names):
        command = SimpleNamespace(gitea_conn=object(), print_gitea_settings=lambda: None)
        args = SimpleNamespace(owner_repo=("alice", "widget"))
        out = io.StringIO()
        branches = [Branch({"name": name}) for name in names]
        with patch.object(Repo, "get", return_value=Repo(self.data)) as get_repo:
            with patch.object(Branch, "list", return_value=branches) as get_branches:
                with patch("osc.gitea_api.Git", return_value=Git(self.path)), contextlib.redirect_stdout(out):
                    RepoInfoCommand.run(command, args)
        get_repo.assert_called_once_with(command.gitea_conn, "alice", "widget")
        get_branches.assert_called_once_with(command.gitea_conn, "alice", "widget")
        return out.getvalue()

    def test_without_checkout(self):
        self.data["parent"] = {"owner": {"login": "upstream"}, "name": "base"}
        self.assertEqual(self.info(["main", "fix/foo"]),
                         "Parent: upstream/base\nRemote branches:\n  alice:fix/foo\n  alice:main\n")

    def test_without_origin_or_parent(self):
        Git(self.path).init()
        self.assertEqual(self.info([]), "Parent: -\nRemote branches:\n")

    def test_matching_checkout(self):
        git = Git(self.path)
        git.init(initial_branch="main")
        git.add_remote("origin", "git@example.org:alice/widget.git")
        git._run_git(["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit",
                      "--allow-empty", "--no-gpg-sign", "-m", "init"])
        git.branch("topic/fix")
        git._run_git(["tag", "v1"])
        git._run_git(["update-ref", "refs/remotes/origin/other", "HEAD"])
        self.assertEqual(self.info(["main"]),
                         "Parent: -\nRemote branches:\n  alice:main\nLocal branches:\n  main\n  topic/fix\n")

    def test_matching_https_origin(self):
        git = Git(self.path)
        git.init()
        git.add_remote("origin", "https://example.org/alice/widget")
        self.assertIn("Local branches:", self.info([]))

    def test_unrelated_origin(self):
        git = Git(self.path)
        git.init()
        for url in (
            "https://other.org/alice/widget.git",
            "https://example.org/bob/widget",
            "https://example.org:8443/alice/widget",
            "https://[invalid",
        ):
            git.set_config("remote.origin.url", url)
            self.assertNotIn("Local branches:", self.info([]))
