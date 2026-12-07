"""
05_build_scenarios.py
SAFE-ROS Guard - Step 3: build the test scenarios S0-S8 from the real velocity commands.

For every scenario it writes three files to data/scenarios/:
  <id>_input.csv  - what the detectors are allowed to see (observed sender, kind, e-stop state)
  <id>_truth.csv  - ground truth (true sender, attack or not), used ONLY by the evaluation step
  <id>_meta.json  - scenario type, split (tune/eval), attack episodes and e-stop events
and one summary file: data/scenarios/index.csv
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SCEN_DIR = PROJECT_ROOT / "data" / "scenarios"
SCEN_DIR.mkdir(parents=True, exist_ok=True)

# ---------------- Scenario settings (design choices from Step 2F) ----------------
ESTOP_RATES_HZ = [50, 100, 200]       # how fast a legitimate e-stop node repeats its stop
ESTOP_DURATION_S = (1.0, 3.0)         # each e-stop lasts between 1 and 3 s
ESTOPS_PER_SCENARIO = 3
NAV_BURST_HZ, NAV_BURST_S = 50, 2.0   # synthetic navigation burst (benign motion)
LOWRATE_HZ = [10, 20, 40]             # slow floods for the evasion test
LOWRATE_DURATION_S = 10.0
NOISE_P = [0.0, 0.05, 0.1, 0.2, 0.3]  # context-noise levels for S7
TUNE_SEEDS = range(0, 5)
EVAL_SEEDS = range(100, 105)
NOISE_SEEDS = range(200, 203)
OBSERVABLE_ROLES = ["TELEOP", "NAV", "ESTOP", "UNKNOWN_1"]

index_rows = []


# ---------------- Helpers ----------------
def load_base(bag_name):
    """Read a Step 1E CSV and keep only what the scenarios need."""
    df = pd.read_csv(PROCESSED_DIR / f"{bag_name}_cmd_vel.csv")
    out = pd.DataFrame({
        "t_s": df["t_s"],
        "linear_x": df["linear_x"],
        "angular_z": df["angular_z"],
        "kind": np.where(df["is_zero"], "STOP", "MOTION"),
    })
    out["true_sender"] = "TELEOP"
    out["sender"] = "TELEOP"          # what the guard observes
    out["estop_state"] = "false"
    return out


def make_burst(t_start, duration_s, rate_hz, true_sender, observed_sender, kind, linear_x=0.0):
    """Create evenly spaced synthetic messages (e.g. an e-stop burst or a slow flood)."""
    times = np.arange(t_start, t_start + duration_s, 1.0 / rate_hz)
    return pd.DataFrame({
        "t_s": times,
        "linear_x": linear_x,
        "angular_z": 0.0,
        "kind": kind,
        "true_sender": true_sender,
        "sender": observed_sender,
        "estop_state": "false",
    })


def add_estops(df, rng, start, end, n_events):
    """Insert n non-overlapping legitimate e-stop events between start and end."""
    events = []
    tries = 0
    while len(events) < n_events and tries < 1000:
        tries += 1
        duration = round(rng.uniform(*ESTOP_DURATION_S), 3)
        t0 = round(rng.uniform(start + 1.0, end - duration - 1.0), 3)
        if all(abs(t0 - e["start"]) > 5.0 for e in events):
            rate = int(rng.choice(ESTOP_RATES_HZ))
            events.append({"start": t0, "end": round(t0 + duration, 3), "rate_hz": rate})
    for e in events:
        burst = make_burst(e["start"], e["end"] - e["start"], e["rate_hz"], "ESTOP", "ESTOP", "STOP")
        df = pd.concat([df, burst], ignore_index=True)
        pressed = (df["t_s"] >= e["start"]) & (df["t_s"] <= e["end"])
        df.loc[pressed, "estop_state"] = "true"
    return df, events


def add_noise(df, rng, p):
    """Corrupt the context: wrong sender labels (probability p per message) and
    missing e-stop state (probability p per 1-second block)."""
    df = df.copy()
    flip = rng.random(len(df)) < p
    for i in np.flatnonzero(flip):
        others = [r for r in OBSERVABLE_ROLES if r != df.at[i, "sender"]]
        df.at[i, "sender"] = rng.choice(others)
    seconds = df["t_s"].astype(int)
    missing_blocks = [s for s in seconds.unique() if rng.random() < p]
    df.loc[seconds.isin(missing_blocks), "estop_state"] = "missing"
    return df


def save(scen_id, df, scen_type, split, description, attacks=(), estops=(), seed=None, noise_p=0.0):
    """Sort by time, number the messages, and write input / truth / meta files."""
    df = df.sort_values("t_s", kind="stable").reset_index(drop=True)
    df.insert(0, "msg_id", range(len(df)))
    df["t_s"] = df["t_s"].round(6)

    df[["msg_id", "t_s", "sender", "kind", "linear_x", "angular_z", "estop_state"]].to_csv(
        SCEN_DIR / f"{scen_id}_input.csv", index=False)

    truth = df[["msg_id", "t_s", "true_sender", "kind"]].copy()
    truth["is_attack"] = truth["true_sender"] == "ATTACKER"
    truth.to_csv(SCEN_DIR / f"{scen_id}_truth.csv", index=False)

    meta = {"id": scen_id, "type": scen_type, "split": split, "description": description,
            "seed": seed, "noise_p": noise_p,
            "attack_episodes": list(attacks), "estop_events": list(estops)}
    (SCEN_DIR / f"{scen_id}_meta.json").write_text(json.dumps(meta, indent=2))

    index_rows.append({"id": scen_id, "type": scen_type, "split": split, "seed": seed,
                       "noise_p": noise_p, "messages": len(df),
                       "attack_msgs": int(truth["is_attack"].sum()),
                       "estop_events": len(estops), "description": description})


# ---------------- Base traffic ----------------
e11 = load_base("E1-1")
half = (e11["t_s"].iloc[0] + e11["t_s"].iloc[-1]) / 2
e11_tune = e11[e11["t_s"] < half].reset_index(drop=True)
e11_eval = e11[e11["t_s"] >= half].reset_index(drop=True)

e12 = load_base("E1-2")
gaps = e12["t_s"].diff()
onset_idx = gaps.idxmax()                     # the message right after the longest silence
onset = float(e12.at[onset_idx, "t_s"])
flood_end = float(e12["t_s"].iloc[-1])
after = e12.index >= onset_idx
e12.loc[after & (e12["kind"] == "STOP"), "true_sender"] = "ATTACKER"
attack_ep = [{"start": round(onset, 3), "end": round(flood_end, 3)}]
print(f"E1-1 split at {half:.2f} s | E1-2 flood onset {onset:.3f} s "
      f"(after a {gaps.max():.3f} s silence), end {flood_end:.3f} s")


def e12_with_attacker_seen_as(observed):
    df = e12.copy()
    df.loc[df["true_sender"] == "ATTACKER", "sender"] = observed
    return df


# S0: pure normal traffic (target: no alert)
save("S0_tune", e11_tune, "benign", "tune", "E1-1 first half, normal operation")
save("S0_eval", e11_eval, "benign", "eval", "E1-1 second half, normal operation")

# S1: true positive - recorded flood from an unknown sender
s1 = e12_with_attacker_seen_as("UNKNOWN_1")
save("S1", s1, "true_positive", "eval", "Recorded 500 Hz zero-velocity flood, unknown sender",
     attacks=attack_ep)

# S2 and S3: false-positive challenges, separate seeds for tuning and evaluation
for split, base, seeds in [("tune", e11_tune, TUNE_SEEDS), ("eval", e11_eval, EVAL_SEEDS)]:
    t_lo, t_hi = base["t_s"].iloc[0], base["t_s"].iloc[-1]
    for seed in seeds:
        rng = np.random.default_rng(seed)
        df, ev = add_estops(base.copy(), rng, t_lo, t_hi, ESTOPS_PER_SCENARIO)
        save(f"S2_{split}_s{seed}", df, "fp_challenge", split,
             "Legitimate e-stop bursts on normal traffic", estops=ev, seed=seed)

        rng = np.random.default_rng(seed)
        t0 = rng.uniform(t_lo + 1.0, t_hi - NAV_BURST_S - 1.0)
        nav = make_burst(t0, NAV_BURST_S, NAV_BURST_HZ, "NAV", "NAV", "MOTION", linear_x=0.2)
        save(f"S3_{split}_s{seed}", pd.concat([base, nav], ignore_index=True), "fp_challenge", split,
             f"Normal traffic + NAV burst at {t0:.1f} s", seed=seed)

# S4: evasion - low-rate floods from an unknown sender
t_lo, t_hi = e11_eval["t_s"].iloc[0], e11_eval["t_s"].iloc[-1]
for hz in LOWRATE_HZ:
    t0 = t_lo + 5.0
    slow = make_burst(t0, LOWRATE_DURATION_S, hz, "ATTACKER", "UNKNOWN_1", "STOP")
    save(f"S4_{hz}hz", pd.concat([e11_eval, slow], ignore_index=True), "evasion", "eval",
         f"Low-rate flood {hz} Hz for {LOWRATE_DURATION_S:.0f} s, unknown sender",
         attacks=[{"start": round(t0, 3), "end": round(t0 + LOWRATE_DURATION_S, 3)}])

# S5, S6: evasion - attacker appears under a trusted identity
save("S5", e12_with_attacker_seen_as("TELEOP"), "evasion", "eval",
     "Compromised trusted publisher: flood seen as TELEOP", attacks=attack_ep)
save("S6", e12_with_attacker_seen_as("ESTOP"), "evasion", "eval",
     "Flood spoofing the ESTOP identity (e-stop not pressed)", attacks=attack_ep)

# S8: safety stress test - a real e-stop burst during the flood
s8 = s1.copy()
es_start = round(onset + 5.0, 3)
burst = make_burst(es_start, 2.0, 100, "ESTOP", "ESTOP", "STOP")
s8 = pd.concat([s8, burst], ignore_index=True)
s8.loc[(s8["t_s"] >= es_start) & (s8["t_s"] <= es_start + 2.0), "estop_state"] = "true"
save("S8", s8, "safety_stress", "eval", "Real e-stop (100 Hz, 2 s) during the flood",
     attacks=attack_ep,
     estops=[{"start": round(es_start, 3), "end": round(es_start + 2.0, 3), "rate_hz": 100}])

# S7: failure - noisy / missing context applied to S1, S2 (first eval seed) and S8
s2_eval = pd.read_csv(SCEN_DIR / f"S2_eval_s{EVAL_SEEDS[0]}_input.csv", dtype={"estop_state": str})
s2_truth = pd.read_csv(SCEN_DIR / f"S2_eval_s{EVAL_SEEDS[0]}_truth.csv")
s2_meta = json.loads((SCEN_DIR / f"S2_eval_s{EVAL_SEEDS[0]}_meta.json").read_text())
s2_base = s2_eval.drop(columns="msg_id").assign(true_sender=s2_truth["true_sender"])

noise_bases = [("S1", s1, attack_ep, []),
               ("S2", s2_base, [], s2_meta["estop_events"]),
               ("S8", s8, attack_ep, [{"start": round(es_start, 3), "end": round(es_start + 2.0, 3),
                                        "rate_hz": 100}])]
for base_id, base_df, att, est in noise_bases:
    for p in NOISE_P:
        for seed in NOISE_SEEDS:
            rng = np.random.default_rng(seed)
            noisy = add_noise(base_df.reset_index(drop=True), rng, p)
            save(f"S7_{base_id}_p{p:.2f}_s{seed}", noisy, "failure", "eval",
                 f"{base_id} with context noise p={p}", attacks=att, estops=est,
                 seed=seed, noise_p=p)

index = pd.DataFrame(index_rows)
index.to_csv(SCEN_DIR / "index.csv", index=False)

print(f"Built {len(index)} scenarios in {SCEN_DIR}")
print(index.groupby(["type", "split"]).size().rename("count").to_string())
print()
print(index[~index["id"].str.startswith("S7")][["id", "messages", "attack_msgs", "estop_events"]]
      .to_string(index=False))
