"""For development only; prefer instructor-provided splits for final evaluation."""

import argparse
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("csv")
    p.add_argument("output")
    a = p.parse_args()
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(a.csv).dropna(subset=["comment_text"])
    df = df.loc[~df.comment_text.str.strip().str.lower().duplicated()]
    train, rest = train_test_split(df, test_size=0.2, random_state=42)
    validation, test = train_test_split(rest, test_size=0.5, random_state=42)
    for name, frame in [("train", train), ("validation", validation), ("test", test)]:
        path = out / (name + ".csv")
        if path.exists():
            raise SystemExit("Refusing to overwrite existing split")
        frame.to_csv(path, index=False)
    print(
        "Development random split only: check rare-label support, and use the instructor protocol for reporting."
    )
