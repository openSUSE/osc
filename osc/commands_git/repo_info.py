import osc.commandline_git


class RepoInfoCommand(osc.commandline_git.GitObsCommand):
    """
    Show the parent repository and available branches

    Remote branches use owner:branch notation. Local branches are listed
    only when the current checkout's origin matches the requested repository.
    """

    name = "info"
    parent = "RepoCommand"

    def init_arguments(self):
        self.add_argument_owner_repo()

    def run(self, args):
        from osc import gitea_api

        self.print_gitea_settings()
        owner, repo = args.owner_repo
        remote = gitea_api.Repo.get(self.gitea_conn, owner, repo)
        parent = remote.parent_obj
        branches = gitea_api.Branch.list(self.gitea_conn, owner, repo)

        print("Parent:", f"{parent.owner}/{parent.repo}" if parent else "-")
        print("Remote branches:")
        for name in sorted(branch.name for branch in branches):
            print(f"  {remote.owner}:{name}")

        git = gitea_api.Git(".")
        if git.matches_origin(remote.clone_url, remote.ssh_url):
            print("Local branches:")
            for name in git.list_local_branches():
                print(f"  {name}")
