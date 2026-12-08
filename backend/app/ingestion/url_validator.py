"""Strict validation and SSRF protection for public GitHub repository URLs."""

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.exceptions import ValidationError

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_ALLOWED_HOSTS = {"github.com"}


@dataclass(frozen=True)
class ValidatedGitHubRepo:
    owner: str
    repo: str
    normalized_url: str


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_github_url(raw_url: str) -> ValidatedGitHubRepo:
    """Validate that the URL is a safe, public GitHub HTTPS repository URL."""
    candidate = raw_url.strip()
    if not candidate:
        raise ValidationError("Repository URL must not be empty.")

    parsed = urlparse(candidate)
    if parsed.scheme != "https":
        raise ValidationError("Only HTTPS GitHub repository URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValidationError("Repository URLs must not contain embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ValidationError("Repository URLs must not contain query parameters or fragments.")
    if parsed.port is not None:
        raise ValidationError("Custom ports are not allowed in repository URLs.")

    hostname = (parsed.hostname or "").lower()
    if hostname not in _ALLOWED_HOSTS:
        raise ValidationError("Only public github.com repository URLs are supported.")

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) != 2:
        raise ValidationError(
            "Repository URL must follow the format https://github.com/<owner>/<repo>."
        )

    owner, repo = path_parts[0], path_parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not _OWNER_RE.match(owner):
        raise ValidationError("Invalid GitHub repository owner name.")
    if not _REPO_RE.match(repo) or repo in {".", ".."} or ".." in repo:
        raise ValidationError("Invalid GitHub repository name.")

    normalized_url = f"https://github.com/{owner}/{repo}.git"
    return ValidatedGitHubRepo(owner=owner, repo=repo, normalized_url=normalized_url)


def verify_public_host_and_reachability(
    validated: ValidatedGitHubRepo,
    timeout_seconds: float = 10.0,
    check_remote_http: bool = True,
) -> None:
    """Verify DNS resolution is public and inspect redirects safely without reaching internal hosts."""
    try:
        addr_info = socket.getaddrinfo("github.com", 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValidationError(f"Unable to resolve github.com: {exc}") from exc

    for entry in addr_info:
        ip_str = entry[4][0]
        if _is_forbidden_ip(ip_str):
            raise ValidationError("Resolved host address is forbidden.")

    if not check_remote_http:
        return

    web_url = f"https://github.com/{validated.owner}/{validated.repo}"
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
            resp = client.head(web_url)
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = resp.headers.get("location", "")
                redirect_parsed = urlparse(location)
                redirect_host = (redirect_parsed.hostname or "").lower()
                if redirect_parsed.scheme != "https" or redirect_host not in _ALLOWED_HOSTS:
                    raise ValidationError("Repository URL redirected outside github.com.")
            elif resp.status_code == 404:
                raise ValidationError("Public GitHub repository was not found (HTTP 404).")
            elif resp.status_code in {401, 403}:
                raise ValidationError("Repository is private or inaccessible without authentication.")
            elif resp.status_code >= 400:
                raise ValidationError(f"GitHub returned HTTP {resp.status_code} for repository.")
    except ValidationError:
        raise
    except httpx.HTTPError as exc:
        raise ValidationError(f"Failed to verify public GitHub repository: {exc}") from exc
