#!/usr/bin/env python3
"""Read-only HomeHub project-status drift report (Project Admin #339).

This checker is advisory by default. It compares living GitHub issue state
against a few *current* routes in the docs, never historical audit snapshots,
and never infers deployment, production health, or physical acceptance.
No GitHub mutations, working-tree writes, or project-board changes occur.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import unquote, urlsplit
from datetime import date, datetime
from pathlib import Path

REPO = "agatte/home-hub"
ISSUE_LINK = re.compile(r"https://github\.com/agatte/home-hub/issues/([0-9]+)")
CLOSED_PACKET = re.compile(r"^### #([0-9]+).*\(closed implementation\)", re.MULTILINE)
LAST_RECONCILED = re.compile(
    r"^> \*\*Last reconciled:\*\* ([0-9]{4}-[0-9]{2}-[0-9]{2})", re.MULTILINE
)
PHYSICAL_GATE_TITLE = re.compile(r"^Post-deploy physical acceptance:", re.IGNORECASE)
CURRENT_HEADING = "## Current gate-aware routing"
# Only living navigation/agent entrypoints, not dated audits or a whole-repo crawl.
KNOWLEDGE_DOCS = (
    "AGENTS.md",
    "docs/README.md",
    "docs/PROJECT_ADMIN_HUB.md",
    "docs/EXECUTION_MAP.md",
    "docs/KNOWLEDGE_WORKFLOW.md",
)
INLINE_LINK = re.compile(r"(?<!!)\[[^\]\n]+\]\((<[^>\n]+>|[^)\n]+)\)")
# Explicit single-source declarations, not NLP interpretation of dated prose.
KNOWLEDGE_STATUS_ISSUES = {
    "docs/OBSIDIAN_PERSISTENT_VAULT.md": 358,
    "docs/OBSIDIAN_SYNC_DESIGN.md": 365,
}
KNOWLEDGE_STATUS_DOCS = tuple(KNOWLEDGE_STATUS_ISSUES)
CURRENT_ISSUE_STATUS = re.compile(
    r"^> \*\*Current GitHub issue:\*\* #([1-9][0-9]*) (open|closed)$",
    re.MULTILINE,
)


def current_section(markdown: str) -> str:
    start = markdown.find(CURRENT_HEADING)
    if start < 0:
        raise ValueError("Current gate-aware routing heading is missing")
    subsequent = markdown.find("\n## ", start + len(CURRENT_HEADING))
    return markdown[start : subsequent if subsequent >= 0 else None]


def actionable_issues(markdown: str) -> set[int]:
    """Only first-column issue links in the current routing table are actionable."""
    ids: set[int] = set()
    for line in current_section(markdown).splitlines():
        if not line.startswith("| ") or line.startswith("|---"):
            continue
        first_cell = line.split("|", 2)[1]
        ids.update(int(n) for n in ISSUE_LINK.findall(first_cell))
    if not ids:
        raise ValueError("Current routing table has no linked issue owners")
    return ids


def normalize_issues(raw: object) -> dict[int, dict]:
    if isinstance(raw, dict):
        raw = raw.get("issues")
    if not isinstance(raw, list):
        raise ValueError("Snapshot must be a list of issues or {'issues': [...]} ")
    found: dict[int, dict] = {}
    for issue in raw:
        if not isinstance(issue, dict):
            raise ValueError("Invalid issue in snapshot")
        if "pull_request" in issue:
            continue
        number = issue.get("number", issue.get("issue_number"))
        state = issue.get("state")
        if type(number) is not int or state not in ("open", "closed"):
            raise ValueError("Issue number/state missing or invalid in snapshot")
        if number in found:
            raise ValueError(f"Duplicate issue #{number} in snapshot")
        found[number] = issue
    if not found:
        raise ValueError("No issues in snapshot")
    return found


def fetch_issues(repository: str = REPO) -> dict[int, dict]:
    """GET issue metadata only, bounded pagination, no token/body in output."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid repository")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    issues: list[dict] = []
    for page in range(1, 21):
        url = f"https://api.github.com/repos/{repository}/issues?state=all&per_page=100&page={page}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "HomeHub-Project-Admin-Drift",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=15
            ) as resp:
                payload = json.load(resp)
        except urllib.error.HTTPError as exc:
            raise ValueError(f"GitHub issue read failed (HTTP {exc.code})") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ValueError(f"GitHub issue read unavailable ({type(exc).__name__})") from None
        if not isinstance(payload, list):
            raise ValueError("GitHub did not return an issue list")
        # Drop bodies and nested API objects before fetching another page.
        # Pagination counts every row, including PRs that we do not report.
        fields = ("number", "issue_number", "state", "title", "updated_at")
        issues.extend(
            {key: item[key] for key in fields if key in item}
            for item in payload if isinstance(item, dict) and "pull_request" not in item
        )
        if len(payload) < 100:
            return normalize_issues(issues)
        del payload
    raise ValueError("Issue pagination limit exceeded; refusing partial results")


def check_route_date(
    execution_map: str, today: date, max_age_days: int
) -> tuple[list[str], list[str]]:
    drift: list[str] = []
    notices: list[str] = []
    match = LAST_RECONCILED.search(execution_map)
    if not match:
        drift.append("EXECUTION_MAP: missing Last reconciled YYYY-MM-DD header")
    else:
        checkpoint = date.fromisoformat(match.group(1))
        days_old = (today - checkpoint).days
        if days_old < 0:
            drift.append(f"EXECUTION_MAP: checkpoint {checkpoint} is in the future")
        elif days_old > max_age_days:
            notices.append(f"EXECUTION_MAP: checkpoint is {days_old} days old; review when useful")

    return drift, notices


def audit(
    hub: str, execution_map: str, issues: dict[int, dict], today: date, max_age_days: int = 30
) -> tuple[list[str], list[str]]:
    drift: list[str] = []
    notices: list[str] = []
    current_ids = actionable_issues(execution_map)

    for number in sorted(current_ids):
        issue = issues.get(number)
        if issue is None:
            drift.append(f"Current route #{number}: no issue result")
        elif issue["state"] != "open":
            drift.append(f"Current route #{number}: issue is {issue['state']}, not open")

    for match in CLOSED_PACKET.finditer(execution_map):
        number = int(match.group(1))
        issue = issues.get(number)
        if issue is None:
            drift.append(f"Closed implementation packet #{number}: no issue result")
        elif issue["state"] != "closed":
            drift.append(f"Closed implementation packet #{number}: issue is {issue['state']}")

    # A gate created after the implementation issue was closed must be navigable
    # from current documentation. This deliberately does not attempt to guess
    # a physical test's pass/fail or whether the release actually happened.
    current_refs = set(map(int, ISSUE_LINK.findall(hub + "\n" + current_section(execution_map))))
    for number, issue in sorted(issues.items()):
        if issue["state"] != "open" or not PHYSICAL_GATE_TITLE.match(str(issue.get("title", ""))):
            continue
        if number not in current_refs:
            drift.append(f"Open physical gate #{number}: missing current navigation link")

    date_drift, date_notices = check_route_date(execution_map, today, max_age_days)
    drift.extend(date_drift)
    notices.extend(date_notices)

    if "GitHub Projects board existence/configuration has **not** been verified" in hub:
        notices.append("GitHub Projects board inventory remains an explicitly unverified gate")

    return drift, notices


def check_knowledge_links(root: Path, documents: tuple[str, ...] = KNOWLEDGE_DOCS) -> list[str]:
    """Report broken/escaping relative links from the bounded current-doc set.

    External links and fragment-only navigation are not verified here.
    Markdown reference-style links and HTML links are also out of scope.
    """
    findings: list[str] = []
    source_root = root.resolve()
    for relative in documents:
        source = source_root / relative
        if not source.is_file() or not source.resolve().is_relative_to(source_root):
            findings.append(f"Knowledge document missing or redirected: {relative}")
            continue
        for match in INLINE_LINK.finditer(source.read_text(encoding="utf-8")):
            raw = match.group(1).strip()
            if not raw:
                continue
            target = raw[1:-1] if raw.startswith("<") and raw.endswith(">") else raw.split()[0]
            # URL schemes (including mailto) aren't filesystem paths.
            if not target or target.startswith("#") or urlsplit(target).scheme:
                continue
            if target.startswith("//"):
                continue
            local = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not local:
                continue
            destination = (source.parent / local).resolve()
            if not destination.is_relative_to(source_root):
                findings.append(f"Knowledge link escapes repository: {relative} -> {target}")
            elif not destination.exists():
                findings.append(f"Knowledge link missing: {relative} -> {target}")
    return sorted(set(findings))


def check_knowledge_status_claims(
    root: Path,
    issues: dict[int, dict],
    documents: tuple[str, ...] = KNOWLEDGE_STATUS_DOCS,
) -> list[str]:
    """Compare explicit current issue declarations with supplied issue metadata.

    Only approved knowledge entrypoints are inspected. Dated narrative prose
    and incidental issue links are deliberately NOT treated as current claims.
    This cannot verify the freshness/authenticity of the supplied issue states.
    """
    findings: list[str] = []
    source_root = root.resolve()
    for relative in documents:
        safe = Path(relative)
        source = source_root / safe
        if (
            safe.is_absolute()
            or ".." in safe.parts
            or source.is_symlink()
            or not source.is_file()
            or not source.resolve().is_relative_to(source_root)
        ):
            findings.append(f"Knowledge status document missing or unsafe: {relative}")
            continue
        declarations = CURRENT_ISSUE_STATUS.findall(source.read_text(encoding="utf-8"))
        if len(declarations) != 1:
            findings.append(
                f"Knowledge status {relative}: expected one current issue declaration, "
                f"found {len(declarations)}"
            )
            continue
        number, declared = declarations[0]
        expected = KNOWLEDGE_STATUS_ISSUES.get(relative)
        if expected is None:
            findings.append(f"Knowledge status document not allowlisted: {relative}")
            continue
        if int(number) != expected:
            findings.append(
                f"Knowledge status {relative}: expected current issue #{expected}, "
                f"found #{number}"
            )
            continue
        issue = issues.get(expected)
        if issue is None:
            findings.append(
                f"Knowledge status {relative}: current issue #{number} has no issue result"
            )
        elif issue["state"] != declared:
            findings.append(
                f"Knowledge status {relative}: declares #{number} {declared}, "
                f"GitHub reports {issue['state']}"
            )
    return findings


# Exact, structured status labels only. Never interpret historical prose as live state.
GATE_PLACEHOLDERS = frozenset(
    {"", "-", "--", "—", "tbd", "todo", "unknown", "none", "n/a", "see issue", "follow up"}
)
CLOSED_CURRENT_GATES = frozenset({"closed", "merged/closed", "closed/merged", "done"})


def check_current_gate_rows(execution_map: str, issues: dict[int, dict]) -> list[str]:
    """Optional advisory check of only the current three-column routing table.

    A missing issue link is a missing *documented* owner, not proof that the
    underlying issue has no owner. Never infer release, deployment, or physical
    acceptance from this table or the GitHub issue state.
    """
    findings: list[str] = []
    count = 0
    for line in current_section(execution_map).splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "Work / owner" or all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        count += 1
        where = f"Current routing row {count}"
        if len(cells) != 3:
            findings.append(f"{where}: expected three columns, found {len(cells)}")
            continue
        owner, gate, next_step = cells
        owners = sorted({int(number) for number in ISSUE_LINK.findall(owner)})
        if not owners:
            findings.append(f"{where}: missing owning issue link in Work / owner")
        gate_label = gate.strip("*` ").casefold()
        next_label = next_step.strip("*` ").casefold()
        if gate_label in GATE_PLACEHOLDERS:
            findings.append(f"{where}: missing concrete current gate")
        if next_label in GATE_PLACEHOLDERS:
            findings.append(f"{where}: missing concrete next step")
        if gate_label in CLOSED_CURRENT_GATES:
            for number in owners:
                if issues.get(number, {}).get("state") == "open":
                    findings.append(
                        f"{where}: current gate claims closed, but owning issue #{number} is open"
                    )
    if count == 0:
        findings.append("Current routing table has no data rows")
    return findings


def check_development_journal(
    markdown: str, issues: dict[int, dict] | None, today: date, max_age_days: int = 30
) -> tuple[list[str], list[str]]:
    """Advisory checks of recent summaries only, never historical lesson prose.

    Exact repeated paragraphs are review candidates, not semantic duplicates.
    Later issue updates may be unrelated; never infer a stale decision from them.
    """
    drift: list[str] = []
    notices: list[str] = []
    sections = re.split(r"(?m)^## ", markdown)
    recent = [s for s in sections if s.split("\n", 1)[0] == "Recent meaningful sessions"]
    if len(recent) != 1:
        return ["Journal: expected one Recent meaningful sessions section"], notices
    entries = re.split(r"(?m)^### ", recent[0])[1:]
    if not entries:
        return ["Journal: no recent session entries"], notices
    seen: set[tuple[date, str]] = set()
    paragraphs: dict[str, int] = {}
    for index, entry in enumerate(entries, 1):
        where = f"Journal entry {index}"
        heading, _, body = entry.partition("\n")
        match = re.fullmatch(r"(\d{4}-\d{2}-\d{2}) — (.+)", heading)
        if not match:
            drift.append(f"{where}: expected dated session heading")
            continue
        try:
            day = date.fromisoformat(match.group(1))
        except ValueError:
            drift.append(f"{where}: invalid date")
            continue
        key = (day, " ".join(match.group(2).split()).casefold())
        if key in seen:
            drift.append(f"{where}: repeated dated session heading")
        seen.add(key)
        age = (today - day).days
        if age < 0:
            drift.append(f"{where}: future date")
        elif age > max_age_days:
            notices.append(f"{where}: {age} days old; consider consolidation, retain unresolved gates")
        if not re.search(r"(?m)^\*\*Next(?: at this dated checkpoint)?:\*\*\s+\S", body):
            drift.append(f"{where}: missing explicit next step")
        owners = sorted({int(n) for n in ISSUE_LINK.findall(body)})
        if not owners:
            drift.append(f"{where}: missing linked owning issue/evidence")
        revisions: dict[int, str] = {}
        revision_lines = re.findall(r"(?m)^\*\*Source revisions:\*\*(.*)$", body)
        if revision_lines:
            if len(revision_lines) != 1:
                drift.append(f"{where}: expected one source revisions line")
            else:
                for item in revision_lines[0].split(";"):
                    revision = re.fullmatch(
                        r"\s*#([1-9]\d*) @ (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\s*",
                        item,
                    )
                    if not revision:
                        drift.append(f"{where}: invalid source revision marker")
                        continue
                    number = int(revision.group(1))
                    stamp = revision.group(2)
                    if number in revisions or number not in owners:
                        drift.append(f"{where}: duplicate or unlinked source revision #{number}")
                        continue
                    try:
                        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
                    except ValueError:
                        drift.append(f"{where}: invalid source revision timestamp #{number}")
                        continue
                    revisions[number] = stamp
        for number in owners:
            if issues is None:
                break
            issue = issues.get(number)
            if issue is None:
                notices.append(f"{where}: linked issue #{number} absent from supplied metadata")
                continue
            updated = issue.get("updated_at")
            if number in revisions:
                if not isinstance(updated, str):
                    notices.append(f"{where}: issue #{number} revision metadata unavailable; recheck")
                elif updated != revisions[number]:
                    notices.append(f"{where}: issue #{number} revision differs from checkpoint; recheck")
                continue
            if isinstance(updated, str):
                try:
                    updated_day = date.fromisoformat(updated[:10])
                except ValueError:
                    continue
                if updated_day > day:
                    notices.append(f"{where}: issue #{number} updated after summary date; recheck")
        for paragraph in re.split(r"\n\s*\n", body):
            normalized = " ".join(paragraph.split()).casefold()
            if not normalized:
                continue
            previous = paragraphs.get(normalized)
            if previous is not None:
                notices.append(f"{where}: exact repeated paragraph (entry {previous}); review")
            else:
                paragraphs[normalized] = index
    return drift, notices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", type=Path, help="Offline JSON issue metadata fixture")
    source.add_argument(
        "--local", action="store_true",
        help="Check local navigation, routing and journal structure without GitHub or a snapshot",
    )
    source.add_argument("--live", action="store_true", help="Read GitHub issues (no writes)")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--max-age-days", type=int, default=30)
    parser.add_argument("--strict", action="store_true", help="Exit 1 when drift is detected")
    parser.add_argument(
        "--check-doc-links",
        action="store_true",
        help="Also check relative links in the bounded current knowledge entrypoints",
    )
    parser.add_argument(
        "--check-current-gates",
        action="store_true",
        help="Also check current route owners, placeholders, and explicit closed-status contradictions",
    )
    parser.add_argument(
        "--check-knowledge-status",
        action="store_true",
        help="Check explicit current issue declarations in two bounded knowledge docs",
    )
    parser.add_argument(
        "--check-journal",
        action="store_true",
        help="Check recent journal structure and report possible consolidation candidates",
    )
    args = parser.parse_args(argv)

    if args.local and (args.check_current_gates or args.check_knowledge_status):
        parser.error("Issue-state checks require --live or --snapshot")
    if args.max_age_days < 0:
        parser.error("--max-age-days cannot be negative")
    try:
        if args.local:
            print("Local documentation only; issue state and Vault delivery unchecked.")
            issues = None
            map_path = (args.root / "docs" / "EXECUTION_MAP.md").resolve()
            if not map_path.is_relative_to(args.root.resolve()):
                raise ValueError("Execution map outside repository")
            execution_map = map_path.read_text(encoding="utf-8")
            drift, notices = check_route_date(execution_map, args.as_of, args.max_age_days)
            # No issue records here. Validate the table shape and owner links only.
            drift.extend(check_current_gate_rows(execution_map, {}))
        else:
            hub = (args.root / "docs" / "PROJECT_ADMIN_HUB.md").read_text(encoding="utf-8")
            execution_map = (args.root / "docs" / "EXECUTION_MAP.md").read_text(encoding="utf-8")
            raw = json.loads(args.snapshot.read_text(encoding="utf-8")) if args.snapshot else None
            issues = normalize_issues(raw) if args.snapshot else fetch_issues()
            drift, notices = audit(hub, execution_map, issues, args.as_of, args.max_age_days)
        if args.local or args.check_doc_links:
            drift.extend(check_knowledge_links(args.root))
        if args.local or args.check_journal:
            relative = "docs/DEVELOPMENT_JOURNAL.md"
            journal_path = (args.root / relative).resolve()
            if not journal_path.is_relative_to(args.root.resolve()):
                raise ValueError("Journal outside repository")
            drift.extend(check_knowledge_links(args.root, (relative,)))
            journal = journal_path.read_text(encoding="utf-8")
            journal_drift, journal_notices = check_development_journal(
                journal, issues, args.as_of, args.max_age_days
            )
            drift.extend(journal_drift)
            notices.extend(journal_notices)
        if issues is not None and args.check_current_gates:
            drift.extend(check_current_gate_rows(execution_map, issues))
        if issues is not None and args.check_knowledge_status:
            drift.extend(check_knowledge_status_claims(args.root, issues))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    for msg in drift:
        print(f"DRIFT: {msg}")
    for msg in notices:
        print(f"NOTICE: {msg}")
    print(f"Project Admin read-only check: {len(drift)} drift finding(s), {len(notices)} notice(s)")
    return 1 if drift and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
