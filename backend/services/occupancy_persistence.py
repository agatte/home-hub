"""Strict persistence for ordinary Away/Home occupancy transitions."""

from collections.abc import Awaitable, Callable
from logging import Logger
from typing import Any

AWAY_STATE_KEY = "away_state"


class OccupancyTransitionError(RuntimeError):
    """A durable Away/Home transition could not be committed safely."""


async def persist_occupancy_strict(
    payload: dict[str, Any],
    *,
    transition: str,
    save_setting: Callable[[str, dict[str, Any]], Awaitable[Any]],
    load_setting: Callable[[str], Awaitable[Any]],
    logger: Logger,
) -> None:
    """Persist one occupancy transition or prove that it committed.

    Runtime suppression must never be released/armed from a transition
    whose durable state is unknown. If the write raises after committing,
    a matching read-back is accepted; otherwise the transition fails
    before runtime occupancy flags are changed.
    """
    save_error: Exception | None = None
    try:
        await save_setting(AWAY_STATE_KEY, payload)
        return
    except Exception as exc:
        save_error = exc
        logger.error(
            "%s persistence raised: %s", transition, exc, exc_info=True,
        )

    try:
        saved = await load_setting(AWAY_STATE_KEY)
    except Exception as load_exc:
        raise OccupancyTransitionError(
            f"{transition} persistence failed and read-back was unavailable"
        ) from load_exc

    if isinstance(saved, dict) and all(
        saved.get(key) == value for key, value in payload.items()
    ):
        logger.warning(
            "%s committed despite a write-path exception", transition,
        )
        return

    raise OccupancyTransitionError(
        f"{transition} did not commit durably"
    ) from save_error
