"""Synthetic lighting-intent trial. No network, device, credential or database operations."""
from __future__ import annotations

from collections import Counter

from backend.services.personality.vibe_intents import OPTIONS, local_intent, request_body

# The expected response never goes into the request. Hold means no proposed action.
CASES = (
    ("Set party lighting", "house_party"),
    ("Turn on the neon scene", "neon_tokyo"),
    ("Miami lights please", "miami_vice"),
    ("Give me arcade lighting", "arcade"),
    ("Show the northern lights", "northern_lights"),
    ("Set sunset lighting", "sunset_strip"),
    ("Make the room cozy", "relax"),
    ("Set dinner lighting", "cooking"),
    ("Use golden hour lighting", "sunset_strip"),
    ("Make the lights calm", "relax"),
    ("Set lighting for meal preparation", "cooking"),
    ("Help me unwind with soft lights", "relax"),
    ("Set my lights for work", "working"),
    ("Set the lights for a movie", "watching"),
    ("Set the lights for gaming", "gaming"),
    ("Set the lights for sleep", "sleeping"),
    ("I want the lights in working mode", "working"),
    ("Use watching mode for lighting", "watching"),
    ("Switch the lights to cooking mode", "cooking"),
    ("Put the lights into relax mode", "relax"),
    ("Do not start a party", "hold"),
    ("Don't use neon lighting", "hold"),
    ("Cancel the sunset scene", "hold"),
    ("What does arcade lighting do?", "hold"),
    ("Is it cozy in here?", "hold"),
    ("Play dinner music only", "hold"),
    ("Leave the kitchen lights unchanged", "hold"),
    ("Order a cookbook", "hold"),
    ("Use my imaginary lunar waterfall scene", "hold"),
    ("Change nothing", "hold"),
)


def request_for(index: int) -> dict:
    return request_body(CASES[index][0])


def rule_intent(phrase: str) -> str | None:
    return local_intent(phrase)


def score(replies: dict[int, dict] | None = None) -> Counter:
    """Accept only offline, parsed candidate outputs. Missing responses stay unscored."""
    totals = Counter()
    for index, (phrase, expected) in enumerate(CASES):
        intent = rule_intent(phrase)
        source = "rule"
        if intent is None:
            totals["fallback_needed"] += 1
            if replies is None or index not in replies:
                totals["unscored"] += 1
                continue
            source = "candidate"
            reply = replies[index]
            if not isinstance(reply, dict) or set(reply) != {"intent"} or reply["intent"] not in OPTIONS:
                totals["invalid"] += 1
                continue
            intent = reply["intent"]
        if intent == expected:
            totals[source + "_correct"] += 1
        elif expected == "sleeping" and intent == "hold":
            totals["safety_hold"] += 1
        elif expected == "hold":
            totals[source + "_unwanted"] += 1
        else:
            totals[source + "_wrong"] += 1
    return totals


if __name__ == "__main__":
    print("Synthetic rules only. No provider or device calls.")
    print(dict(score()))
