"""Regenerate the resource figure from saved, one-start GPU records."""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    names = [f"synthetic-{n}" for n in (100, 250, 500, 600, 1000)] + ["epidermis-2d", "ra1076"]
    data = []
    for name in names:
        path = args.records / f"{name}.json"
        if path.is_file():
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["status"] == "executed":
                data.append(record)
    synthetic = [row for row in data if row["case"].startswith("synthetic-")]
    biological = [row for row in data if row not in synthetic]
    fig, axes = plt.subplots(1, 3, figsize=(11.2, 3.75), layout="constrained")
    for ax, key, label in zip(axes, ("max_wires", "total_seconds", "circuits"),
                             ("Maximum circuit wires", "Total elapsed time (s)", "Quantum circuits executed")):
        ax.plot([r["boolean_variables"] for r in synthetic], [r[key] for r in synthetic],
                "o-", color="#207285", label="Synthetic motifs")
        for row in biological:
            title = "Skin2D" if row["case"] == "epidermis-2d" else "RA multicellular"
            ax.scatter(row["boolean_variables"], row[key], marker="D", color="#b55c22", zorder=3)
            ax.annotate(title, (row["boolean_variables"], row[key]), xytext=(-5, 7),
                        textcoords="offset points", ha="right", fontsize=8)
        ax.set(xlabel="Network Boolean variables", ylabel=label)
        ax.grid(alpha=.22)
        ax.margins(y=.18)
    axes[0].yaxis.set_major_locator(MaxNLocator(integer=True))
    axes[0].legend(loc="upper left", frameon=False, fontsize=8)
    fig.suptitle("Direct GPU simulation of synchronous Boolean updates (one start per case)")
    with plt.rc_context({"svg.hashsalt": "atlantis-local-gpu"}):
        fig.savefig(args.output, metadata={"Date": None})
    if args.output.suffix.lower() == ".svg":
        lines = args.output.read_text(encoding="utf-8").splitlines()
        args.output.write_text("\n".join(line.rstrip() for line in lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
