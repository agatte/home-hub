"""Run the deployment tests with file-only Git remotes and disposable config."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


def git_executable() -> str:
    if os.name == "nt":
        sandbox_git = Path(r"C:\Tools\Git\cmd\git.exe")
        if sandbox_git.is_file():
            return str(sandbox_git)
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is required for the disposable deploy harnesses")
    return git


def fixture_env(fixture_root: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("GIT_", "BASH_FUNC_"))
        and key.upper() not in {"BASH_ENV", "ENV"}
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_COUNT="0",
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="file",
    )
    # Mapped Sandbox files can have the host's SID. Trust only these disposable
    # repositories in this process, without changing any persistent Git config.
    config_path = fixture_root / "fixture.gitconfig"
    if not config_path.exists():
        config_path.write_text(
            "[core]\n\tautocrlf = false\n[safe]\n" + "".join(
                f"\tdirectory = {(fixture_root / name).resolve().as_posix()}\n"
                for name in ("author", "prod", "origin.git")
            ), encoding="utf-8",
        )
    # Local receive-pack drops command-scope config; a fixture-only config file
    # also covers that child process without reading the user's Git config.
    env["GIT_CONFIG_GLOBAL"] = str(config_path.resolve())
    # Process-local tool selection; do not depend on or alter machine/user PATH.
    env["PATH"] = str(Path(git_executable()).parent) + os.pathsep + env.get("PATH", "")
    return env


def bash_path(path: Path) -> str:
    resolved = path.resolve().as_posix()
    if os.name == "nt" and len(resolved) >= 3 and resolved[1:3] == ":/":
        return f"/{resolved[0].lower()}{resolved[2:]}"
    return resolved


def git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        [git_executable(), *args],
        cwd=cwd,
        env=fixture_env(cwd.parent),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.strip()
