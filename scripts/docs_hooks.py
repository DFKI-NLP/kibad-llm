"""
Properdocs hook that rewrites GitHub-style repository links to properdocs page URLs.

The READMEs are included via snippets, so their links (e.g. /models/README.md)
are relative to the GitHub repo root and can't be resolved by properdocs. This
hook fixes them in the rendered HTML, after snippets have been expanded.

Links into the rest of the repository are turned into GitHub URLs. Their targets are checked against the
local checkout here (a missing file is a warning, so `properdocs build --strict` fails), which is why
`lychee.toml` does not request them over the network: GitHub answers bursts of such requests from CI
runners with 503 errors.
"""

import os
from pathlib import Path
import re
from urllib.parse import unquote

import git
from properdocs.plugins import get_plugin_logger

log = get_plugin_logger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _is_file(path) -> bool:
    return "." in path


def _get_git_branch_name(repo: git.Repo) -> str:
    """Return the current branch name without crashing on detached HEAD checkouts.

    Args:
        repo: Repo object to perform check on (this one).

    Returns:
        Name of the current branch, or ref or name of the currently checked out commit, or "detached".
    """
    if repo.head.is_detached:
        return os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME") or "detached"

    try:
        return repo.active_branch.name
    except TypeError:
        return os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME") or "detached"


try:
    GIT_BRANCH_NAME: str = _get_git_branch_name(git.Repo(search_parent_directories=True)).replace(
        " ", "-"
    )
except (git.InvalidGitRepositoryError, git.GitCommandError):
    # This fallback will most probably be wrong, but the safest bet.
    GIT_BRANCH_NAME: str = "main"

# Maps href patterns (GitHub paths) to properdocs page directories
_REWRITES = [
    # fix links of specific files
    (re.compile(r'href="/models/README\.md(#[^"]*)?'), "models-readme/", "local"),
    (re.compile(r'href="/podman/faktencheck-db/README\.md(#[^"]*)?'), "podman-readme/", "local"),
    (re.compile(r'href="/data/readme\.md(#[^"]*)?'), "data-readme/", "local"),
    # fix links from the rest of the repo into docs
    (re.compile(r'href="/docs/([^"]*)?\.md'), "", "local"),
    # fix links for inside docs into the rest of the repo
    # !IMPORTANT! THIS NEEDS TO COME LAST. IT PICKS UP WHAT THE OTHER REGEXES DIDN'T!
    (re.compile(r'href="/([^"]*)?'), "", "github"),
]


def _check_repo_path(link: str, page_src: str) -> None:
    """Warn if a repository-relative link does not point at an existing file or directory.

    Args:
        link: Link target relative to the repository root, possibly URL-encoded and with a fragment or
            query.
        page_src: Source path of the docs page containing the link, used in the warning message.
    """
    path = unquote(link.split("#", 1)[0].split("?", 1)[0])
    if not (REPO_ROOT / path).exists():
        log.warning(
            f"{page_src}: link to '/{link}' points to a path that does not exist in the repository"
        )


def on_page_content(html, page, config, files):
    # Number of levels deep the page sits (e.g. 'models-readme/' → 0, 'a/b/' → 1)
    depth = page.url.strip("/").count("/") + 1
    prefix = "../" * depth

    for pattern, target, location in _REWRITES:

        def _repl(m, prefix=prefix, target=target, location=location):
            anchor = m.group(1) or ""
            if location == "local":
                # "local" paths go from the docs to the docs and don't need more fixing
                pass
            elif location == "github":
                # "github" paths go from the docs to the github repo and thus need the github link prepended
                _check_repo_path(anchor, page.file.src_path)
                prefix = f"https://github.com/DFKI-NLP/kibad-llm/{'blob' if _is_file(anchor) else 'tree'}/{GIT_BRANCH_NAME}/"
            else:
                prefix = location
            return f'href="{prefix}{target}{anchor}'

        html = pattern.sub(_repl, html)

    return html
