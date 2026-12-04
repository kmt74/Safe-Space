"""Render report figures and table rows from the checked-in sanitized snapshot."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "data/evidence.json").read_text(encoding="utf-8"))
FIGURES = HERE / "figures"
GENERATED = HERE / "generated"
FIGURES.mkdir(exist_ok=True)
GENERATED.mkdir(exist_ok=True)
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titleweight": "normal",
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "savefig.bbox": "tight",
        "pdf.fonttype": 42,
    }
)
NAVY, TEAL = "#333333", "#526D82"


def number(value, decimals=2):
    return f"{value:,.{decimals}f}".translate(str.maketrans({",": ".", ".": ","}))


def save(fig, name):
    fig.savefig(FIGURES / f"{name}.pdf")
    fig.savefig(FIGURES / f"{name}.png", dpi=180)
    plt.close(fig)


def main():
    before, after = DATA["load"]["before"], DATA["load"]["after"]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.15), layout="constrained")
    routing = [x["routing"]["observed_p95_ms"] / 1000 for x in (before, after)]
    reads = [x["metrics"]["read"]["p95_ms"] for x in (before, after)]
    settings = [
        (routing, 3, 40, "(a) Routing client p95", "Thời gian (giây)", 0.6),
        (reads, 1500, 1700, "(b) Đọc HTTP p95", "Thời gian (ms)", 25),
    ]
    for ax, (values, budget, limit, title, xlabel, offset) in zip(axes, settings):
        for y, value, color in zip([1, 0], values, [NAVY, TEAL]):
            ax.hlines(y, 0, value, color=color, linewidth=1)
            ax.plot(value, y, "o", color=color, markersize=5)
            ax.text(value + offset, y, number(value), va="center", fontsize=9)
        ax.axvline(budget, color="0.45", linestyle=(0, (3, 3)), linewidth=0.7)
        ax.set(
            xlim=(0, limit),
            ylim=(-0.55, 1.55),
            yticks=[0, 1],
            yticklabels=["Sau", "Trước"],
            xlabel=xlabel,
        )
        ax.set_title(title, loc="left", fontsize=10, pad=8)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="x", alpha=0.13, linewidth=0.5)
        ax.set_axisbelow(True)
    save(fig, "load-before-after")

    metrics = DATA["models"]["minilm"]["validation"]["per_label"]
    names = list(metrics)
    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(9.3, 2.7), layout="constrained")
    ax.bar(
        x - 0.17,
        [metrics[n]["precision"] * 100 for n in names],
        width=0.34,
        label="Precision",
        color=NAVY,
    )
    ax.bar(
        x + 0.17,
        [metrics[n]["recall"] * 100 for n in names],
        width=0.34,
        label="Recall",
        color=TEAL,
    )
    ax.set(ylim=(0, 108), ylabel="%", xticks=x, xticklabels=[n.replace("_", "\n") for n in names])
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.15), ncol=2, frameon=False)
    ax.grid(axis="y", alpha=0.16)
    ax.set_axisbelow(True)
    save(fig, "minilm-validation")

    rows = []
    for name, values in metrics.items():
        label = name.replace("_", r"\_")
        rows.append(
            f"\\texttt{{{label}}} & {number(values['precision'] * 100)} & "
            f"{number(values['recall'] * 100)} & {number(values['f1'] * 100)} & "
            f"{number(values['false_negatives'], 0)} & {number(values['support'], 0)} \\\\"
        )
    (GENERATED / "minilm-rows.tex").write_text(
        "\\newcommand{\\MLRows}{%\n" + "\n".join(rows) + "\n}\n", encoding="utf-8"
    )
    rows = []
    for key, label in [
        ("read", "Đọc"),
        ("post", "Đăng bài"),
        ("reply", "Trả lời"),
        ("like", "Like"),
    ]:
        m = after["metrics"][key]
        ok = sum(v for k, v in m["statuses"].items() if k.startswith("2"))
        rows.append(
            f"{label} & {number(ok, 0)}/{number(m['requests'], 0)} & {number(m['p50_ms'])} & "
            f"{number(m['p95_ms'])} & {number(m['p99_ms'])} \\\\"
        )
    (GENERATED / "load-rows.tex").write_text(
        "\\newcommand{\\LoadRows}{%\n" + "\n".join(rows) + "\n}\n", encoding="utf-8"
    )
    print("Generated 2 figures (PDF/PNG) and 2 LaTeX table fragments.")


if __name__ == "__main__":
    main()
