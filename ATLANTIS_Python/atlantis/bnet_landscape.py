"""An interactive basin landscape with one peak per observed attractor."""
import numpy as np
from matplotlib import colormaps
from matplotlib.figure import Figure
from .basin_trajectories import attractor_id


def basin_figure(result, *, limit=None):
    rows = result["attractors"]
    count = len(rows)
    if limit is not None and count>limit:
        rows = sorted(rows,key=lambda row:-row["sampled_starts"])[:limit]
    total = result.get("settings", {}).get("starts", result.get("starts"))
    figure = Figure(figsize=(8.5, 5.8), layout="constrained")
    axes = figure.add_subplot(projection="3d")
    # Use representative Boolean states and a deterministic projection.
    # Coordinates are only a layout of attractor states, never basin distances.
    states = np.asarray([row["states"][0] for row in rows], dtype=float)
    centered = states - states.mean(axis=0)
    u, s, _ = np.linalg.svd(centered, full_matrices=False)
    scores = u[:, :2]*s[:2]
    if scores.shape[1] == 1:
        scores = np.column_stack((scores, np.zeros(len(rows))))
    spans = np.ptp(scores, axis=0)
    scores /= np.where(spans > 0, spans, 1)
    x, y = scores.T
    fractions = np.asarray([row["sampled_starts"] for row in rows])/total
    axes.bar3d(x-.035, y-.035, np.zeros(len(rows)), .07, .07, fractions,
               color=colormaps["viridis"](.25+.65*fractions), shade=True)
    for row, a, b, fraction in zip(rows, x, y, fractions, strict=True):
        axes.text(a, b, fraction+.025, row.get("attractor_id") or attractor_id(row["states"]),
                  ha="center", fontsize=7)
    axes.set(xlabel="Attractor-state projection 1", ylabel="Projection 2",
             zlabel="Fraction of all supplied starts", xlim=(-.9,.9), ylim=(-.9,.9), zlim=(0,1.12))
    axes.view_init(elev=28, azim=-58)
    unresolved = result.get("unresolved_trajectories")
    title = result.get("condition", "BNET GPU Discovery")
    qualifier = f" · {unresolved:,} unresolved" if unresolved is not None else ""
    if len(rows)<count:
        qualifier += f" · {len(rows)} largest basins shown of {count:,}"
    axes.set_title(f"{title}\n{total:,} starts{qualifier}")
    return figure
