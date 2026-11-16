import pytest

from scripts.parity_check import route, score_diffs


def test_routing_uses_inclusive_model_thresholds():
    scores = {"toxic": 0.5, "insult": 0.1}
    thresholds = {"toxic": 0.5, "insult": 0.2}
    assert route(scores, thresholds) == "HELD"


def test_routing_publishes_only_when_no_label_reaches_threshold():
    scores = {"toxic": 0.49, "insult": 0.1}
    thresholds = {"toxic": 0.5, "insult": 0.2}
    assert route(scores, thresholds) == "PUBLISHED"


def test_score_diffs_are_per_label_absolute_differences():
    assert score_diffs(
        {"toxic": 0.4, "insult": 0.1}, {"toxic": 0.3, "insult": 0.15}
    ) == pytest.approx(
        {
            "toxic": 0.1,
            "insult": 0.05,
        }
    )
