import numpy as np
import pytest

from scripts.evaluate_fallback import evaluate_split, propose_thresholds


def test_threshold_proposal_reduces_false_positives_without_losing_toxic_examples():
    truth = np.zeros((10, 6), dtype=int)
    truth[0, 0] = 1
    truth[1, 3] = 1
    scores = np.full((10, 6), 0.01)
    scores[0, 0] = 0.9
    scores[1, 3] = 0.9
    scores[2, 4] = 0.51
    original = np.full(6, 0.5)
    candidate = propose_thresholds(truth, scores, original)
    original_flags = (scores >= original).any(axis=1)
    flags = (scores >= candidate).any(axis=1)
    assert original_flags.sum() == 3 and flags.sum() == 2
    assert flags[truth.any(axis=1)].all()
    assert original.tolist() == [0.5] * 6


def test_evaluation_rejects_a_dataset_outside_the_frozen_protocol(tmp_path):
    data = tmp_path / "untrusted.csv"
    data.write_text("unverified data")
    with pytest.raises(ValueError, match="frozen protocol"):
        evaluate_split(
            data,
            "validation",
            {"splits": {"clean": {"validation": {"sha256": "wrong"}}}},
            None,
            None,
            None,
        )
