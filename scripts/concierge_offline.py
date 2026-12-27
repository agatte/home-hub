"""Typed, synthetic-only Concierge 0.1 read harness for HomeHub #262."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import Enum, auto
from zoneinfo import ZoneInfo

SITE = ZoneInfo("America/Indiana/Indianapolis")
SNAPSHOT_MAX_AGE = timedelta(minutes=5)
ROOMS = frozenset({"bedroom", "kitchen", "living_room"})


def _utc(instant: datetime) -> datetime:
    if not isinstance(instant, datetime) or instant.utcoffset() is None:
        raise ValueError("Timestamps must be timezone-aware")
    return instant.astimezone(UTC)


class Tool(Enum):
    CURRENT = "current"
    HISTORY = "history"
    PREFERENCE = "preference"


class Intent(Enum):
    READ = auto()
    ACTION = auto()
    MIXED = auto()


class Followup(Enum):
    DATE = auto()
    ROOM = auto()


@dataclass(frozen=True)
class Request:
    intent: Intent
    tool: Tool
    day: str | None = None
    start: str | None = None
    end: str | None = None
    room: str | None = None
    followup: Followup | None = None


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    def contains(self, instant: datetime) -> bool:
        return _utc(self.start) <= _utc(instant) < _utc(self.end)


@dataclass(frozen=True)
class ReadPlan:
    tool: Tool
    window: Window | None = None
    room: str | None = None


class EvidenceKind(Enum):
    STATE = auto()
    DEVICE_WAKE = auto()
    ACTIVITY_RECORD = auto()
    COMMAND_RECEIPT = auto()
    PHYSICAL_OUTCOME = auto()
    PREFERENCE = auto()


@dataclass(frozen=True)
class EvidenceId:
    kind: EvidenceKind
    number: int

    def __post_init__(self) -> None:
        if type(self.kind) is not EvidenceKind or type(self.number) is not int or self.number < 1:
            raise ValueError("Invalid typed evidence ID")


class HouseState(Enum):
    HOME = "Home"
    AWAY = "Away"
    WINDING_DOWN = "Winding Down"
    SLEEPING = "Sleeping"


class Activity(Enum):
    GENERAL = "General"
    WORKING = "Working"
    WATCHING = "Watching"
    RELAX = "Relax"


@dataclass(frozen=True)
class State:
    id: EvidenceId
    house: HouseState
    activity: Activity | None = None


@dataclass(frozen=True)
class DeviceWake:
    id: EvidenceId


@dataclass(frozen=True)
class Event:
    id: EvidenceId
    at: datetime
    room: str | None


@dataclass(frozen=True)
class ActivityRecord(Event):
    activity: Activity
    note: str = ""  # Deliberately untrusted and never rendered.


@dataclass(frozen=True)
class CommandReceipt(Event):
    brightness: int


@dataclass(frozen=True)
class PhysicalOutcome(Event):
    receipt: EvidenceId
    brightness: int


class PreferenceSource(Enum):
    CONFIRMED = "Confirmed brightness preference"
    OBSERVED = "Observed brightness evidence"


@dataclass(frozen=True)
class Preference:
    id: EvidenceId
    room: str
    light: int
    brightness: int
    source: PreferenceSource


type Evidence = State | DeviceWake | ActivityRecord | CommandReceipt | PhysicalOutcome | Preference
type HistoricalEvent = ActivityRecord | CommandReceipt | PhysicalOutcome

EVIDENCE_KINDS = {
    State: EvidenceKind.STATE,
    DeviceWake: EvidenceKind.DEVICE_WAKE,
    ActivityRecord: EvidenceKind.ACTIVITY_RECORD,
    CommandReceipt: EvidenceKind.COMMAND_RECEIPT,
    PhysicalOutcome: EvidenceKind.PHYSICAL_OUTCOME,
    Preference: EvidenceKind.PREFERENCE,
}


def _validate_evidence(rows: tuple[Evidence, ...], *allowed: type[Evidence]) -> None:
    seen: set[EvidenceId] = set()
    for row in rows:
        row_type = type(row)
        if (row_type not in allowed or type(row.id) is not EvidenceId
                or row.id.kind is not EVIDENCE_KINDS[row_type]):
            raise ValueError("Evidence row and ID kind must match the read tool")
        if row.id in seen:
            raise ValueError("Duplicate evidence ID")
        seen.add(row.id)
        if isinstance(row, PhysicalOutcome) and (
            type(row.receipt) is not EvidenceId or row.receipt.kind is not EvidenceKind.COMMAND_RECEIPT
        ):
            raise ValueError("Physical outcome must reference a command receipt ID")


@dataclass(frozen=True)
class Fixture:
    now: datetime
    state_at: datetime | None = None
    states: tuple[State | DeviceWake, ...] = ()
    history_at: datetime | None = None
    history_coverage: Window | None = None
    events: tuple[HistoricalEvent, ...] = ()
    preferences_at: datetime | None = None
    preferences: tuple[Preference, ...] = ()


class Coverage(Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"


class Freshness(Enum):
    FRESH = "fresh snapshot"
    STALE = "stale snapshot"
    ARCHIVE = "historical capture"
    UNKNOWN = "unavailable"


@dataclass(frozen=True)
class ReadResult:
    plan: ReadPlan
    coverage: Coverage
    freshness: Freshness
    captured_at: datetime | None
    evidence: tuple[Evidence, ...] = ()
    covered_window: Window | None = None


class FixtureReader:
    """Project only the selected synthetic fixture into a request-specific result."""

    def __init__(self, fixture: Fixture) -> None:
        self.fixture = fixture
        self._trace: list[ReadPlan] = []

    @property
    def trace(self) -> tuple[ReadPlan, ...]:
        return tuple(self._trace)

    def _read(self, plan: ReadPlan) -> ReadResult:
        self._trace.append(plan)
        fixture = self.fixture
        now = _utc(fixture.now)
        if plan.tool is Tool.HISTORY:
            _validate_evidence(fixture.events, ActivityRecord, CommandReceipt, PhysicalOutcome)
            events = tuple(replace(row, at=_utc(row.at)) for row in fixture.events)
            scope = plan.window
            covered = fixture.history_coverage
            captured = fixture.history_at
            if covered is not None:
                covered = Window(_utc(covered.start), _utc(covered.end))
            if captured is not None:
                captured = _utc(captured)
            if scope is not None and covered is not None and captured is not None:
                start = max(scope.start, covered.start)
                end = min(scope.end, covered.end, captured, now)
                if start < end and captured <= now:
                    overlap = Window(start, end)
                    coverage = Coverage.COMPLETE if overlap == scope else Coverage.PARTIAL
                    evidence = tuple(event for event in sorted(events, key=lambda event: event.at)
                                     if overlap.contains(event.at)
                                     and (plan.room is None or event.room == plan.room))
                    return ReadResult(plan, coverage, Freshness.ARCHIVE, captured, evidence, overlap)
            return ReadResult(plan, Coverage.MISSING, Freshness.UNKNOWN, None)

        if plan.tool is Tool.CURRENT:
            captured = fixture.state_at
            evidence = fixture.states
            _validate_evidence(evidence, State, DeviceWake)
        else:
            captured = fixture.preferences_at
            _validate_evidence(fixture.preferences, Preference)
            evidence = tuple(row for row in fixture.preferences if row.room == plan.room)

        if captured is None:
            return ReadResult(plan, Coverage.MISSING, Freshness.UNKNOWN, None)
        captured = _utc(captured)
        if captured > now:
            return ReadResult(plan, Coverage.MISSING, Freshness.UNKNOWN, None)
        if now - captured > SNAPSHOT_MAX_AGE:
            return ReadResult(plan, Coverage.PARTIAL, Freshness.STALE, captured)
        return ReadResult(plan, Coverage.COMPLETE, Freshness.FRESH, captured, evidence)


def _local_time(day: date, clock: time) -> datetime:
    wall = datetime.combine(day, clock)
    candidates = set()
    for fold in (0, 1):
        utc = wall.replace(tzinfo=SITE, fold=fold).astimezone(UTC)
        if utc.astimezone(SITE).replace(tzinfo=None) == wall:
            candidates.add(utc)
    if len(candidates) != 1:
        raise ValueError("Local time must exist and be unambiguous")
    return candidates.pop()


def _clock(value: str | None) -> time:
    if type(value) is not str or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        raise ValueError("Use HH:MM for both window bounds")
    return time.fromisoformat(value)


def _plan(request: Request, previous: Request | None, now: datetime) -> tuple[ReadPlan, Request]:
    if type(request.tool) is not Tool:
        raise ValueError("Unknown read tool")
    day, start, end, room = request.day, request.start, request.end, request.room
    if request.followup is not None:
        if previous is None or previous.tool is not request.tool:
            raise ValueError("Follow-up needs a preceding read on the same topic")
        if request.followup is Followup.DATE and day is not None and room is None:
            room = previous.room
            if start is None and end is None:
                start, end = previous.start, previous.end
        elif (request.followup is Followup.ROOM and room is not None
              and day is None and start is None and end is None):
            day, start, end = previous.day, previous.start, previous.end
        else:
            raise ValueError("Follow-up must explicitly change its date or room")

    if room is not None and (type(room) is not str or room not in ROOMS):
        raise ValueError("Unknown room")
    window = None
    if request.tool is Tool.HISTORY:
        if type(day) is not str or len(day) > 10:
            raise ValueError("Supply one ISO date or yesterday")
        if day == "yesterday":
            selected = now.astimezone(SITE).date() - timedelta(days=1)
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            selected = date.fromisoformat(day)
        else:
            raise ValueError("Supply one ISO date or yesterday")
        day = selected.isoformat()
        if start is None and end is None:
            window = Window(_local_time(selected, time.min),
                            _local_time(selected + timedelta(days=1), time.min))
        else:
            window = Window(_local_time(selected, _clock(start)),
                            _local_time(selected, _clock(end)))
        if not window.start < window.end <= now:
            raise ValueError("History must be a past window within one local day")
    elif any(value is not None for value in (day, start, end)):
        raise ValueError("Dates and windows apply only to history")
    elif (request.tool is Tool.PREFERENCE) != (room is not None):
        raise ValueError("Preference reads require a room and current state is house-wide")
    return ReadPlan(request.tool, window, room), Request(Intent.READ, request.tool, day, start, end, room)


class ClaimKind(Enum):
    STATE = auto()
    STATE_CONFLICT = auto()
    DEVICE_WAKE = auto()
    RECORDED = auto()
    RECEIPT = auto()
    OUTCOME = auto()
    OUTCOME_UNKNOWN = auto()
    OUTCOME_CONFLICT = auto()
    CONFIRMED = auto()
    OBSERVED = auto()
    PREFERENCE_CONFLICT = auto()


@dataclass(frozen=True)
class Claim:
    kind: ClaimKind
    evidence: tuple[EvidenceId, ...]


@dataclass(frozen=True)
class Statement:
    claim: Claim
    text: str


def _statement(kind: ClaimKind, text: str, *rows: Evidence) -> Statement:
    return Statement(Claim(kind, tuple(row.id for row in rows)), text)


def _clock_label(at: datetime) -> str:
    local = at.astimezone(SITE)
    if local.microsecond:
        return local.isoformat(timespec="microseconds")
    return local.isoformat(timespec="seconds" if local.second else "minutes")


def _state_statements(result: ReadResult) -> list[Statement]:
    states = tuple(row for row in result.evidence if isinstance(row, State))
    statements = []
    if len({(row.house, row.activity) for row in states}) > 1:
        statements.append(_statement(ClaimKind.STATE_CONFLICT,
                                     "Current state is unknown because snapshots conflict.", *states))
    elif states:
        state = states[0]
        label = f"Effective house state is {state.house.value}."
        if state.house is HouseState.HOME:
            activity = state.activity.value if state.activity else "unknown"
            label += f" Effective activity is {activity}."
        statements.append(_statement(ClaimKind.STATE, label, *states))
    for row in result.evidence:
        if isinstance(row, DeviceWake):
            statements.append(_statement(ClaimKind.DEVICE_WAKE,
                                         "A PC wake alone cannot establish house wake.", row))
    return statements


def _history_statements(result: ReadResult) -> list[Statement]:
    statements = []
    for row in result.evidence:
        if isinstance(row, ActivityRecord):
            statements.append(_statement(ClaimKind.RECORDED,
                                         f"{_clock_label(row.at)} recorded activity {row.activity.value}.",
                                         row))
        if isinstance(row, CommandReceipt):
            statements.append(_statement(ClaimKind.RECEIPT,
                                         f"{_clock_label(row.at)} receipt requested brightness {row.brightness}.",
                                         row))
            outcomes = tuple(item for item in result.evidence if isinstance(item, PhysicalOutcome)
                             and item.receipt == row.id and item.room == row.room and item.at >= row.at)
            if not outcomes:
                statements.append(_statement(ClaimKind.OUTCOME_UNKNOWN, "Physical outcome is unknown.", row))
            elif len({item.brightness for item in outcomes}) > 1:
                statements.append(_statement(ClaimKind.OUTCOME_CONFLICT,
                                             "Physical outcome is unknown because observations conflict.",
                                             row, *outcomes))
            else:
                observations = ", ".join(_clock_label(item.at) for item in outcomes)
                statements.append(_statement(ClaimKind.OUTCOME,
                                             f"Physical brightness {outcomes[0].brightness} observed at {observations}.",
                                             row, *outcomes))
    return statements


def _preference_statements(result: ReadResult) -> list[Statement]:
    buckets: dict[tuple[int, PreferenceSource], list[Preference]] = {}
    for row in result.evidence:
        if isinstance(row, Preference):
            buckets.setdefault((row.light, row.source), []).append(row)
    statements = []
    for (light, source), rows in buckets.items():
        values = {row.brightness for row in rows}
        label = f"{source.value} for L{light}"
        if len(values) != 1:
            kind = ClaimKind.PREFERENCE_CONFLICT
            text = f"{label} conflicts. Value is unknown."
        else:
            kind = ClaimKind.CONFIRMED if source is PreferenceSource.CONFIRMED else ClaimKind.OBSERVED
            text = f"{label} is {values.pop()}."
        if source is PreferenceSource.OBSERVED and (light, PreferenceSource.CONFIRMED) not in buckets:
            text += f" Confirmed preference is unknown for L{light}."
        statements.append(_statement(kind, text, *rows))
    return statements


def _render(result: ReadResult, statements: list[Statement]) -> str:
    plan = result.plan
    lines = [f"Coverage {result.coverage.value}. Freshness {result.freshness.value}."]
    if result.captured_at is not None:
        lines.append(f"Captured at {_clock_label(result.captured_at)}.")
    if plan.room:
        lines.append(f"Room {plan.room.replace('_', ' ')}.")
    if plan.window:
        lines.append(f"Window {_clock_label(plan.window.start)} to {_clock_label(plan.window.end)} (end exclusive).")
        if result.covered_window is not None and result.coverage is Coverage.PARTIAL:
            lines.append(f"Covered {_clock_label(result.covered_window.start)} to "
                         f"{_clock_label(result.covered_window.end)}. Events outside coverage are unknown.")
        elif result.coverage is Coverage.MISSING:
            lines.append("Events are unknown for this window.")
        if result.covered_window is not None and not statements:
            lines.append("No matching activity records or command receipts in the covered window.")
        if plan.room:
            lines.append("Room filtering uses recorded room tags. Untagged activity remains unassigned.")
    elif plan.tool is Tool.PREFERENCE:
        lines.append("Synthetic Relax/evening/any-weather brightness bucket (Hue units).")
        if not statements:
            lines.append("Confirmed preference is unknown in this fixture.")
    elif not any(item.claim.kind in (ClaimKind.STATE, ClaimKind.STATE_CONFLICT) for item in statements):
        lines.append("Current state is unknown.")
    lines.extend(item.text for item in statements)
    return "\n".join(lines)


type Planner = Callable[[ReadPlan], ReadPlan]
type Provider = Callable[[ReadResult], tuple[Claim, ...]]


def _valid_claims(proposed: object, statements: list[Statement]) -> bool:
    if type(proposed) is not tuple or len(proposed) != len(statements):
        return False
    expected = Counter(item.claim for item in statements)
    max_refs = max((len(claim.evidence) for claim in expected), default=0)
    for claim in proposed:
        if (type(claim) is not Claim or type(claim.kind) is not ClaimKind
                or type(claim.evidence) is not tuple or not claim.evidence
                or len(claim.evidence) > max_refs
                or any(type(ref) is not EvidenceId for ref in claim.evidence)):
            return False
        if expected[claim] == 0:
            return False
        expected[claim] -= 1
    return True


class Status(Enum):
    ANSWER = "answer"
    ABSTAIN = "abstain"
    REJECT = "reject"
    FALLBACK = "fallback"


@dataclass(frozen=True)
class Answer:
    status: Status
    text: str
    claims: tuple[Claim, ...] = ()


class Session:
    """One previous successful read. The caller supplies a structured intent."""

    def __init__(self, reader: FixtureReader, *, planner: Planner | None = None,
                 provider: Provider | None = None) -> None:
        self.reader = reader
        self.planner = planner
        self.provider = provider
        self._previous: Request | None = None

    def ask(self, request: Request) -> Answer:
        previous, self._previous = self._previous, None
        if type(request) is not Request or request.intent is not Intent.READ:
            return Answer(Status.REJECT, "Only an explicit read request is supported. No tool was called.")
        try:
            plan, resolved = _plan(request, previous, _utc(self.reader.fixture.now))
        except (OverflowError, ValueError) as exc:
            return Answer(Status.REJECT, f"Invalid read scope. {exc}.")

        if self.planner is not None:
            try:
                proposed = self.planner(plan)
            except TimeoutError:
                return Answer(Status.ABSTAIN, "Planner timed out. No tool was called.")
            except Exception:
                return Answer(Status.ABSTAIN, "Planner failed. No tool was called.")
            if type(proposed) is not ReadPlan or proposed != plan:
                return Answer(Status.REJECT, "Planner proposed an unsupported read scope. No tool was called.")

        try:
            result = self.reader._read(plan)
        except (OverflowError, ValueError) as exc:
            return Answer(Status.REJECT, f"Invalid fixture data. {exc}.")
        build_statements = {
            Tool.CURRENT: _state_statements,
            Tool.HISTORY: _history_statements,
            Tool.PREFERENCE: _preference_statements,
        }[plan.tool]
        statements = build_statements(result)
        text = _render(result, statements)
        substantive = {item.claim.kind for item in statements} & {
            ClaimKind.STATE, ClaimKind.RECORDED, ClaimKind.RECEIPT,
            ClaimKind.CONFIRMED, ClaimKind.OBSERVED,
        }
        known_empty = plan.tool is Tool.HISTORY and result.coverage is Coverage.COMPLETE
        status = Status.ANSWER if substantive or known_empty else Status.ABSTAIN
        claims = tuple(item.claim for item in statements)
        if self.provider is not None:
            try:
                proposed_claims = self.provider(result)
            except TimeoutError:
                return Answer(Status.FALLBACK, f"Provider timed out. Showing the deterministic fixture result.\n{text}",
                              claims)
            except Exception:
                return Answer(Status.ABSTAIN, "Provider failed. Result withheld.")
            else:
                if not _valid_claims(proposed_claims, statements):
                    return Answer(Status.ABSTAIN, "Provider proposed unsupported claims or evidence. Result withheld.")

        self._previous = resolved
        return Answer(status, text, claims)
