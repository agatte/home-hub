from scripts.eval_vibe_intents import CASES, request_for, rule_intent, score


def test_synthetic_cases_and_request_boundary():
    assert len(set(phrase for phrase, _ in CASES)) == len(CASES) == 30
    for index, (phrase, _) in enumerate(CASES):
        packet = request_for(index)
        assert packet["input"] == phrase
        assert packet["store"] is False
        assert packet["text"]["format"]["strict"] is True
        assert "tools" not in packet
    assert rule_intent("  PARTY lighting ") == "house_party"


def test_missing_invalid_and_valid_replies_are_distinct():
    missing = [i for i, (text, _) in enumerate(CASES) if rule_intent(text) is None]
    baseline = score()
    assert baseline["unscored"] == len(missing) > 0
    for bad in ({"intent": "invented"}, {"intent": "hold", "apply": True}, {}):
        result = score({missing[0]: bad})
        assert result["invalid"] == 1
        assert result["unscored"] == len(missing) - 1
    simulated = score({i: {"intent": answer} for i, (_, answer) in enumerate(CASES)})
    assert simulated["candidate_correct"] == len(missing)
    assert simulated["rule_unwanted"] == baseline["rule_unwanted"]
    assert simulated["unscored"] == 0
