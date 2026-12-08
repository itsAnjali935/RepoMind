"""Safe Git cloning into an isolated managed workspace."""

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.exceptions import ValidationError


@dataclass(frozen=True)
class ClonedRepoInfo:
    local_path: Path
    commit_sha: str
    default_branch: str
    total_size_bytes: int


def _directory_size_bytes(root: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for filename in filenames:
            fp = Path(dirpath) / filename
            if not fp.is_symlink():
                try:
                    total += fp.stat().st_size
                except OSError:
                    pass
    return total


def clone_public_repository(
    repo_url: str,
    target_dir: Path,
    max_repo_size_mb: int = 50,
    timeout_seconds: int = 90,
) -> ClonedRepoInfo:
    """Shallow-clone a public repository safely without running hooks or executing repo code."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_parent = Path(tempfile.mkdtemp(prefix="repomind_clone_", dir=str(target_dir.parent)))
    staging_dir = staging_parent / "repo"
    empty_hooks_dir = staging_parent / "empty_hooks"
    empty_hooks_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""

    cmd = [
        "git",
        "-c",
        "protocol.file.allow=never",
        "-c",
        f"core.hooksPath={empty_hooks_dir}",
        "-c",
        "http.followRedirects=initial",
        "clone",
        "--depth",
        "1",
        "--no-tags",
        "--single-branch",
        repo_url,
        str(staging_dir),
    ]

    try:
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0:
            stderr = (proc.stderr or "").strip()
            if "Authentication failed" in stderr or "could not read Username" in stderr:
                raise ValidationError("Repository appears private or requires authentication.")
            if "not found" in stderr.lower():
                raise ValidationError("Public GitHub repository not found.")
            raise ValidationError(f"Git clone failed: {stderr[:300] or 'unknown git error'}")

        sha_proc = subprocess.run(
            ["git", "-C", str(staging_dir), "rev-parse", "HEAD"],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        commit_sha = sha_proc.stdout.strip() if sha_proc.returncode == 0 else "unknown"

        branch_proc = subprocess.run(
            ["git", "-C", str(staging_dir), "rev-parse", "--abbrev-ref", "HEAD"],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        default_branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "main"

        # Remove .git metadata directory before size calculation and storage
        git_dir = staging_dir / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir, ignore_errors=True)

        total_bytes = _directory_size_bytes(staging_dir)
        max_bytes = max_repo_size_mb * 1024 * 1024
        if total_bytes > max_bytes:
            raise ValidationError(
                f"Repository working tree ({total_bytes / (1024 * 1024):.1f} MiB) exceeds "
                f"the configured {max_repo_size_mb} MiB limit."
            )

        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        shutil.move(str(staging_dir), str(target_dir))

        return ClonedRepoInfo(
            local_path=target_dir,
            commit_sha=commit_sha,
            default_branch=default_branch,
            total_size_bytes=total_bytes,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValidationError(f"Git clone timed out after {timeout_seconds} seconds.") from exc
    finally:
        if staging_parent.exists():
            shutil.rmtree(staging_parent, ignore_errors=True)
