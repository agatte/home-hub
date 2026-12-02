from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _bash_executable() -> str:
    if os.name == "nt":
        sandbox_bash = Path(r"C:\Tools\Git\bin\bash.exe")
        if sandbox_bash.exists():
            return str(sandbox_bash)
        git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/bin/bash.exe"
        if git_bash.exists():
            return str(git_bash)
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is required for the deploy self-update harness")
    return bash


def _git_executable() -> str:
    if os.name == "nt":
        sandbox_git = Path(r"C:\Tools\Git\cmd\git.exe")
        if sandbox_git.is_file():
            return str(sandbox_git)
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is required for the deploy self-update harness")
    return git


def _fixture_env(fixture_root: Path) -> dict[str, str]:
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
    # Trust only this test's disposable repositories when Sandbox mapping owners
    # differ; keep both this exception and LF checkout settings process-local.
    config_path = fixture_root / "fixture.gitconfig"
    if not config_path.exists():
        config_path.write_text(
            "[core]\n\tautocrlf = false\n[safe]\n" + "".join(
                f"\tdirectory = {(fixture_root / name).resolve().as_posix()}\n"
                for name in ("author", "prod", "origin.git")
            ), encoding="utf-8",
        )
    env["GIT_CONFIG_GLOBAL"] = str(config_path.resolve())
    env["PATH"] = str(Path(_git_executable()).parent) + os.pathsep + env.get("PATH", "")
    return env


def _bash_path(path: Path) -> str:
    resolved = path.resolve().as_posix()
    if os.name == "nt" and len(resolved) >= 3 and resolved[1:3] == ":/":
        return f"/{resolved[0].lower()}{resolved[2:]}"
    return resolved


def _git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        [_git_executable(), *args],
        cwd=cwd,
        env=_fixture_env(cwd.parent),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.strip()


def _write_deploy_script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.mark.parametrize(
    ("exact_target", "advance_on_reexec"),
    [(False, False), (True, False), (True, True), (False, True)],
)
def test_deploy_reexecs_new_body_after_pull(
    tmp_path: Path, exact_target: bool, advance_on_reexec: bool
):
    origin = tmp_path / "origin.git"
    author = tmp_path / "author"
    prod = tmp_path / "prod"
    home = tmp_path / "home"
    author.mkdir()
    home.mkdir()

    subprocess.run(
        [_git_executable(), "init", "--bare", str(origin)],
        env=_fixture_env(tmp_path), check=True, capture_output=True,
    )
    _git(author, "init")
    _git(author, "config", "user.email", "deploy-test@example.invalid")
    _git(author, "config", "user.name", "Deploy Test")

    deploy_source = (PROJECT_ROOT / "scripts/deploy.sh").read_text(encoding="utf-8")
    deploy_path = author / "scripts/deploy.sh"
    _write_deploy_script(deploy_path, deploy_source)
    _git(author, "add", "scripts/deploy.sh")
    _git(author, "update-index", "--chmod=+x", "scripts/deploy.sh")
    _git(author, "commit", "-m", "initial deploy script")
    _git(author, "branch", "-M", "master")
    _git(author, "remote", "add", "origin", str(origin))
    _git(author, "push", "-u", "origin", "master")
    first_sha = _git(author, "rev-parse", "HEAD")

    subprocess.run(
        [_git_executable(), "clone", "--branch", "master", str(origin), str(prod)],
        env=_fixture_env(tmp_path),
        check=True,
        capture_output=True,
        text=True,
    )
    (prod / ".last-deployed-sha").write_text(f"{first_sha}\n", encoding="utf-8")

    marker_line = (
        "printf 'new-body\\n' >> \"$HOME/reexec.log\"\n"
        "printf '%s\\n' \"$@\" > \"$HOME/reexec-args\"\n"
    )
    updated_source = deploy_source.replace(
        "set -euo pipefail\n",
        f"set -euo pipefail\n{marker_line}",
        1,
    )
    assert updated_source != deploy_source

    _write_deploy_script(deploy_path, updated_source)
    _git(author, "add", "scripts/deploy.sh")
    _git(author, "update-index", "--chmod=+x", "scripts/deploy.sh")
    _git(author, "commit", "-m", "update deploy script body")
    _git(author, "push")
    second_sha = _git(author, "rev-parse", "HEAD")

    git_hook = ""
    final_sha = second_sha
    if advance_on_reexec:
        (author / "README.md").write_text("newer remote\n", encoding="utf-8")
        _git(author, "add", "README.md")
        _git(author, "commit", "-m", "advance after selection")
        final_sha = _git(author, "rev-parse", "HEAD")
        # Make the object available without advancing master until reexec fetch.
        _git(author, "push", "origin", f"{final_sha}:refs/heads/future")
        git_hook = f'''
git() {{
    if [[ "$1" == fetch ]]; then
        if [[ -f "$HOME/fetched-once" ]]; then
            command git --git-dir={shlex.quote(_bash_path(origin))} update-ref refs/heads/master {final_sha}
        fi
        : > "$HOME/fetched-once"
    fi
    command git "$@"
}}
export -f git
'''
    args = f"--expected-target {second_sha}" if exact_target else ""
    # Git for Windows cannot replace a script held open by bash. Load the
    # initial body into memory but retain its actual $0/args; self-reexec still
    # executes the updated file through the script's real exec path. Linux
    # exercises direct file execution throughout.
    invocation = (
        f'bash -c "$(cat ./scripts/deploy.sh)" ./scripts/deploy.sh {args}'
        if os.name == "nt" else f"bash ./scripts/deploy.sh {args}"
    )
    shell_command = (
        f'export HOME="{_bash_path(home)}"; '
        f'cd "{_bash_path(prod)}"; '
        f"{git_hook}\n" + invocation
    )
    completed = subprocess.run(
        [_bash_executable(), "-c", shell_command],
        env=_fixture_env(tmp_path),
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )

    expected_exit = 4 if exact_target and advance_on_reexec else 0
    assert completed.returncode == expected_exit, completed.stderr
    reexec_log = home / "reexec.log"
    assert reexec_log.exists(), completed.stdout
    assert reexec_log.read_text(encoding="utf-8").splitlines() == ["new-body"]
    forwarded_args = (home / "reexec-args").read_text(encoding="utf-8").splitlines()
    assert forwarded_args == (["--expected-target", second_sha] if exact_target else [""])
    assert completed.stdout.count("deploy.sh changed during remote synchronization") == 1
    if exact_target and advance_on_reexec:
        assert completed.returncode == 4, completed.stderr
        assert "does not match expected target" in completed.stderr
        assert second_sha in completed.stderr and final_sha in completed.stderr
        assert _git(prod, "rev-parse", "HEAD") == second_sha
        assert _git(prod, "rev-parse", "origin/master") == final_sha
        assert (prod / ".last-deployed-sha").read_text().strip() == first_sha
        assert "Deploying " not in completed.stdout
        assert "Changed files:" not in completed.stdout
        return

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.count("Deploying ") == 1
    assert completed.stdout.count("Changed files:") == 1
    assert _git(prod, "rev-parse", "HEAD") == final_sha
    assert (prod / ".last-deployed-sha").read_text(encoding="utf-8").strip() == final_sha
