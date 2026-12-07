"""
04_make_plots.py
SAFE-ROS Guard - Step 1G: plot normal (E1-1) vs flood (E1-2) velocity-command traffic.
Reads data/processed/*.csv   Writes plots/*.png
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")   # draw straight to image files, no pop-up windows
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
PLOTS_DIR = PROJECT_ROOT / "plots"
PLOTS_DIR.mkdir(parents=True, exist_ok=True)

# Colours: blue = normal, orange = flood (checked for colour-blind readability)
COLORS = {"E1-1": "#2a78d6", "E1-2": "#eb6834"}
LABELS = {"E1-1": "E1-1 normal operation", "E1-2": "E1-2 zero-velocity flood"}
INK, MUTED, GRID, AXIS = "#0b0b0b", "#898781", "#e1e0d9", "#c3c2b7"

plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "figure.facecolor": "white", "axes.facecolor": "white",
})

# Load data
win100 = {b: pd.read_csv(PROCESSED_DIR / f"{b}_windows_100ms.csv") for b in COLORS}
cmds = {b: pd.read_csv(PROCESSED_DIR / f"{b}_cmd_vel.csv") for b in COLORS}

# 1-second counts, built by adding up ten 100 ms windows
win1s = {}
for b, w in win100.items():
    second = (w["window_start_s"] + 1e-9).astype(int)
    win1s[b] = w.groupby(second)["msg_count"].sum().rename_axis("second").reset_index()

normal_max_100 = win100["E1-1"]["msg_count"].max()
normal_max_1s = win1s["E1-1"]["msg_count"].max()

# Figure 1: messages per 100 ms, one panel per bag, same scales
fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True, sharey=True)
for ax, b in zip(axes, COLORS):
    w = win100[b]
    ax.plot(w["window_start_s"], w["msg_count"], color=COLORS[b], linewidth=1.2)
    ax.axhline(normal_max_100, color=MUTED, linestyle="--", linewidth=1)
    ax.text(0.5, normal_max_100, f" busiest normal 100 ms window = {normal_max_100}",
            color=MUTED, va="bottom", fontsize=9)
    ax.set_title(LABELS[b], loc="left", fontsize=11)
    ax.set_ylabel("messages per 100 ms")
axes[-1].set_xlabel("time since start of recording (s)")
fig.suptitle("/mobile_base_controller/cmd_vel: messages per 100 ms window", x=0.01, ha="left", fontsize=12)
fig.tight_layout()
fig.savefig(PLOTS_DIR / "fig1_rate_100ms.png", dpi=200)
plt.close(fig)

# Figure 2: messages per 1 s, both bags on one chart
fig, ax = plt.subplots(figsize=(10, 4))
for b in COLORS:
    w = win1s[b]
    ax.plot(w["second"], w["msg_count"], color=COLORS[b], linewidth=2, label=LABELS[b])
ax.axhline(normal_max_1s, color=MUTED, linestyle="--", linewidth=1)
ax.text(0.5, normal_max_1s, f" busiest normal 1 s window = {normal_max_1s}",
        color=MUTED, va="bottom", fontsize=9)
ax.set_title("/mobile_base_controller/cmd_vel: messages per 1 s window", loc="left", fontsize=12)
ax.set_xlabel("time since start of recording (s)")
ax.set_ylabel("messages per second")
ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.18), ncol=2)
fig.tight_layout()
fig.savefig(PLOTS_DIR / "fig2_rate_1s.png", dpi=200)
plt.close(fig)

# Figure 3: distribution of gaps between messages (log scale)
bins = np.logspace(-2, 4, 61)   # 0.01 ms to 10,000 ms
fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharex=True)
for ax, b in zip(axes, COLORS):
    gaps_ms = cmds[b]["t_ns"].diff().dropna() / 1e6
    gaps_ms = np.clip(gaps_ms, 0.01, None)   # a log axis cannot show 0
    ax.hist(gaps_ms, bins=bins, color=COLORS[b], edgecolor="white", linewidth=0.5)
    ax.set_xscale("log")
    ax.axvline(1, color=MUTED, linestyle="--", linewidth=1)
    ax.text(1.1, ax.get_ylim()[1] * 0.95, "1 ms", color=MUTED, va="top", fontsize=9)
    ax.set_title(LABELS[b], loc="left", fontsize=11)
    ax.set_xlabel("gap between consecutive messages (ms, log scale)")
axes[0].set_ylabel("number of gaps")
fig.tight_layout()
fig.savefig(PLOTS_DIR / "fig3_gap_histogram.png", dpi=200)
plt.close(fig)

for name in ["fig1_rate_100ms.png", "fig2_rate_1s.png", "fig3_gap_histogram.png"]:
    print(f"Saved: {PLOTS_DIR / name}")