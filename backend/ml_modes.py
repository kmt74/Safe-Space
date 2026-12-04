"""Public inference modes; keep old sealed bundles and deployments readable."""

from typing import Literal

MLMode = Literal["demo", "baseline", "transformer"]


def normalize_ml_mode(mode):
    return "transformer" if mode == "distilbert" else mode
