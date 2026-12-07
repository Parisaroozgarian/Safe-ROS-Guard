"""
03_compute_stats.py
SAFE-ROS Guard - Step 1F: describe normal (E1-1) and attack (E1-2) velocity-command traffic.
Reads data/processed/<bag>_cmd_vel.csv
Writes results/data_facts.csv and data/processed/<bag>_windows_100ms.csv
"""

from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
RESULTS_DIR = PROJECT_ROOT / "results"
BAG_NAMES = ["E1-1", "E1-2"]
WINDOW_MS = 100

RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def window_counts(df, window_ms):
    """Count messages (and zero messages) in fixed time windows, including empty windows."""
    window_id = (df["t_s"] * 1000 // window_ms).astype(int)
    all_ids = range(window_id.max() + 1)
    counts = df.groupby(window_id).size().reindex(all_ids, fill_value=0)
    zeros = df.groupby(window_id)["is_zero"].sum().reindex(all_ids, fill_value=0)
    return pd.DataFrame({
        "window_start_s": [i * window_ms / 1000 for i in all_ids],
        "msg_count": counts.values,
        "zero_count": zeros.values.astype(int),
    })


facts = []
windows = {}

for bag_name in BAG_NAMES:
    df = pd.read_csv(PROCESSED_DIR / f"{bag_name}_cmd_vel.csv")

    # 1. Basic counts and time span
    n = len(df)
    first_s = df["t_s"].iloc[0]
    last_s = df["t_s"].iloc[-1]
    span_s = last_s - first_s

    # 2. Gaps between consecutive messages, in milliseconds
    gaps_ms = df["t_ns"].diff().dropna() / 1e6

    # 3. Messages per 100 ms window and per 1 s window
    win = window_counts(df, WINDOW_MS)
    win_1s = window_counts(df, 1000)
    win.to_csv(PROCESSED_DIR / f"{bag_name}_windows_100ms.csv", index=False)
    windows[bag_name] = win

    facts.append({
        "bag": bag_name,
        "messages": n,
        "first_msg_s": round(first_s, 3),
        "last_msg_s": round(last_s, 3),
        "span_s": round(span_s, 3),
        "mean_rate_per_s": round(n / span_s, 2),
        "zero_msgs": int(df["is_zero"].sum()),
        "zero_pct": round(100 * df["is_zero"].mean(), 2),
        "gap_min_ms": round(gaps_ms.min(), 3),
        "gap_median_ms": round(gaps_ms.median(), 3),
        "gap_mean_ms": round(gaps_ms.mean(), 3),
        "gap_p95_ms": round(np.percentile(gaps_ms, 95), 3),
        "gap_p99_ms": round(np.percentile(gaps_ms, 99), 3),
        "gap_max_ms": round(gaps_ms.max(), 3),
        "gaps_under_1ms": int((gaps_ms < 1).sum()),
        "gaps_under_1ms_pct": round(100 * (gaps_ms < 1).mean(), 2),
        "win100_mean": round(win["msg_count"].mean(), 2),
        "win100_median": win["msg_count"].median(),
        "win100_p95": np.percentile(win["msg_count"], 95),
        "win100_p99": np.percentile(win["msg_count"], 99),
        "win100_max": int(win["msg_count"].max()),
        "win100_empty": int((win["msg_count"] == 0).sum()),
        "peak_rate_from_100ms_per_s": int(win["msg_count"].max()) * (1000 // WINDOW_MS),
        "win1s_max": int(win_1s["msg_count"].max()),
    })

facts_df = pd.DataFrame(facts)
facts_df.to_csv(RESULTS_DIR / "data_facts.csv", index=False)

print("DATA FACTS (one column per bag)")
print(facts_df.set_index("bag").astype(object).T.to_string())

# Exploratory only 
normal_max = windows["E1-1"]["msg_count"].max()
attack_win = windows["E1-2"]
above = attack_win[attack_win["msg_count"] > normal_max]
print()
print(f"Exploratory: busiest 100 ms window in E1-1 had {normal_max} messages.")
print(f"E1-2 windows above that: {len(above)} of {len(attack_win)}")
if len(above) > 0:
    print(f"First such window starts at {above['window_start_s'].iloc[0]:.1f} s, "
          f"last starts at {above['window_start_s'].iloc[-1]:.1f} s")

print()
print(f"Saved: {RESULTS_DIR / 'data_facts.csv'}")
print(f"Saved: {PROCESSED_DIR / 'E1-1_windows_100ms.csv'} and E1-2_windows_100ms.csv")