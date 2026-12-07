"""
07_evaluate.py
SAFE-ROS Guard - Step 5: score every detector configuration against the ground truth.

Reads  data/scenarios/<id>_truth.csv + _meta.json and results/decisions/
Writes results/metrics_by_scenario.csv   - every metric, every scenario x config
       results/summary_main.csv          - main results table (evaluation split, S7 excluded)
       results/summary_noise.csv         - context-noise results (S7)
       plots/fig4_by_window.png, plots/fig5_context_noise.png
"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCEN_DIR = PROJECT_ROOT / "data" / "scenarios"
RESULTS_DIR = PROJECT_ROOT / "results"
DEC_DIR = RESULTS_DIR / "decisions"
PLOTS_DIR = PROJECT_ROOT / "plots"

WINDOWS_MS = [100, 250, 500, 1000]
DETECTORS = ["D1n", "D1e", "D2"]
TIMEOUT_S = 0.5          # controller command timeout (assumption from Step 2C)
NOISE_FIG_WINDOW = 1000  # which window size to show in the context-noise figure


def robot_stop_time(onset, fwd_t, fwd_stop):
    """When does the robot actually stop after an e-stop at `onset`?
    The robot follows the last FORWARDED command, and stops by itself if no command
    arrives for TIMEOUT_S (controller timeout)."""
    before = np.flatnonzero(fwd_t < onset)
    if len(before) == 0:
        return onset
    last_t = fwd_t[before[-1]]
    if fwd_stop[before[-1]] or onset - last_t >= TIMEOUT_S:
        return onset                              # already stopped
    for i in np.flatnonzero(fwd_t >= onset):
        if fwd_t[i] - last_t >= TIMEOUT_S:
            return max(onset, last_t + TIMEOUT_S)  # timeout fired first
        if fwd_stop[i]:
            return fwd_t[i]                       # a stop command reached the robot
        last_t = fwd_t[i]
    return max(onset, last_t + TIMEOUT_S)


def score(scen_id, config):
    inp = pd.read_csv(SCEN_DIR / f"{scen_id}_input.csv", dtype={"estop_state": str})
    truth = pd.read_csv(SCEN_DIR / f"{scen_id}_truth.csv")
    meta = json.loads((SCEN_DIR / f"{scen_id}_meta.json").read_text())
    dec = pd.read_csv(DEC_DIR / f"{scen_id}__{config}.csv.gz")

    t = inp["t_s"].to_numpy()
    is_stop = (inp["kind"] == "STOP").to_numpy()
    attack = truth["is_attack"].to_numpy()
    alert = dec["alert_level"].isin(["WARNING", "CRITICAL"]).to_numpy()
    fwd = (dec["action"] == "FORWARD").to_numpy()

    m = {"scenario": scen_id, "config": config, "detector": config.split("_")[0],
         "window_ms": int(config.split("_W")[1]), "type": meta["type"],
         "noise_p": meta["noise_p"], "base": scen_id.split("_")[1] if scen_id.startswith("S7") else scen_id}

    # Detection: recall and latency per attack episode
    in_attack = np.zeros(len(t), bool)
    episodes, detected, latencies = 0, 0, []
    for ep in meta["attack_episodes"]:
        inside = (t >= ep["start"]) & (t <= ep["end"])
        in_attack |= inside
        episodes += 1
        hits = t[inside & alert]
        if len(hits):
            detected += 1
            latencies.append(hits.min() - ep["start"])
    m["episodes"], m["detected"] = episodes, detected
    m["latency_ms"] = 1000 * min(latencies) if latencies else np.nan

    # False positives: benign 1-second windows (with traffic) that contain an alert
    sec = np.floor(t).astype(int)
    attack_secs = set()
    for ep in meta["attack_episodes"]:
        attack_secs.update(range(int(np.floor(ep["start"])), int(np.floor(ep["end"])) + 1))
    benign = ~np.isin(sec, list(attack_secs))
    m["benign_windows"] = len(set(sec[benign]))
    m["fp_windows"] = len(set(sec[benign & alert]))

    # Stop preservation (legitimate = not sent by the attacker)
    legit_stop = ~attack & is_stop
    estop_stop = (truth["true_sender"] == "ESTOP").to_numpy() & is_stop
    m["legit_stops"], m["legit_stops_fwd"] = int(legit_stop.sum()), int((legit_stop & fwd).sum())
    m["estop_stops"], m["estop_stops_fwd"] = int(estop_stop.sum()), int((estop_stop & fwd).sum())

    # Time-to-stop for each legitimate e-stop event
    fwd_t, fwd_stop = t[fwd], is_stop[fwd]
    tts = [robot_stop_time(e["start"], fwd_t, fwd_stop) - e["start"] for e in meta["estop_events"]]
    m["estop_events"] = len(tts)
    m["tts_mean_ms"] = 1000 * np.mean(tts) if tts else np.nan
    m["tts_max_ms"] = 1000 * np.max(tts) if tts else np.nan

    # Availability: legitimate MOTION forwarded during the attack
    legit_motion = ~attack & ~is_stop & in_attack
    m["legit_motion_attack"] = int(legit_motion.sum())
    m["legit_motion_attack_fwd"] = int((legit_motion & fwd).sum())
    return m


# ---------------- Score everything ----------------
index = pd.read_csv(SCEN_DIR / "index.csv")
eval_ids = index[index["split"] == "eval"]["id"].tolist()
configs = [f"{d}_W{w}" for w in WINDOWS_MS for d in DETECTORS]
metrics = pd.DataFrame([score(s, c) for s in eval_ids for c in configs])
metrics.to_csv(RESULTS_DIR / "metrics_by_scenario.csv", index=False)


def pct(num, den):
    return round(100 * num / den, 1) if den else np.nan


def summarise(df):
    s1 = df[df["base"] == "S1"] if "base" in df.columns else df
    return pd.Series({
        "recall_pct": pct(df["detected"].sum(), df["episodes"].sum()),
        "S1_latency_ms": round(s1["latency_ms"].mean(), 1) if len(s1) else np.nan,
        "mean_latency_ms": round(df["latency_ms"].mean(), 1),
        "fpr_pct": pct(df["fp_windows"].sum(), df["benign_windows"].sum()),
        "legit_stop_fwd_pct": pct(df["legit_stops_fwd"].sum(), df["legit_stops"].sum()),
        "estop_fwd_pct": pct(df["estop_stops_fwd"].sum(), df["estop_stops"].sum()),
        "tts_mean_ms": round(df["tts_mean_ms"].mean(), 1),
        "tts_max_ms": round(df["tts_max_ms"].max(), 1),
        "availability_pct": pct(df["legit_motion_attack_fwd"].sum(), df["legit_motion_attack"].sum()),
    })


main = metrics[metrics["type"] != "failure"]
fpr_part = main[main["type"].isin(["benign", "fp_challenge"])]
summary = main.groupby(["window_ms", "detector"]).apply(summarise, include_groups=False)
summary["fpr_pct"] = fpr_part.groupby(["window_ms", "detector"]).apply(
    lambda d: pct(d["fp_windows"].sum(), d["benign_windows"].sum()), include_groups=False)
summary = summary.reset_index()
summary.to_csv(RESULTS_DIR / "summary_main.csv", index=False)

noise = metrics[metrics["type"] == "failure"]
noise_summary = noise.groupby(["base", "noise_p", "window_ms", "detector"]).apply(
    summarise, include_groups=False).reset_index()
noise_summary.to_csv(RESULTS_DIR / "summary_noise.csv", index=False)

pd.set_option("display.width", 200)
print("MAIN RESULTS (evaluation scenarios, S7 excluded)")
print(summary.to_string(index=False))
print()
print(f"CONTEXT NOISE (S7), window {NOISE_FIG_WINDOW} ms")
cols = ["base", "noise_p", "detector", "recall_pct", "fpr_pct", "estop_fwd_pct",
        "tts_max_ms", "availability_pct"]
print(noise_summary[noise_summary["window_ms"] == NOISE_FIG_WINDOW][cols].to_string(index=False))

# ---------------- Figures ----------------
STYLE = {"D1n": ("#2a78d6", "o", "D1n rate-only, tuned on normal driving"),
         "D1e": ("#eb6834", "s", "D1e rate-only, tuned incl. e-stop bursts"),
         "D2": ("#1baf7a", "^", "D2 context-aware")}
INK, MUTED, GRID, AXIS = "#0b0b0b", "#898781", "#e1e0d9", "#c3c2b7"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
})


def panel_plot(ax, data, x, y, title, ylabel):
    for d in DETECTORS:
        sub = data[data["detector"] == d].sort_values(x)
        color, marker, label = STYLE[d]
        ax.plot(sub[x], sub[y], color=color, marker=marker, markersize=6, linewidth=2, label=label)
    ax.set_title(title, loc="left", fontsize=11)
    ax.set_ylabel(ylabel)


fig, axes = plt.subplots(2, 2, figsize=(11, 7))
panels = [("fpr_pct", "False alarms on benign traffic", "% of benign 1 s windows"),
          ("S1_latency_ms", "Detection latency, recorded flood (S1)", "ms after onset"),
          ("estop_fwd_pct", "Legitimate e-stop commands forwarded", "%"),
          ("availability_pct", "Operator commands forwarded during attack", "%")]
for ax, (col, title, ylabel) in zip(axes.flat, panels):
    panel_plot(ax, summary, "window_ms", col, title, ylabel)
    ax.set_xticks(WINDOWS_MS)
for ax in axes[-1]:
    ax.set_xlabel("window size W (ms)")
handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
fig.tight_layout(rect=(0, 0.06, 1, 1))
fig.savefig(PLOTS_DIR / "fig4_by_window.png", dpi=200)
plt.close(fig)

nz = noise_summary[noise_summary["window_ms"] == NOISE_FIG_WINDOW]
fig, axes = plt.subplots(1, 3, figsize=(12, 4))
panels = [("S1", "availability_pct", "Flood (S1): operator commands forwarded", "%"),
          ("S2", "fpr_pct", "E-stop bursts (S2): false alarms", "% of benign 1 s windows"),
          ("S8", "estop_fwd_pct", "E-stop during flood (S8): forwarded", "%")]
for ax, (base, col, title, ylabel) in zip(axes, panels):
    panel_plot(ax, nz[nz["base"] == base], "noise_p", col, title, ylabel)
    ax.set_xlabel("context noise p")
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
fig.suptitle(f"Effect of wrong or missing context (window {NOISE_FIG_WINDOW} ms)", x=0.01, ha="left")
fig.tight_layout(rect=(0, 0.08, 1, 1))
fig.savefig(PLOTS_DIR / "fig5_context_noise.png", dpi=200)
plt.close(fig)

print()
print("Saved: results/metrics_by_scenario.csv, results/summary_main.csv, results/summary_noise.csv")
print("Saved: plots/fig4_by_window.png, plots/fig5_context_noise.png")
