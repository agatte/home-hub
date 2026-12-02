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
        git_bash = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Git/bin/bash.exe"
        )
        if git_bash.exists():
            return str(git_bash)
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is required for the deploy Git-contract harness")
    return bash


def _git_executable() -> str:
    if os.name == "nt":
        sandbox_git = Path(r"C:\Tools\Git\cmd\git.exe")
        if sandbox_git.is_file():
            return str(sandbox_git)
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is required for the deploy Git-contract harness")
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


def _seed_production(tmp_path: Path) -> tuple[Path, Path, Path]:
    origin = tmp_path / "origin.git"
    author = tmp_path / "author"
    prod = tmp_path / "prod"
    home = tmp_path / "home"
    author.mkdir()
    home.mkdir()

    subprocess.run(
        [_git_executable(), "init", "--bare", str(origin)],
        env=_fixture_env(tmp_path),
        check=True,
        capture_output=True,
    )
    _git(author, "init")
    _git(author, "config", "user.email", "deploy-test@example.invalid")
    _git(author, "config", "user.name", "Deploy Test")

    scripts = author / "scripts"
    scripts.mkdir()
    (scripts / "deploy.sh").write_text(
        (PROJECT_ROOT / "scripts/deploy.sh").read_text(encoding="utf-8"),
        encoding="utf-8", newline="\n",
    )
    (author / "README.md").write_text("v1\n", encoding="utf-8")
    _git(author, "add", "scripts/deploy.sh", "README.md")
    _git(author, "update-index", "--chmod=+x", "scripts/deploy.sh")
    _git(author, "commit", "-m", "seed")
    _git(author, "branch", "-M", "master")
    _git(author, "remote", "add", "origin", str(origin))
    _git(author, "push", "-u", "origin", "master")

    subprocess.run(
        [_git_executable(), "clone", "--branch", "master", str(origin), str(prod)],
        env=_fixture_env(tmp_path),
        check=True,
        capture_output=True,
        text=True,
    )
    head = _git(prod, "rev-parse", "HEAD")
    (prod / ".last-deployed-sha").write_text(f"{head}\n", encoding="utf-8")
    return author, prod, home


def _run_deploy(
    prod: Path,
    home: Path,
    *args: str,
    git_hook: str = "",
) -> subprocess.CompletedProcess[str]:
    command = (
        f'export HOME="{_bash_path(home)}"; '
        f'cd "{_bash_path(prod)}"; '
        f"{git_hook}\n"
        "bash ./scripts/deploy.sh " + " ".join(shlex.quote(arg) for arg in args)
    )
    return subprocess.run(
        [_bash_executable(), "-c", command],
        env=_fixture_env(prod.parent),
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )


def test_deploy_fast_forwards_behind_production_checkout(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    (author / "README.md").write_text("v2\n", encoding="utf-8")
    _git(author, "add", "README.md")
    _git(author, "commit", "-m", "remote advance")
    _git(author, "push")
    expected = _git(author, "rev-parse", "HEAD")

    completed = _run_deploy(prod, home)

    assert completed.returncode == 0, completed.stderr
    assert _git(prod, "rev-parse", "HEAD") == expected
    assert (prod / ".last-deployed-sha").read_text(encoding="utf-8").strip() == expected
    assert "Fast-forward" in completed.stdout


def _advance(author: Path, content: str, *, publish: bool = True) -> str:
    (author / "README.md").write_text(content, encoding="utf-8")
    _git(author, "add", "README.md")
    _git(author, "commit", "-m", content.strip())
    if publish:
        _git(author, "push")
    return _git(author, "rev-parse", "HEAD")


def test_deploy_exact_target_matches_fetched_commit(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    expected = _advance(author, "v2\n")

    completed = _run_deploy(prod, home, "--expected-target", expected)

    assert completed.returncode == 0, completed.stderr
    assert _git(prod, "rev-parse", "HEAD") == expected
    assert (prod / ".last-deployed-sha").read_text().strip() == expected


@pytest.mark.parametrize("already_advanced", [False, True])
def test_deploy_exact_target_rejects_newer_remote_without_merge(
    tmp_path: Path, already_advanced: bool
) -> None:
    author, prod, home = _seed_production(tmp_path)
    original = _git(prod, "rev-parse", "HEAD")
    marker = (prod / ".last-deployed-sha").read_bytes()
    expected = _advance(author, "v2\n")
    if already_advanced:
        _git(prod, "fetch", "origin")
        _git(prod, "merge", "--ff-only", expected)
    newer = _advance(author, "v3\n")
    head_before = _git(prod, "rev-parse", "HEAD")

    completed = _run_deploy(prod, home, "--expected-target", expected)

    assert completed.returncode == 4
    assert "does not match expected target" in completed.stderr
    assert expected in completed.stderr and newer in completed.stderr
    assert _git(prod, "rev-parse", "HEAD") == head_before
    assert head_before == (expected if already_advanced else original)
    assert (prod / ".last-deployed-sha").read_bytes() == marker
    assert "Changed files:" not in completed.stdout


@pytest.mark.parametrize(
    "args",
    [
        ("--expected-target",),
        ("--unknown", "a" * 40),
        ("--expected-target", ""),
        ("--expected-target", "a" * 39),
        ("--expected-target", "a" * 41),
        ("--expected-target", "A" * 40),
        ("--expected-target", "g" * 40),
        ("--expected-target", "a" * 40 + "\n"),
        ("--expected-target=" + "a" * 40,),
        ("--expected-target", "a" * 40, "extra"),
        ("--expected-target", "a" * 40, "--expected-target", "b" * 40),
        ("--",),
    ],
)
def test_deploy_rejects_arguments_before_any_git_invocation(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    author, prod, home = _seed_production(tmp_path)
    head = _git(prod, "rev-parse", "HEAD")
    marker = (prod / ".last-deployed-sha").read_bytes()
    _advance(author, "v2\n")
    git_hook = 'git() { printf "called\\n" >> "$HOME/git.log"; return 99; }; export -f git;'

    completed = _run_deploy(prod, home, *args, git_hook=git_hook)

    assert completed.returncode == 4, completed.stderr
    assert "Usage:" in completed.stderr
    assert not (home / "git.log").exists()
    assert _git(prod, "rev-parse", "HEAD") == head
    assert _git(prod, "rev-parse", "origin/master") == head
    assert (prod / ".last-deployed-sha").read_bytes() == marker


def test_deploy_merges_selected_sha_when_remote_tracking_ref_moves(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    expected = _advance(author, "v2\n")
    newer = _advance(author, "v3\n", publish=False)
    # Retain a newer object locally while origin/master still publishes v2.
    _git(prod, "fetch", str(author), newer)
    git_hook = f'''
git() {{
    if [[ "$1" == merge && "$2" == --ff-only ]]; then
        command git update-ref refs/remotes/origin/master {newer}
        printf '%s\\n' "$3" > "$HOME/merge-target"
    fi
    command git "$@"
}}
export -f git
'''

    completed = _run_deploy(prod, home, "--expected-target", expected, git_hook=git_hook)

    assert completed.returncode == 0, completed.stderr
    assert (home / "merge-target").read_text().strip() == expected
    assert _git(prod, "rev-parse", "origin/master") == newer
    assert _git(prod, "rev-parse", "HEAD") == expected
    assert (prod / ".last-deployed-sha").read_text().strip() == expected


def test_deploy_rejects_head_that_does_not_equal_selected_sha(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    original = _git(prod, "rev-parse", "HEAD")
    marker = (prod / ".last-deployed-sha").read_bytes()
    expected = _advance(author, "v2\n")
    git_hook = f'''
git() {{
    command git "$@" || return $?
    if [[ "$1" == merge && "$2" == --ff-only ]]; then
        command git update-ref HEAD {original}
    fi
}}
export -f git
'''

    completed = _run_deploy(prod, home, "--expected-target", expected, git_hook=git_hook)

    assert completed.returncode == 4
    assert "does not match selected target" in completed.stderr
    assert (prod / ".last-deployed-sha").read_bytes() == marker
    assert "Changed files:" not in completed.stdout


@pytest.mark.parametrize(
    ("mutate", "expected_message"),
    [
        ("wrong_branch", "Production checkout must be on master"),
        ("dirty_tracked", "Production checkout has tracked local changes"),
        ("missing_origin", "Production checkout is missing the permanent origin remote"),
        ("missing_upstream", "Production master must track origin/master"),
        (
            "local_only_commit",
            "Production HEAD is not an ancestor of origin/master",
        ),
    ],
)
def test_deploy_rejects_invalid_production_git_contract(
    tmp_path: Path,
    mutate: str,
    expected_message: str,
) -> None:
    _, prod, home = _seed_production(tmp_path)

    if mutate == "wrong_branch":
        _git(prod, "checkout", "-b", "wrong-branch")
    elif mutate == "dirty_tracked":
        (prod / "README.md").write_text("dirty\n", encoding="utf-8")
    elif mutate == "missing_origin":
        _git(prod, "remote", "remove", "origin")
    elif mutate == "missing_upstream":
        _git(prod, "branch", "--unset-upstream")
    elif mutate == "local_only_commit":
        _git(prod, "config", "user.email", "deploy-test@example.invalid")
        _git(prod, "config", "user.name", "Deploy Test")
        (prod / "README.md").write_text("local\n", encoding="utf-8")
        _git(prod, "add", "README.md")
        _git(prod, "commit", "-m", "local-only commit")
    else:
        raise AssertionError(f"unknown mutation {mutate}")

    completed = _run_deploy(prod, home)

    assert completed.returncode == 4
    assert expected_message in completed.stderr
