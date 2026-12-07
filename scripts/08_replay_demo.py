"""
08_replay_demo.py
SAFE-ROS Guard - Step 6: live replay demo for the presentation.

Replays one scenario second by second and shows, side by side, what Detector 1 and
Detector 2 did with every message (decisions produced by 06_run_detectors.py).
The "who really sent it" columns come from the ground truth and are shown for the AUDIENCE only;
the detectors never saw them.

Usage (PowerShell):
  python scripts\\08_replay_demo.py                      (S8, from 20 s, real time)
  python scripts\\08_replay_demo.py --start 0 --speed 4  (whole scenario, 4x faster)
  python scripts\\08_replay_demo.py --scenario S2_eval_s100 --start 0 --speed 5
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCEN_DIR = PROJECT_ROOT / "data" / "scenarios"
DEC_DIR = PROJECT_ROOT / "results" / "decisions"
LOG_DIR = PROJECT_ROOT / "results" / "event_logs"

parser = argparse.ArgumentParser(description="SAFE-ROS Guard replay demo")
parser.add_argument("--scenario", default="S8")
parser.add_argument("--d1", default="D1n_W100", help="Detector 1 configuration to show")
parser.add_argument("--d2", default="D2_W1000", help="Detector 2 configuration to show")
parser.add_argument("--start", type=float, default=20.0, help="scenario time to start from (s)")
parser.add_argument("--speed", type=float, default=1.0, help="2 = twice as fast")
args = parser.parse_args()

# ---------------- Load data ----------------
inp = pd.read_csv(SCEN_DIR / f"{args.scenario}_input.csv", dtype={"estop_state": str})
truth = pd.read_csv(SCEN_DIR / f"{args.scenario}_truth.csv")
meta = json.loads((SCEN_DIR / f"{args.scenario}_meta.json").read_text())
d1 = pd.read_csv(DEC_DIR / f"{args.scenario}__{args.d1}.csv.gz")
d2 = pd.read_csv(DEC_DIR / f"{args.scenario}__{args.d2}.csv.gz")

df = inp.copy()
df["who"] = np.select([truth["true_sender"] == "ATTACKER", truth["true_sender"] == "ESTOP",
                       inp["kind"] == "MOTION"], ["attacker", "estop", "op_motion"], "op_stop")
df["d1_fwd"] = d1["action"] == "FORWARD"
df["d2_fwd"] = d2["action"] == "FORWARD"
df["d1_rule"], df["d2_rule"], df["d2_action"] = d1["rule_id"], d2["rule_id"], d2["action"]
df = df[df["t_s"] >= args.start]


def bar(n, scale=20, width=12):
    """A small text bar so the audience can see volume at a glance."""
    return ("#" * min(width, int(np.ceil(n / scale)))).ljust(width)


def cell(sub, who):
    s = sub[sub["who"] == who]
    if len(s) == 0:
        return f"{'-':>4} {'-':>4} {'-':>4}"
    return f"{len(s):>4} {int(s['d1_fwd'].sum()):>4} {int(s['d2_fwd'].sum()):>4}"


# ---------------- Header ----------------
print("=" * 98)
print(f"SAFE-ROS Guard replay | scenario {args.scenario}: {meta['description']}")
for ep in meta["attack_episodes"]:
    print(f"  attack (ground truth): {ep['start']:.2f} s -> {ep['end']:.2f} s")
for ev in meta["estop_events"]:
    print(f"  legitimate e-stop pressed: {ev['start']:.2f} s -> {ev['end']:.2f} s ({ev['rate_hz']} Hz)")
print(f"  left: {args.d1} (rate only)   right: {args.d2} (context-aware)   speed x{args.speed}")
print("=" * 98)
print("         |  attacker msgs  | operator motion |  e-stop msgs    |")
print("   t (s) | sent   D1   D2  | sent   D1   D2  | sent   D1   D2  | attack volume")
print("-" * 98)

# ---------------- Replay ----------------
d1_blocking, d2_quarantined, estop_on = False, set(), False
wall_start, t0 = time.time(), args.start
groups = dict(tuple(df.groupby(np.floor(df["t_s"]).astype(int))))
for second in range(int(np.floor(args.start)), int(np.floor(inp["t_s"].iloc[-1])) + 1):
    sub = groups.get(second, df.iloc[0:0])
    # wait until this second is due (real time / speed)
    due = wall_start + (second - t0) / args.speed
    time.sleep(max(0.0, due - time.time()))

    # events that happen inside this second, in time order
    for _, r in sub.iterrows():
        now_blocking = not r["d1_fwd"]
        if now_blocking != d1_blocking:
            d1_blocking = now_blocking
            state = "ALERT -> BLOCKING THE WHOLE TOPIC" if d1_blocking else "alert cleared, forwarding again"
            print(f"  >> {r['t_s']:7.3f} s  D1: {state}")
        if r["d2_action"] == "QUARANTINE" and r["sender"] not in d2_quarantined:
            d2_quarantined.add(r["sender"])
            print(f"  >> {r['t_s']:7.3f} s  D2: rule {r['d2_rule']} -> QUARANTINE sender '{r['sender']}' (CRITICAL)")
        pressed = r["estop_state"] == "true"
        if pressed != estop_on:
            estop_on = pressed
            print(f"  >> {r['t_s']:7.3f} s  E-STOP {'PRESSED by operator' if pressed else 'released'}")

    attack_n = int((sub["who"] == "attacker").sum())
    print(f"  {second:6d} | {cell(sub, 'attacker')}  | {cell(sub, 'op_motion')}  | "
          f"{cell(sub, 'estop')}  | {bar(attack_n)}")

# ---------------- Summary ----------------
print("-" * 98)
print("SUMMARY (messages forwarded to the robot / messages sent, over the replayed part)")
for who, label in [("attacker", "attacker flood"), ("op_motion", "operator motion"),
                   ("estop", "legitimate e-stop")]:
    s = df[df["who"] == who]
    if len(s):
        print(f"  {label:<18}  D1: {int(s['d1_fwd'].sum()):>5} / {len(s):<5}   "
              f"D2: {int(s['d2_fwd'].sum()):>5} / {len(s):<5}")
print()
print(f"D2 quarantined: {sorted(d2_quarantined) if d2_quarantined else 'nobody'}")

# ---------------- Manual recovery (SR7) ----------------
if d2_quarantined:
    input("\nPress Enter to perform the operator's manual reset (SR7)... ")
    entry = {"time": datetime.now().isoformat(timespec="seconds"), "scenario": args.scenario,
             "action": "MANUAL_RESET", "released": sorted(d2_quarantined),
             "by": "operator", "note": "quarantine lifted after investigation"}
    with open(LOG_DIR / "operator_actions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    print(f"Logged to results/event_logs/operator_actions.jsonl: {json.dumps(entry)}")
