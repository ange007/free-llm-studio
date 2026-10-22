"""`rigcore.common.projectlist` - which directories are projects: ONE definition (audit 2026-10-22, F9). Standard library only.

A project is a directory directly under the projects root, or - inside `libs/` and `components/`, the two containers - a directory one level further down. A
name that starts with a dot is never one (`.worktrees`, `.debris`, `.git`: a tree of the rig, not work). It was written four times: the canvas listing in
`git._discover_projects` (dot-directories included, so `.worktrees` was offered as a project), the panel's `stores.project_dirs` (skipped them), the worker
profiles' own walk and a literal tuple of this rig's projects in a perms guard. The lister differs by where the names come from (the canvas's file API, the
file system); the definition does not: `project_paths` is it, `list_projects` is it over the file system.
"""
import os

CONTAINERS = ("libs", "components")          # directories that hold projects, one level down (a project there is `libs/x`)


def is_project_name(name):
    """A directory name that can be a project: not empty, not a dot-directory."""
    return bool(name) and not str(name).startswith(".")


def project_paths(top, children, with_containers=False):
    """The projects among `top` (the names directly under the projects root), as paths relative to it: a plain name, or `container/child` for a project inside a
    container. `children(container)` gives the container's names (None when it cannot be listed: the container stands in for its projects, since nothing says
    what is inside). `with_containers`: the container's own name is listed too (the panel's page of every directory)."""
    out = []
    for name in top:
        if not is_project_name(name):
            continue
        if name in CONTAINERS:
            if with_containers:
                out.append(name)
            kids = children(name)
            if kids is None:
                if not with_containers:
                    out.append(name)
                continue
            out.extend("%s/%s" % (name, kid) for kid in kids if is_project_name(kid))
        else:
            out.append(name)
    return out


def _listdir_sorted(path):
    try:
        return sorted(os.listdir(path))
    except OSError:
        return None


def list_projects(root, dirs_only=False, with_containers=False):
    """The projects under `root` on the file system (`project_paths` over `os.listdir`); `dirs_only` leaves out what is not a directory."""
    def keep(path):
        return not dirs_only or os.path.isdir(path)

    top = [name for name in (_listdir_sorted(root) or []) if keep(os.path.join(root, name))]

    def children(container):
        found = _listdir_sorted(os.path.join(root, container))
        return None if found is None else [kid for kid in found if keep(os.path.join(root, container, kid))]

    return project_paths(top, children, with_containers)
