"""
Store class wraps access to files in the '.osc' directory.
It is meant to be used as an implementation detail of Project and Package classes
and shouldn't be used in any code outside osc.
"""


import os
from xml.etree import ElementTree as ET

from . import oscerr
from . import git_scm
from .obs_scm import Store


def get_store(path, check=True, print_warnings=False):
    """
    Return a store object that wraps SCM in given `path`:
     - Store for OBS SCM
     - GitStore for Git SCM
    """

    # if there are '.osc' and '.git' directories next to each other, '.osc' takes preference
    store = None

    if os.path.exists(os.path.join(path, Store.STORE_DIR)):
        try:
            store = Store(path, check=check)
        except oscerr.NoWorkingCopy:
            pass

    if not store:
        try:
            store = git_scm.GitStore(path, check=check)
            if print_warnings:
                git_scm.warn_experimental()
        except oscerr.NoWorkingCopy as e:
            # GitStore raises "is not a Git SCM working copy" if the path is not a git repo.
            # Any other NoWorkingCopy error indicates a valid git repo with a specific issue
            # (e.g. detached HEAD, missing metadata), which we want to propagate to the user.
            if "is not a Git SCM working copy" not in str(e):
                raise
            pass
        except PermissionError:
            pass

    if not store:
        if check:
            msg = f"Directory '{path}' is not a working copy"
            raise oscerr.NoWorkingCopy(msg)
        else:
            # return an empty Store for compatibility even if there's no '.osc' available
            store = Store(path, check=False)

    return store


def git_is_unsupported(path: str, msg: str):
    store = None
    try:
        store = get_store(path)
    except oscerr.NoWorkingCopy:
        pass

    if not store:
        # not a working copy, we're not handling it
        return

    if isinstance(store, git_scm.GitStore) or (store.is_project and store.scmurl):
        raise oscerr.NoWorkingCopy(msg)
