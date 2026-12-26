"""Publish a verified delivery bundle as a draft pull request."""
import re
from urllib.parse import quote

import requests

from ..config import integration_setting
from .factory import IntegrationConfigError


def draft_pull_request(bundle):
    repo = integration_setting("GITHUB_REPOSITORY")
    base = integration_setting("GITHUB_BASE_BRANCH")
    token = integration_setting("GITHUB_TOKEN")
    if not token or not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", repo) or not base:
        raise IntegrationConfigError("Configure the GitHub repository, base branch and token first")
    branch = "sdlc-delivery/" + bundle["id"]
    root = "https://api.github.com/repos/" + repo
    headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}

    def request(method, path, *, missing=False, **kwargs):
        try:
            response = requests.request(method, root + path, headers=headers, timeout=20,
                                        allow_redirects=False, **kwargs)
            if missing and response.status_code == 404:
                return None
            if not response.ok or response.is_redirect:
                raise ValueError(f"GitHub returned HTTP {response.status_code}. Check repository access and retry.")
            return response.json()
        except requests.RequestException as error:
            raise ValueError("GitHub request failed. Check connectivity and retry.") from error

    owner = repo.split("/")[0]
    existing = request("GET", "/pulls", params={"head": f"{owner}:{branch}", "base": base, "state": "all"})
    if existing:
        pull = existing[0]
    else:
        if request("GET", "/git/ref/heads/" + quote(branch, safe="/"), missing=True) is None:
            base_ref = request("GET", "/git/ref/heads/" + quote(base, safe="/"))
            parent = base_ref["object"]["sha"]
            tree = request("GET", "/git/commits/" + parent)["tree"]["sha"]
            files = [{"path": f"generated/{bundle['id']}/{name}", "mode": "100644",
                      "type": "blob", "content": content} for name, content in bundle["files"].items()]
            tree = request("POST", "/git/trees", json={"base_tree": tree, "tree": files})["sha"]
            commit = request("POST", "/git/commits", json={
                "message": "Add SDLC intake prototype", "tree": tree, "parents": [parent],
            })["sha"]
            request("POST", "/git/refs", json={"ref": "refs/heads/" + branch, "sha": commit})
        pull = request("POST", "/pulls", json={
            "title": "Review generated intake prototype", "head": branch, "base": base, "draft": True,
            "body": "Approved source requirements and passing local template tests. Review coverage before merging.",
        })
    return {"url": pull["html_url"], "number": pull["number"], "repository": repo}
