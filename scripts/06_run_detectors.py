"""
06_run_detectors.py
SAFE-ROS Guard - Step 4: tune thresholds and run Detector 1 and Detector 2 on every scenario.

Detectors see ONLY <id>_input.csv (never the truth files).
Writes:
  results/thresholds.csv                       - every threshold and where it came from
  results/decisions/<scenario>__<config>.csv.gz - one decision per message (for evaluation)
  results/event_logs/<scenario>__<config>.jsonl - full evidence log for the demo scenarios
"""

import json
import math
from collections import deque
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCEN_DIR = PROJECT_ROOT / "data" / "scenarios"
RESULTS_DIR = PROJECT_ROOT / "results"
DEC_DIR = RESULTS_DIR / "decisions"
LOG_DIR = RESULTS_DIR / "event_logs"
DEC_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ---------------- Parameters (Step 2C / 2D) ----------------
WINDOWS_MS = [100, 250, 500, 1000]
MARGIN = 1.2          # threshold = ceil(MARGIN x highest benign count)
HOLD_S = 1.0          # Detector 1 hysteresis
PERSIST_S = 2.0       # Detector 2 persistence limit P for unknown senders
TRUSTED = ["TELEOP", "NAV", "ESTOP"]
DEMO_SCENARIOS = ["S0_eval", "S1", "S2_eval_s100", "S8"]   # full JSON logs for these


class TrailingWindow:
    """Counts how many messages arrived in the last `window_s` seconds."""

    def __init__(self, window_s):
        self.window_s = window_s
        self.times = deque()

    def add(self, t):
        self.times.append(t)
        while self.times[0] <= t - self.window_s:
            self.times.popleft()
        return len(self.times)


def load_input(scen_id):
    return pd.read_csv(SCEN_DIR / f"{scen_id}_input.csv", dtype={"estop_state": str})


def max_count(times, window_s):
    """Highest trailing-window count over a sequence of arrival times."""
    w = TrailingWindow(window_s)
    return max((w.add(t) for t in times), default=0)


def threshold(benign_max):
    return math.ceil(MARGIN * benign_max)


# ---------------- Tuning (benign tune scenarios only) ----------------
index = pd.read_csv(SCEN_DIR / "index.csv")
tune_ids = index[index["split"] == "tune"]["id"].tolist()
tune = {sid: load_input(sid) for sid in tune_ids}

rows = []
thr = {}
for w_ms in WINDOWS_MS:
    w_s = w_ms / 1000
    normal_max = max_count(tune["S0_tune"]["t_s"], w_s)
    all_benign_max = max(max_count(df["t_s"], w_s) for df in tune.values())
    thr[("D1n", w_ms)] = threshold(normal_max)
    thr[("D1e", w_ms)] = threshold(all_benign_max)
    rows.append({"config": f"D1n_W{w_ms}", "window_ms": w_ms, "sender": "ALL",
                 "benign_max": normal_max, "threshold": thr[("D1n", w_ms)],
                 "tuned_on": "S0_tune (normal driving only)"})
    rows.append({"config": f"D1e_W{w_ms}", "window_ms": w_ms, "sender": "ALL",
                 "benign_max": all_benign_max, "threshold": thr[("D1e", w_ms)],
                 "tuned_on": "S0_tune + S2_tune + S3_tune (includes e-stop and NAV bursts)"})
    for role in TRUSTED:
        role_max = max(max_count(df.loc[df["sender"] == role, "t_s"], w_s) for df in tune.values())
        thr[("D2", w_ms, role)] = threshold(role_max) if role_max > 0 else 1
        rows.append({"config": f"D2_W{w_ms}", "window_ms": w_ms, "sender": role,
                     "benign_max": role_max, "threshold": thr[("D2", w_ms, role)],
                     "tuned_on": "tune scenarios, this sender only"})
    thr[("D2", w_ms, "UNKNOWN")] = thr[("D1n", w_ms)]
    rows.append({"config": f"D2_W{w_ms}", "window_ms": w_ms, "sender": "UNKNOWN",
                 "benign_max": normal_max, "threshold": thr[("D2", w_ms, "UNKNOWN")],
                 "tuned_on": "same as D1n (unknown senders are not expected at all)"})

thr_df = pd.DataFrame(rows)
thr_df.to_csv(RESULTS_DIR / "thresholds.csv", index=False)
print("THRESHOLDS (from benign tuning traffic only)")
print(thr_df[["config", "sender", "benign_max", "threshold"]].to_string(index=False))
print()


# ---------------- Detector 1: rate only ----------------
def detector1(df, w_ms, T):
    win = TrailingWindow(w_ms / 1000)
    alert, last_above = False, -1e9
    out = []
    for t, sender, kind, estop in zip(df["t_s"], df["sender"], df["kind"], df["estop_state"]):
        count = win.add(t)
        if count > T:
            alert, last_above = True, t
        elif alert and t - last_above >= HOLD_S:
            alert = False
        action = "BLOCK_TOPIC" if alert else "FORWARD"
        out.append((count, T, "D1-RATE" if alert else "-", action, "CRITICAL" if alert else "NONE"))
    return out


# ---------------- Detector 2: context-aware ----------------
def detector2(df, w_ms):
    w_s = w_ms / 1000
    topic_win = TrailingWindow(w_s)
    sender_win = {}
    first_seen = {}
    estop_high_since = None
    quarantined = set()
    T_topic = thr[("D1n", w_ms)]
    out = []

    for t, s, kind, estop in zip(df["t_s"], df["sender"], df["kind"], df["estop_state"]):
        topic_count = topic_win.add(t)
        sender_win.setdefault(s, TrailingWindow(w_s))
        count = sender_win[s].add(t)
        first_seen.setdefault(s, t)
        unknown = s not in TRUSTED
        T_s = thr[("D2", w_ms, "UNKNOWN" if unknown else s)]
        is_stop = kind == "STOP"

        if estop == "missing":                                    # R1 fail-safe
            action = "FORWARD" if is_stop else "DROP"
            level = "CRITICAL" if topic_count > T_topic else "WARNING"
            out.append((topic_count, T_topic, "R1", action, level))
        elif estop == "true":                                     # R2 e-stop active
            out.append((count, T_s, "R2", "FORWARD" if is_stop else "DROP", "INFO"))
        elif s in quarantined:                                    # R3 quarantined
            out.append((count, T_s, "R3", "DROP", "WARNING"))   # contained, still visible
        elif s == "ESTOP" and is_stop:                            # R4 e-stop source
            if count > T_s:
                estop_high_since = t if estop_high_since is None else estop_high_since
            else:
                estop_high_since = None
            sustained = estop_high_since is not None and t - estop_high_since > PERSIST_S
            out.append((count, T_s, "R4", "FORWARD", "WARNING" if sustained else "NONE"))
        elif unknown and (count > T_s or t - first_seen[s] > PERSIST_S):   # R5
            quarantined.add(s)
            out.append((count, T_s, "R5", "QUARANTINE", "CRITICAL"))
        elif unknown:                                             # R6
            out.append((count, T_s, "R6", "FORWARD" if is_stop else "DROP", "WARNING"))
        elif count > T_s:                                         # R7 trusted but flooding
            out.append((count, T_s, "R7", "FORWARD" if is_stop else "DROP", "CRITICAL"))
        else:                                                     # R8
            out.append((count, T_s, "R8", "FORWARD", "NONE"))
    return out


# ---------------- Run everything ----------------
COLS = ["window_count", "threshold", "rule_id", "action", "alert_level"]
summary = []
for scen_id in index["id"]:
    df = load_input(scen_id)
    for w_ms in WINDOWS_MS:
        runs = {
            f"D1n_W{w_ms}": detector1(df, w_ms, thr[("D1n", w_ms)]),
            f"D1e_W{w_ms}": detector1(df, w_ms, thr[("D1e", w_ms)]),
            f"D2_W{w_ms}": detector2(df, w_ms),
        }
        for config, decisions in runs.items():
            dec = pd.DataFrame(decisions, columns=COLS)
            dec.insert(0, "msg_id", df["msg_id"])
            dec[["msg_id", "rule_id", "action", "alert_level"]].to_csv(
                DEC_DIR / f"{scen_id}__{config}.csv.gz", index=False)

            if scen_id in DEMO_SCENARIOS:
                full = pd.concat([df[["t_s", "sender", "kind", "estop_state"]], dec], axis=1)
                full.insert(0, "detector", config)
                full.insert(0, "scenario", scen_id)
                full.to_json(LOG_DIR / f"{scen_id}__{config}.jsonl", orient="records", lines=True)

            alerts = dec["alert_level"].isin(["WARNING", "CRITICAL"])
            first_alert = df.loc[alerts.values, "t_s"].min() if alerts.any() else None
            summary.append({"scenario": scen_id, "config": config,
                            "forwarded_pct": round(100 * (dec["action"] == "FORWARD").mean(), 1),
                            "first_alert_s": first_alert})

summary_df = pd.DataFrame(summary)
summary_df.to_csv(RESULTS_DIR / "detector_quicklook.csv", index=False)

print("QUICK LOOK (no ground truth used): % of messages forwarded, and first alert time")
look = summary_df[summary_df["scenario"].isin(DEMO_SCENARIOS)]
print(look.pivot(index="config", columns="scenario", values="forwarded_pct").to_string())
print()
print(look.pivot(index="config", columns="scenario", values="first_alert_s").to_string())
print()
print(f"Decisions saved for {len(index)} scenarios x {len(WINDOWS_MS) * 3} configs in {DEC_DIR}")
print(f"Full event logs (JSON lines) for {DEMO_SCENARIOS} in {LOG_DIR}")
