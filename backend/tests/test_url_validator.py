"""Tests for strict public GitHub HTTPS URL validation and SSRF protection."""

import pytest

from app.exceptions import ValidationError
from app.ingestion.url_validator import (
    validate_public_github_url,
    verify_public_host_and_reachability,
)


@pytest.mark.parametrize(
    "raw_url,expected_owner,expected_repo",
    [
        ("https://github.com/psf/requests", "psf", "requests"),
        ("https://github.com/psf/requests.git", "psf", "requests"),
        ("https://github.com/tiangolo/fastapi/", "tiangolo", "fastapi"),
    ],
)
def test_valid_public_github_urls(raw_url: str, expected_owner: str, expected_repo: str) -> None:
    res = validate_public_github_url(raw_url)
    assert res.owner == expected_owner
    assert res.repo == expected_repo
    assert res.normalized_url == f"https://github.com/{expected_owner}/{expected_repo}.git"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://github.com/psf/requests",
        "git://github.com/psf/requests.git",
        "file:///etc/passwd",
        "https://localhost/owner/repo",
        "https://127.0.0.1/owner/repo",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.1/owner/repo",
        "https://user:pass@github.com/psf/requests",
        "https://gitlab.com/owner/repo",
        "https://github.com/psf/requests?token=abc",
        "https://github.com/psf/requests#readme",
        "https://github.com:8443/psf/requests",
        "https://github.com/psf",
        "https://github.com/psf/../secret",
    ],
)
def test_rejects_unsafe_or_unsupported_urls(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        validate_public_github_url(bad_url)


def test_rejects_private_dns_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    validated = validate_public_github_url("https://github.com/psf/requests")
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda *_args, **_kwargs: [(2, 1, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ValidationError, match="forbidden"):
        verify_public_host_and_reachability(validated, check_remote_http=False)
