from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest

from tests.support.disposable_git import bash_path, fixture_env, git, git_executable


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


def _seed_production(tmp_path: Path) -> tuple[Path, Path, Path]:
    origin = tmp_path / "origin.git"
    author = tmp_path / "author"
    prod = tmp_path / "prod"
    home = tmp_path / "home"
    author.mkdir()
    home.mkdir()

    subprocess.run(
        [git_executable(), "init", "--bare", str(origin)],
        env=fixture_env(tmp_path),
        check=True,
        capture_output=True,
    )
    git(author, "init")
    git(author, "config", "user.email", "deploy-test@example.invalid")
    git(author, "config", "user.name", "Deploy Test")

    scripts = author / "scripts"
    scripts.mkdir()
    (scripts / "deploy.sh").write_text(
        (PROJECT_ROOT / "scripts/deploy.sh").read_text(encoding="utf-8"),
        encoding="utf-8", newline="\n",
    )
    (author / "README.md").write_text("v1\n", encoding="utf-8")
    git(author, "add", "scripts/deploy.sh", "README.md")
    git(author, "update-index", "--chmod=+x", "scripts/deploy.sh")
    git(author, "commit", "-m", "seed")
    git(author, "branch", "-M", "master")
    git(author, "remote", "add", "origin", str(origin))
    git(author, "push", "-u", "origin", "master")

    subprocess.run(
        [git_executable(), "clone", "--branch", "master", str(origin), str(prod)],
        env=fixture_env(tmp_path),
        check=True,
        capture_output=True,
        text=True,
    )
    head = git(prod, "rev-parse", "HEAD")
    (prod / ".last-deployed-sha").write_text(f"{head}\n", encoding="utf-8")
    return author, prod, home


def _run_deploy(
    prod: Path,
    home: Path,
    *args: str,
    git_hook: str = "",
) -> subprocess.CompletedProcess[str]:
    command = (
        f'export HOME="{bash_path(home)}"; '
        f'cd "{bash_path(prod)}"; '
        f"{git_hook}\n"
        "bash ./scripts/deploy.sh " + " ".join(shlex.quote(arg) for arg in args)
    )
    return subprocess.run(
        [_bash_executable(), "-c", command],
        env=fixture_env(prod.parent),
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )


def test_deploy_fast_forwards_behind_production_checkout(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    (author / "README.md").write_text("v2\n", encoding="utf-8")
    git(author, "add", "README.md")
    git(author, "commit", "-m", "remote advance")
    git(author, "push")
    expected = git(author, "rev-parse", "HEAD")

    completed = _run_deploy(prod, home)

    assert completed.returncode == 0, completed.stderr
    assert git(prod, "rev-parse", "HEAD") == expected
    assert (prod / ".last-deployed-sha").read_text(encoding="utf-8").strip() == expected
    assert "Fast-forward" in completed.stdout


def _advance(author: Path, content: str, *, publish: bool = True) -> str:
    (author / "README.md").write_text(content, encoding="utf-8")
    git(author, "add", "README.md")
    git(author, "commit", "-m", content.strip())
    if publish:
        git(author, "push")
    return git(author, "rev-parse", "HEAD")


def test_deploy_exact_target_matches_fetched_commit(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    expected = _advance(author, "v2\n")

    completed = _run_deploy(prod, home, "--expected-target", expected)

    assert completed.returncode == 0, completed.stderr
    assert git(prod, "rev-parse", "HEAD") == expected
    assert (prod / ".last-deployed-sha").read_text().strip() == expected


@pytest.mark.parametrize("already_advanced", [False, True])
def test_deploy_exact_target_rejects_newer_remote_without_merge(
    tmp_path: Path, already_advanced: bool
) -> None:
    author, prod, home = _seed_production(tmp_path)
    original = git(prod, "rev-parse", "HEAD")
    marker = (prod / ".last-deployed-sha").read_bytes()
    expected = _advance(author, "v2\n")
    if already_advanced:
        git(prod, "fetch", "origin")
        git(prod, "merge", "--ff-only", expected)
    newer = _advance(author, "v3\n")
    head_before = git(prod, "rev-parse", "HEAD")

    completed = _run_deploy(prod, home, "--expected-target", expected)

    assert completed.returncode == 4
    assert "does not match expected target" in completed.stderr
    assert expected in completed.stderr and newer in completed.stderr
    assert git(prod, "rev-parse", "HEAD") == head_before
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
    head = git(prod, "rev-parse", "HEAD")
    marker = (prod / ".last-deployed-sha").read_bytes()
    _advance(author, "v2\n")
    git_hook = 'git() { printf "called\\n" >> "$HOME/git.log"; return 99; }; export -f git;'

    completed = _run_deploy(prod, home, *args, git_hook=git_hook)

    assert completed.returncode == 4, completed.stderr
    assert "Usage:" in completed.stderr
    assert not (home / "git.log").exists()
    assert git(prod, "rev-parse", "HEAD") == head
    assert git(prod, "rev-parse", "origin/master") == head
    assert (prod / ".last-deployed-sha").read_bytes() == marker


def test_deploy_merges_selected_sha_when_remote_tracking_ref_moves(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    expected = _advance(author, "v2\n")
    newer = _advance(author, "v3\n", publish=False)
    # Retain a newer object locally while origin/master still publishes v2.
    git(prod, "fetch", str(author), newer)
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
    assert git(prod, "rev-parse", "origin/master") == newer
    assert git(prod, "rev-parse", "HEAD") == expected
    assert (prod / ".last-deployed-sha").read_text().strip() == expected


def test_deploy_rejects_head_that_does_not_equal_selected_sha(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    original = git(prod, "rev-parse", "HEAD")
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
        git(prod, "checkout", "-b", "wrong-branch")
    elif mutate == "dirty_tracked":
        (prod / "README.md").write_text("dirty\n", encoding="utf-8")
    elif mutate == "missing_origin":
        git(prod, "remote", "remove", "origin")
    elif mutate == "missing_upstream":
        git(prod, "branch", "--unset-upstream")
    elif mutate == "local_only_commit":
        git(prod, "config", "user.email", "deploy-test@example.invalid")
        git(prod, "config", "user.name", "Deploy Test")
        (prod / "README.md").write_text("local\n", encoding="utf-8")
        git(prod, "add", "README.md")
        git(prod, "commit", "-m", "local-only commit")
    else:
        raise AssertionError(f"unknown mutation {mutate}")

    completed = _run_deploy(prod, home)

    assert completed.returncode == 4
    assert expected_message in completed.stderr


def test_owner_paste_selects_live_reviewed_start(tmp_path: Path) -> None:
    author, prod, home = _seed_production(tmp_path)
    first = git(prod, "rev-parse", "HEAD")
    middle = _advance(author, "intermediate\n")
    target = _advance(author, "target\n")
    git(prod, "fetch", "origin")
    marker = prod / ".last-deployed-sha"
    selector = (PROJECT_ROOT / "scripts/deploy-preflight.sh").read_text(encoding="utf-8")
    pairs = [f"{first}:{first}", f"{middle}:{middle}"]
    skill = (PROJECT_ROOT / ".agents/skills/deploy-home/SKILL.md").read_text(encoding="utf-8")
    dispatch = skill.split("```bash", 1)[1].split("```", 1)[0]

    def run(startup, *reviewed, goal=target, accepted=True, verify_ok=True):
        command = selector + """
target=$1 startup=$2 verify_ok=$3
shift 3
reviewed=("$@")
verify_installed() { [[ $verify_ok == yes ]] || return 1; echo verify; }
deploy_and_verify_homehub() { echo "upgrade $1"; }
""" + dispatch + 'echo "other component"'

        result = subprocess.run(
            [_bash_executable(), "-eu", "-c", command, "paste", goal, startup,
             "yes" if verify_ok else "no", *reviewed],
            cwd=prod, env=fixture_env(tmp_path), capture_output=True, text=True, timeout=20,
        )
        if not verify_ok:
            assert result.returncode == 1 and not result.stdout
            return
        assert result.returncode == (0 if accepted else 4), result.stderr
        if not accepted:
            assert not result.stdout
            assert "STOP before deployment" in result.stderr
        if accepted:
            assert result.stdout.splitlines()[1:] == ["other component"]
            return result.stdout.splitlines()[0]

    assert run(first, *pairs) == f"upgrade {first}"
    git(prod, "merge", "--ff-only", middle)
    run(middle, *pairs, accepted=False)  # Interrupted before marker write.
    marker.write_text(middle + "\n", encoding="utf-8")
    run(middle, pairs[0], accepted=False)  # A single stale start would fail.
    assert run(middle, *pairs) == f"upgrade {middle}"
    run(first, *pairs, accepted=False)  # No cross-product of reviewed pairs.
    assert run(first, f"{middle}:{first}") == f"upgrade {middle}"
    run(middle, "bad", *pairs, accepted=False)
    run(middle, *pairs, goal=first, accepted=False)
    assert git(prod, "rev-parse", "HEAD") == marker.read_text().strip() == middle
    completed = _run_deploy(prod, home, "--expected-target", target)
    assert completed.returncode == 0, completed.stderr
    run(target, *pairs, verify_ok=False)
    assert run(target, *pairs) == "verify"
    assert run(first, f"{target}:{first}") == "verify"
    run(first, *pairs, accepted=False)
    assert git(prod, "rev-parse", "HEAD") == marker.read_text().strip() == target
