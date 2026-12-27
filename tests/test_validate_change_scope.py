"""Advisory scope only. No repository or CLI calls."""

from argparse import Namespace
from unittest.mock import patch

from scripts import validate_change_scope as scope


def test_recursive_rules_include_direct_children_and_nested_paths():
    rules = {rule.name: rule for rule in scope.RULES}
    for domain, path in (
        ("Automation/services", "backend/services/agent.py"),
        ("Backend routes/API", "backend/api/health.py"),
        ("Frontend", "frontend-svelte/package.json"),
        ("Frontend 3D/layout", "frontend-svelte/src/Root.svelte"),
        ("Ops/deploy/live system", ".github/workflows/check.yml"),
        ("Ops/deploy/live system", "deployment/example.service"),
    ):
        parent, name = path.rsplit("/", 1)
        for candidate in (path, f"{parent}/test/nested/{name}"):
            assert scope.rule_matches(rules[domain], [candidate]), candidate
    assert not scope.rule_matches(rules["Frontend"], ["frontend-svelte-copy/package.json"])


def test_advisory_paths_include_rename_deletion_and_staged_only():
    def git(args):
        assert "-z" in args
        if args[0] == "ls-files":
            return "docs/untracked\nname.md\0"
        assert "--no-renames" in args
        assert not any(arg.startswith("--diff-filter") for arg in args)
        if "--cached" in args:
            return "backend/services/old.py\0docs/moved.md\0"
        if "base...HEAD" in args:
            return "frontend-svelte/package.json\0"
        assert args[-1] == "--"
        return "docs/deleted.md\0docs/moved.md\0"

    options = Namespace(files=[], base="base", staged=False, all=False)
    staged = {"backend/services/old.py", "docs/moved.md"}
    local = staged | {"docs/untracked\nname.md", "docs/deleted.md"}
    with patch.object(scope, "run_git", side_effect=git):
        assert scope.changed_files(options) == sorted(local | {"frontend-svelte/package.json"})
        options.all = True
        assert scope.changed_files(options) == sorted(local)
        options.staged, options.all = True, False
        assert scope.changed_files(options) == sorted(staged)
