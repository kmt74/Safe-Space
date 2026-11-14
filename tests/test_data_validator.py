"""Unit tests for scripts/validate_data.py

Covers:
  - Valid dataset passes all checks
  - Missing required column triggers FAIL
  - Blank / null comment_text triggers FAIL
  - Non-binary label (-1 / NaN) triggers FAIL
  - Overlength comment triggers FAIL
  - Internal duplicates trigger FAIL
  - Cross-split leakage triggers FAIL
  - SHA-256 mismatch against protocol triggers FAIL
  - Row-count mismatch against protocol triggers FAIL
"""
import json
from pathlib import Path

import pandas as pd
import pytest

from scripts.validate_data import validate_dataset, validate_split, LABELS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_row(idx: int, split: str, text: str | None = None) -> dict:
    """Return one valid row; every 7th row is clean (all-zero labels)."""
    t = text if text is not None else f"{split}-comment-{idx}-respectful discussion"
    row = {"comment_text": t}
    for j, label in enumerate(LABELS):
        row[label] = 1 if (idx % 7 != 6 and j == idx % 6) else 0
    return row


def _write_split(directory: Path, split: str, rows: list[dict]) -> None:
    pd.DataFrame(rows).to_csv(directory / f"{split}.csv", index=False)


@pytest.fixture()
def valid_dataset(tmp_path: Path) -> Path:
    """A perfectly clean dataset with 20 rows per split."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for split in ["train", "validation", "test"]:
        rows = [_make_row(i, split) for i in range(20)]
        _write_split(data_dir, split, rows)
    return data_dir


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestValidDataset:
    def test_passes_all_checks(self, valid_dataset: Path) -> None:
        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is True
        assert report["status"] == "PASS"
        assert report["errors"] == []

    def test_reports_correct_row_counts(self, valid_dataset: Path) -> None:
        _, report = validate_dataset(valid_dataset, verify_hashes=False)
        for split in ["train", "validation", "test"]:
            assert report["splits"][split]["rows"] == 20

    def test_reports_label_support(self, valid_dataset: Path) -> None:
        _, report = validate_dataset(valid_dataset, verify_hashes=False)
        # Every split has 20 rows; rows where idx%7!=6 carry exactly one label
        for split in ["train", "validation", "test"]:
            support = report["splits"][split]["label_support"]
            assert all(isinstance(v, int) and v >= 0 for v in support.values())


class TestSchemaErrors:
    def test_missing_label_column_fails(self, valid_dataset: Path) -> None:
        test_csv = valid_dataset / "test.csv"
        df = pd.read_csv(test_csv).drop(columns=["threat"])
        df.to_csv(test_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("threat" in err for err in report["errors"])

    def test_missing_text_column_fails(self, valid_dataset: Path) -> None:
        train_csv = valid_dataset / "train.csv"
        df = pd.read_csv(train_csv).drop(columns=["comment_text"])
        df.to_csv(train_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("comment_text" in err for err in report["errors"])


class TestTextQuality:
    def test_blank_comment_fails(self, valid_dataset: Path) -> None:
        val_csv = valid_dataset / "validation.csv"
        df = pd.read_csv(val_csv)
        df.loc[0, "comment_text"] = "   "
        df.to_csv(val_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("blank" in err for err in report["errors"])

    def test_null_comment_fails(self, valid_dataset: Path) -> None:
        val_csv = valid_dataset / "validation.csv"
        df = pd.read_csv(val_csv)
        df.loc[0, "comment_text"] = None
        df.to_csv(val_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("blank" in err for err in report["errors"])

    def test_overlength_fails(self, valid_dataset: Path) -> None:
        test_csv = valid_dataset / "test.csv"
        df = pd.read_csv(test_csv)
        df.loc[0, "comment_text"] = "x" * 1001
        df.to_csv(test_csv, index=False)

        ok, report = validate_dataset(
            valid_dataset, max_chars=1000, verify_hashes=False
        )
        assert ok is False
        assert any("1001" in err or "max_chars=1000" in err for err in report["errors"])

    def test_exactly_1000_chars_passes(self, valid_dataset: Path) -> None:
        train_csv = valid_dataset / "train.csv"
        df = pd.read_csv(train_csv)
        df.loc[0, "comment_text"] = "a" * 1000
        df.to_csv(train_csv, index=False)

        ok, report = validate_dataset(
            valid_dataset, max_chars=1000, verify_hashes=False
        )
        assert ok is True, report["errors"]


class TestLabelQuality:
    def test_negative_one_label_fails(self, valid_dataset: Path) -> None:
        """Jigsaw unannotated rows use -1; must be caught."""
        train_csv = valid_dataset / "train.csv"
        df = pd.read_csv(train_csv)
        df.loc[0, "toxic"] = -1
        df.to_csv(train_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("non-binary" in err for err in report["errors"])

    def test_nan_label_fails(self, valid_dataset: Path) -> None:
        train_csv = valid_dataset / "train.csv"
        df = pd.read_csv(train_csv)
        df.loc[1, "insult"] = float("nan")
        df.to_csv(train_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("non-binary" in err for err in report["errors"])

    def test_float_label_outside_01_fails(self, valid_dataset: Path) -> None:
        train_csv = valid_dataset / "train.csv"
        df = pd.read_csv(train_csv)
        df.loc[0, "obscene"] = 2
        df.to_csv(train_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False


class TestDuplicates:
    def test_internal_duplicates_fail(self, valid_dataset: Path) -> None:
        train_csv = valid_dataset / "train.csv"
        df = pd.read_csv(train_csv)
        df.loc[1, "comment_text"] = df.loc[0, "comment_text"].upper()  # same after lower()
        df.to_csv(train_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("duplicate" in err.lower() for err in report["errors"])

    def test_cross_split_train_test_leakage_fails(self, valid_dataset: Path) -> None:
        train_csv = valid_dataset / "train.csv"
        test_csv = valid_dataset / "test.csv"
        df_train = pd.read_csv(train_csv)
        df_test = pd.read_csv(test_csv)
        df_test.loc[0, "comment_text"] = df_train.loc[0, "comment_text"]
        df_test.to_csv(test_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any("leakage" in err.lower() and "train" in err and "test" in err
                   for err in report["errors"])

    def test_cross_split_val_test_leakage_fails(self, valid_dataset: Path) -> None:
        val_csv = valid_dataset / "validation.csv"
        test_csv = valid_dataset / "test.csv"
        df_val = pd.read_csv(val_csv)
        df_test = pd.read_csv(test_csv)
        df_test.loc[0, "comment_text"] = df_val.loc[0, "comment_text"]
        df_test.to_csv(test_csv, index=False)

        ok, report = validate_dataset(valid_dataset, verify_hashes=False)
        assert ok is False
        assert any(
            "leakage" in err.lower() and "validation" in err and "test" in err
            for err in report["errors"]
        )


class TestProtocolVerification:
    def test_hash_mismatch_fails(self, valid_dataset: Path, tmp_path: Path) -> None:
        protocol_path = tmp_path / "protocol.json"
        protocol_data = {
            "schema": {"text_constraints": {"max_chars": 1000}},
            "splits": {
                "clean": {
                    "train": {
                        "sha256": "0" * 64,
                        "rows": 20,
                    }
                }
            },
        }
        protocol_path.write_text(json.dumps(protocol_data), encoding="utf-8")

        ok, report = validate_dataset(
            valid_dataset,
            protocol_path=protocol_path,
            verify_hashes=True,
        )
        assert ok is False
        assert any("SHA256 mismatch" in err for err in report["errors"])

    def test_row_count_mismatch_fails(self, valid_dataset: Path, tmp_path: Path) -> None:
        protocol_path = tmp_path / "protocol.json"
        # Compute real hash for train
        import hashlib
        h = hashlib.sha256()
        with (valid_dataset / "train.csv").open("rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        real_hash = h.hexdigest()

        protocol_data = {
            "schema": {"text_constraints": {"max_chars": 1000}},
            "splits": {
                "clean": {
                    "train": {
                        "sha256": real_hash,
                        "rows": 999,  # wrong count
                    }
                }
            },
        }
        protocol_path.write_text(json.dumps(protocol_data), encoding="utf-8")

        ok, report = validate_dataset(
            valid_dataset,
            protocol_path=protocol_path,
            verify_hashes=True,
        )
        assert ok is False
        assert any("Row count mismatch" in err for err in report["errors"])

    def test_correct_hash_and_rows_passes(
        self, valid_dataset: Path, tmp_path: Path
    ) -> None:
        import hashlib

        hashes = {}
        for split in ["train", "validation", "test"]:
            h = hashlib.sha256()
            with (valid_dataset / f"{split}.csv").open("rb") as f:
                while chunk := f.read(65536):
                    h.update(chunk)
            hashes[split] = h.hexdigest()

        protocol_data = {
            "schema": {"text_constraints": {"max_chars": 1000}},
            "splits": {
                "clean": {
                    name: {"sha256": hashes[name], "rows": 20}
                    for name in ["train", "validation", "test"]
                }
            },
        }
        protocol_path = tmp_path / "protocol.json"
        protocol_path.write_text(json.dumps(protocol_data), encoding="utf-8")

        ok, report = validate_dataset(
            valid_dataset,
            protocol_path=protocol_path,
            verify_hashes=True,
        )
        assert ok is True, report["errors"]

