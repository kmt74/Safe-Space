import csv

import pytest

from scripts.benchmark import classify, load_rows, percentile


@pytest.mark.parametrize(
    ("status_code", "payload", "expected"),
    [
        (503, {"status": "PUBLISHED"}, "http_503"),
        (201, {"status": "PENDING_ANALYSIS"}, "pending_analysis"),
        (201, {"status": "UNANALYZED"}, "manual_review"),
        (
            201,
            {"status": "PUBLISHED", "prediction": {"fallback_used": False}},
            "primary_routed",
        ),
        (
            201,
            {"status": "HELD", "prediction": {"fallback_used": True}},
            "fallback_routed",
        ),
        (201, {"status": "HELD", "prediction": {"fallback_used": None}}, "routed_source_unknown"),
    ],
)
def test_classify_separates_routing_outcomes(status_code, payload, expected):
    assert classify(status_code, payload) == expected


def test_percentile_uses_nearest_rank_and_empty_is_none():
    assert percentile([4, 1, 3, 2]) == 4
    assert percentile([1, 2, 3, 4], 0.5) == 2
    assert percentile([]) is None


def test_load_rows_requires_comment_text_and_nonempty_rows(tmp_path):
    path = tmp_path / "comments.csv"
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=["comment_text"])
        writer.writeheader()
        writer.writerow({"comment_text": "A synthetic benchmark comment."})
    assert load_rows(path, 1) == [{"comment_text": "A synthetic benchmark comment."}]

    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=["other"])
        writer.writeheader()
        writer.writerow({"other": "not a comment"})
    with pytest.raises(ValueError, match="comment_text"):
        load_rows(path, 1)
