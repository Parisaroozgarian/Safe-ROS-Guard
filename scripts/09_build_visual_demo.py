"""
09_build_visual_demo.py
SAFE-ROS Guard - visual replay demo.

Builds ONE self-contained web page (plots/safe_ros_guard_demo.html) from your real results.
Open it in any browser (double-click). It works offline: no internet, no ROS 2, no Python needed
while presenting.

Decisions come from 06_run_detectors.py. The "who really sent it" labels come from the ground
truth and are shown for the AUDIENCE only - the detectors never saw them.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCEN_DIR = PROJECT_ROOT / "data" / "scenarios"
DEC_DIR = PROJECT_ROOT / "results" / "decisions"
OUT_FILE = PROJECT_ROOT / "plots" / "safe_ros_guard_demo.html"

# Scenarios shown in the demo: (id, short title, Detector 1 config, Detector 2 config, start time)
DEMO = [
    ("S8", "E-stop during the flood", "D1n_W100", "D2_W1000", 20.0,
     "The flood starts at about 25 s, and the operator presses the e-stop at about 30 s. "
     "Watch the e-stop row: D1 is blocking the whole topic, so every e-stop is dropped. "
     "D2 has cut off only the attacker, so every e-stop reaches the robot."),
    ("S1", "Recorded 500 Hz flood", "D1n_W100", "D2_W1000", 20.0,
     "The recorded attack. D1 blocks everyone, the operator included. "
     "D2 quarantines only the unknown sender, and the operator keeps control of the robot."),
    ("S2_eval_s100", "E-stops, no attack", "D1n_W1000", "D2_W1000", 55.0,
     "There is no attack here. At the 200 Hz e-stop (about 65 s) D1 mistakes the burst for a flood "
     "and blocks it: a false alarm that drops real e-stops. D2 knows the sender is the e-stop node."),
    ("S4_20hz", "Slow flood (evasion)", "D1n_W100", "D2_W1000", 38.0,
     "A 20 Hz flood stays under D1's rate threshold, so D1 never reacts. "
     "D2 warns as soon as an unknown sender appears and quarantines it after 2 s."),
    ("S6", "Spoofed e-stop (limitation)", "D1n_W100", "D2_W1000", 20.0,
     "The attacker pretends to be the e-stop node. D2 never blocks e-stop commands (safety first), "
     "so it only warns: the robot stays stopped, but the denial of service succeeds. "
     "Authenticated identities (SROS2) would close this gap."),
]
BIN_S = 0.1   # 100 ms bars
WHO = ["attacker", "operator", "estop"]


def build(scen_id, title, c1, c2, start, note):
    inp = pd.read_csv(SCEN_DIR / f"{scen_id}_input.csv", dtype={"estop_state": str})
    truth = pd.read_csv(SCEN_DIR / f"{scen_id}_truth.csv")
    meta = json.loads((SCEN_DIR / f"{scen_id}_meta.json").read_text())
    d1 = pd.read_csv(DEC_DIR / f"{scen_id}__{c1}.csv.gz")
    d2 = pd.read_csv(DEC_DIR / f"{scen_id}__{c2}.csv.gz")

    who = np.select([truth["true_sender"] == "ATTACKER", truth["true_sender"] == "ESTOP"],
                    [0, 2], 1)                      # 0 attacker, 1 operator, 2 e-stop
    motion = (inp["kind"] == "MOTION").to_numpy()
    f1 = (d1["action"] == "FORWARD").to_numpy()
    f2 = (d2["action"] == "FORWARD").to_numpy()
    t = inp["t_s"].to_numpy()
    keep = t >= start
    end = float(t[-1])

    # Events (alert changes, quarantine, e-stop), computed from the decisions
    events, blocking, quarantined, warned, pressed = [], False, set(), set(), False
    for i in np.flatnonzero(keep):
        if (not f1[i]) != blocking:
            blocking = not f1[i]
            events.append([round(t[i], 3), "d1", "Alert: blocking all traffic" if blocking
                           else "Alert cleared: forwarding again"])
        sender, rule, level = inp.at[i, "sender"], d2.at[i, "rule_id"], d2.at[i, "alert_level"]
        if d2.at[i, "action"] == "QUARANTINE" and sender not in quarantined:
            quarantined.add(sender)
            events.append([round(t[i], 3), "d2", f"Rule {rule}: quarantined sender '{sender}'"])
        elif level in ("WARNING", "CRITICAL") and rule != "R3" and (sender, rule) not in warned:
            warned.add((sender, rule))
            events.append([round(t[i], 3), "d2", f"Rule {rule}: {level.lower()} for sender '{sender}'"])
        now = inp.at[i, "estop_state"] == "true"
        if now != pressed:
            pressed = now
            events.append([round(t[i], 3), "both", "E-stop pressed by the operator" if now
                           else "E-stop released"])

    # 100 ms bars: messages sent, and delivered by each detector, per sender type
    n_bins = int(np.ceil((end - start) / BIN_S)) + 1
    b = np.clip(((t[keep] - start) / BIN_S).astype(int), 0, n_bins - 1)
    bars = {}
    for k, name in enumerate(WHO):
        m = who[keep] == k
        bars[name] = {
            "sent": np.bincount(b[m], minlength=n_bins).tolist(),
            "d1": np.bincount(b[m & f1[keep]], minlength=n_bins).tolist(),
            "d2": np.bincount(b[m & f2[keep]], minlength=n_bins).tolist(),
        }

    return {
        "id": scen_id, "title": title, "note": note, "d1": c1, "d2": c2, "start": start, "end": end,
        "bin": BIN_S,
        "attacks": meta["attack_episodes"], "estops": meta["estop_events"],
        # per message: time, sender type, is motion, D1 forwarded, D2 forwarded
        "msgs": [[round(float(a), 4), int(w), int(mo), int(x), int(y)]
                 for a, w, mo, x, y in zip(t[keep], who[keep], motion[keep], f1[keep], f2[keep])],
        "events": events, "bars": bars,
    }


TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SAFE-ROS Guard - live replay</title>
<style>
  :root {
    --page: #1c2129; --panel: #242a34; --raise: #2c3340; --line: #363e4c;
    --ink: #e8ebf0; --ink2: #a7afbd; --muted: #7d8696;
    --attacker: #d95926; --operator: #3987e5; --estop: #199e70;
    --block: #ff8a80; --blockbg: #3b2528; --safe: #6fd3a5; --safebg: #1f3830;
    --warn: #f2c14e; --warnbg: #3a3323;
    --display: "Bahnschrift", "DIN Alternate", "Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif;
    --body: "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, sans-serif;
  }
  * { box-sizing: border-box; }
  html { background: var(--page); }
  body { margin: 0; color: var(--ink); font: 15px/1.45 var(--body); }
  .wrap { max-width: 1280px; margin: 0 auto; padding: 22px 28px 30px; }
  button { font: inherit; color: var(--ink); background: var(--raise); border: 1px solid var(--line);
           border-radius: 7px; padding: 7px 13px; cursor: pointer; }
  button:hover { border-color: var(--muted); }
  button:focus-visible, .track:focus-visible { outline: 2px solid var(--operator); outline-offset: 2px; }
  button.on { background: var(--ink); color: var(--page); border-color: var(--ink); }
  .num { font-variant-numeric: tabular-nums; }

  /* header */
  .top { display: flex; align-items: flex-end; justify-content: space-between; gap: 20px; flex-wrap: wrap; }
  h1 { font-family: var(--display); font-weight: 600; font-size: 34px; letter-spacing: 0.01em; margin: 0; line-height: 1; }
  .lede { color: var(--ink2); margin: 6px 0 0; }
  .scen { display: flex; gap: 6px; flex-wrap: wrap; }
  .scen button { display: flex; align-items: center; gap: 8px; }
  .scen kbd { font: 12px var(--display); color: var(--muted); border: 1px solid var(--line); border-radius: 4px;
              padding: 0 5px; }
  .scen button.on kbd { color: var(--page); border-color: var(--page); }

  .note { margin: 18px 0 0; padding: 12px 16px; background: var(--panel); border-left: 3px solid var(--ink2);
          border-radius: 0 8px 8px 0; color: var(--ink2); max-width: 80ch; }
  .note strong { color: var(--ink); font-weight: 600; }

  /* transport */
  .transport { display: grid; grid-template-columns: auto auto 1fr auto; gap: 14px; align-items: center; margin-top: 18px; }
  .speeds { display: flex; gap: 4px; align-items: center; color: var(--muted); }
  .speeds span { margin-right: 4px; }
  .track { position: relative; height: 26px; background: var(--panel); border: 1px solid var(--line);
           border-radius: 6px; cursor: pointer; overflow: hidden; }
  .seg { position: absolute; top: 0; bottom: 0; }
  .seg.a { background: rgba(217, 89, 38, 0.28); }
  .seg.e { background: rgba(25, 158, 112, 0.45); }
  .fill { position: absolute; top: 0; bottom: 0; left: 0; background: rgba(232, 235, 240, 0.07); }
  .head { position: absolute; top: -2px; bottom: -2px; width: 2px; background: var(--ink); }
  .ticks { position: relative; height: 18px; color: var(--muted); font-size: 12px; margin-top: 3px; }
  .ticks span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
  .clock { font-family: var(--display); font-size: 40px; font-weight: 600; line-height: 1; min-width: 4.6ch; text-align: right; }
  .clock small { font-size: 18px; color: var(--muted); margin-left: 3px; }

  .flags { display: flex; gap: 10px; min-height: 34px; margin: 14px 0 6px; }
  .flag { display: none; align-items: center; gap: 8px; padding: 5px 12px; border-radius: 6px; font-weight: 600; }
  .flag.show { display: inline-flex; }
  .flag.a { background: rgba(217, 89, 38, 0.18); color: #ff9b6b; }
  .flag.e { background: var(--safebg); color: var(--safe); }
  .flag i { width: 9px; height: 9px; border-radius: 50%; background: currentColor; }

  /* detector panels: the centre of the page */
  .duel { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
  .det { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 18px 20px 14px;
         border-top: 4px solid var(--line); transition: border-color 0.25s; }
  .det.block { border-top-color: var(--block); }
  .det.safe { border-top-color: var(--safe); }
  .det.warn { border-top-color: var(--warn); }
  .det header { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
  .det h2 { font-family: var(--display); font-weight: 600; font-size: 21px; margin: 0; }
  .det .cfg { color: var(--muted); font-size: 13px; }
  .det .what { color: var(--ink2); font-size: 13.5px; margin: 2px 0 0; }
  .status { display: grid; grid-template-columns: 1fr auto; gap: 12px; align-items: center; margin: 14px 0 10px; }
  .pill { padding: 8px 12px; border-radius: 7px; font-weight: 600; background: var(--raise); color: var(--ink2); }
  .pill.block { background: var(--blockbg); color: var(--block); }
  .pill.safe { background: var(--safebg); color: var(--safe); }
  .pill.warn { background: var(--warnbg); color: var(--warn); }
  .robot { text-align: right; }
  .robot span { display: block; font-size: 12px; color: var(--muted); }
  .robot b { font-family: var(--display); font-size: 22px; font-weight: 600; }
  .robot b.moving { color: var(--operator); }
  .robot b.stopped { color: var(--ink2); }
  .row { display: grid; grid-template-columns: 10.5em 1fr 10.5em; gap: 12px; align-items: center; padding: 8px 0;
         border-top: 1px solid var(--line); }
  .row .lbl { display: flex; align-items: center; gap: 8px; }
  .row .lbl i { width: 10px; height: 10px; border-radius: 3px; flex: none; }
  .bar { height: 8px; background: var(--raise); border-radius: 4px; overflow: hidden; }
  .bar div { height: 100%; border-radius: 4px; }
  .row .val { text-align: right; white-space: nowrap; }
  .row .val em { font-style: normal; color: var(--muted); margin-left: 6px; display: inline-block; min-width: 3.2em; }

  /* chart and log */
  .lower { display: grid; grid-template-columns: 1fr 360px; gap: 18px; margin-top: 18px; }
  .box { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .box h3 { font-family: var(--display); font-weight: 600; font-size: 16px; margin: 0; }
  .box .hint { color: var(--muted); font-size: 13px; margin: 2px 0 8px; }
  canvas { width: 100%; height: 280px; display: block; }
  .log ul { list-style: none; margin: 6px 0 0; padding: 0; max-height: 300px; overflow: auto; }
  .log li { display: grid; grid-template-columns: 4.6em 4.4em 1fr; gap: 8px; padding: 6px 0;
            border-top: 1px solid var(--line); font-size: 14px; }
  .log li.empty { display: block; color: var(--muted); }
  .tag { font-size: 12px; font-weight: 700; text-align: center; border-radius: 4px; padding: 1px 0; align-self: start; }
  .tag.d1 { background: var(--blockbg); color: var(--block); }
  .tag.d2 { background: var(--safebg); color: var(--safe); }
  .tag.both { background: var(--raise); color: var(--ink2); }
  footer { color: var(--muted); font-size: 12.5px; margin-top: 16px; max-width: 110ch; }
  .keys { color: var(--muted); font-size: 12.5px; margin-top: 4px; }

  @media (max-width: 980px) {
    .duel, .lower { grid-template-columns: 1fr; }
    .transport { grid-template-columns: auto auto 1fr; }
    .clock { grid-column: 1 / -1; text-align: left; }
  }
  @media (prefers-reduced-motion: reduce) { .det { transition: none; } }
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <h1>SAFE-ROS Guard</h1>
      <p class="lede">Rate-only vs context-aware detection of velocity-command flooding, replayed on real ROS 2 data</p>
    </div>
    <nav class="scen" id="scen" aria-label="Scenario"></nav>
  </div>

  <p class="note" id="note"></p>

  <div class="transport">
    <button id="play" aria-label="Play or pause">Play</button>
    <div class="speeds" id="speeds"><span>Speed</span></div>
    <div>
      <div class="track" id="track" tabindex="0" role="slider" aria-label="Replay position">
        <div class="fill" id="fill"></div>
        <div class="head" id="head"></div>
      </div>
      <div class="ticks num" id="ticks"></div>
    </div>
    <div class="clock num" id="clock"></div>
  </div>

  <div class="flags">
    <span class="flag a" id="fA"><i></i>Attack in progress (ground truth)</span>
    <span class="flag e" id="fE"><i></i>E-stop pressed by the operator</span>
  </div>

  <div class="duel">
    <section class="det" id="d0"></section>
    <section class="det" id="d1"></section>
  </div>

  <div class="lower">
    <div class="box">
      <h3>Commands every 100 ms: sent, and delivered to the robot</h3>
      <p class="hint">Each sender's rows share one scale. Orange shading: attack. Green shading: e-stop pressed.</p>
      <canvas id="cv"></canvas>
    </div>
    <div class="box log">
      <h3>Event log</h3>
      <ul id="log"></ul>
    </div>
  </div>

  <p class="keys">Keys: Space play or pause, R restart, 1 to 5 choose a scenario, arrow keys jump 1 s. Click the timeline to jump.</p>
  <footer>Replay of the decisions made by 06_run_detectors.py on the real dataset (Sobr&iacute;n Hidalgo, 2025, Zenodo).
  Who really sent each command comes from the ground truth and is shown for the audience only; the detectors never saw it.
  The robot follows the last delivered command and stops by itself after 0.5 s without one (controller timeout).</footer>
</div>

<script>
const DATA = __DATA__;
const HEX = ["#d95926", "#3987e5", "#199e70"];
const WHO = ["attacker", "operator", "estop"];
const NAMES = ["Attacker", "Operator", "E-stop"];
const ORDER = [2, 1, 0];
const TIMEOUT = 0.5;
const DET = [
  { name: "Detector 1", what: "Rate only: counts messages, cannot tell senders apart" },
  { name: "Detector 2", what: "Context-aware: also uses sender identity and e-stop state" },
];
const $ = id => document.getElementById(id);

let S, T, idx, st, playing = false, speed = 1, lastFrame = null;

function clearState() {
  T = S.start; idx = 0;
  st = { sent: [0, 0, 0], del: [[0, 0, 0], [0, 0, 0]], last: [null, null] };
}

function choose(scen) {
  S = scen; playing = false; clearState();
  document.querySelectorAll("#scen button").forEach(b => b.classList.toggle("on", b.dataset.id === S.id));
  $("note").innerHTML = `<strong>${S.title}.</strong> ${S.note}`;
  const span = S.end - S.start, step = span > 40 ? 10 : 5;
  const first = Math.ceil(S.start / step) * step, ticks = [];
  for (let t = first; t <= S.end; t += step) ticks.push(`<span style="left:${(t - S.start) / span * 100}%">${t} s</span>`);
  $("ticks").innerHTML = ticks.join("");
  const pct = t => `${(Math.max(t, S.start) - S.start) / span * 100}%`;
  const segs = S.attacks.map(a => `<div class="seg a" style="left:${pct(a.start)};width:calc(${pct(a.end)} - ${pct(a.start)})"></div>`)
    .concat(S.estops.map(e => `<div class="seg e" style="left:${pct(e.start)};width:calc(${pct(e.end)} - ${pct(e.start)})"></div>`));
  $("track").querySelectorAll(".seg").forEach(n => n.remove());
  $("track").insertAdjacentHTML("afterbegin", segs.join(""));
  render();
}

function advance(newT) {
  T = Math.max(S.start, Math.min(newT, S.end));
  const m = S.msgs;
  while (idx < m.length && m[idx][0] <= T) {
    const [t, w, motion, f1, f2] = m[idx];
    st.sent[w]++;
    [f1, f2].forEach((f, d) => { if (f) { st.del[d][w]++; st.last[d] = { t, motion }; } });
    idx++;
  }
  if (T >= S.end) playing = false;
}

function seek(t) { clearState(); advance(t); render(); }

const seen = () => S.events.filter(e => e[0] <= T);

function guard(d) {
  const ev = seen();
  if (d === 0) {
    const last = ev.filter(e => e[1] === "d1").pop();
    return last && last[2].startsWith("Alert") ? ["block", "Blocking all traffic"] : ["", "Forwarding all commands"];
  }
  const mine = ev.filter(e => e[1] === "d2");
  if (mine.some(e => e[2].includes("quarantined"))) return ["safe", "Attacker quarantined, others forwarded"];
  if (mine.length) return ["warn", "Warning raised, stops still forwarded"];
  return ["", "Forwarding, nothing suspicious"];
}

function robot(d) {
  const l = st.last[d];
  return l && l.motion && T - l.t < TIMEOUT ? "moving" : "stopped";
}

function panel(d) {
  const [cls, text] = guard(d), r = robot(d);
  const rows = ORDER.map(w => {
    const sent = st.sent[w], del = st.del[d][w], p = sent ? del / sent : 0;
    return `<div class="row"><div class="lbl"><i style="background:${HEX[w]}"></i>${NAMES[w]} delivered</div>
      <div class="bar"><div style="width:${p * 100}%;background:${HEX[w]}"></div></div>
      <div class="val num">${del} / ${sent}<em>${sent ? Math.round(p * 100) + "%" : ""}</em></div></div>`;
  }).join("");
  $("d" + d).className = "det " + cls;
  return `<header><h2>${DET[d].name}</h2><span class="cfg">${d === 0 ? S.d1 : S.d2}</span></header>
    <p class="what">${DET[d].what}</p>
    <div class="status"><div class="pill ${cls}">${text}</div>
      <div class="robot"><span>Robot</span><b class="${r}">${r === "moving" ? "Moving" : "Stopped"}</b></div></div>
    ${rows}`;
}

function draw() {
  const cv = $("cv"), dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d"); g.scale(dpr, dpr);
  const left = 132, right = 18, top = 4, axisH = 20, rowH = (H - top - axisH) / 9;
  const x = t => left + (t - S.start) / (S.end - S.start) * (W - left - right);
  const shade = (a, b, col) => { const x0 = x(Math.max(a, S.start)), x1 = x(Math.min(b, T));
    if (x1 > x0) { g.fillStyle = col; g.fillRect(x0, top, x1 - x0, rowH * 9); } };
  S.attacks.forEach(a => shade(a.start, a.end, "rgba(217,89,38,0.16)"));
  S.estops.forEach(e => shade(e.start, e.end, "rgba(25,158,112,0.22)"));
  g.font = "12.5px Segoe UI, system-ui, sans-serif"; g.textBaseline = "middle";
  const bw = Math.max(1, (W - left - right) * S.bin / (S.end - S.start));
  WHO.forEach((w, k) => {
    const bars = S.bars[w], max = Math.max(1, ...bars.sent);
    ["sent", "d1", "d2"].forEach((key, j) => {
      const r = k * 3 + j, y0 = top + r * rowH;
      g.fillStyle = j === 0 ? "#e8ebf0" : "#a7afbd";
      g.fillText(j === 0 ? `${NAMES[k]} sent` : `  by Detector ${j}`, 4, y0 + rowH / 2);
      g.strokeStyle = j === 2 ? "#4a5263" : "#363e4c"; g.beginPath();
      g.moveTo(left, y0 + rowH + 0.5); g.lineTo(W - right, y0 + rowH + 0.5); g.stroke();
      g.fillStyle = HEX[k]; g.globalAlpha = j === 0 ? 0.5 : 1;
      bars[key].forEach((v, i) => { const t0 = S.start + i * S.bin;
        if (v && t0 <= T) { const h = v / max * (rowH - 5); g.fillRect(x(t0), y0 + rowH - 1 - h, bw, h); } });
      g.globalAlpha = 1;
    });
  });
  g.fillStyle = "#7d8696"; g.textAlign = "center";
  const step = S.end - S.start > 40 ? 10 : 5;
  for (let t = Math.ceil(S.start / step) * step; t <= S.end; t += step) g.fillText(`${t} s`, x(t), H - axisH / 2);
  g.textAlign = "left"; g.fillStyle = "#e8ebf0"; g.fillRect(x(T) - 1, top, 2, rowH * 9);
}

function render() {
  const p = (T - S.start) / (S.end - S.start) * 100;
  $("fill").style.width = `${p}%`; $("head").style.left = `calc(${p}% - 1px)`;
  $("track").setAttribute("aria-valuenow", T.toFixed(1));
  $("clock").innerHTML = `${T.toFixed(1)}<small>s</small>`;
  $("play").textContent = playing ? "Pause" : (T >= S.end ? "Replay" : "Play");
  $("fA").classList.toggle("show", S.attacks.some(a => T >= a.start && T <= a.end));
  $("fE").classList.toggle("show", S.estops.some(e => T >= e.start && T <= e.end));
  $("d0").innerHTML = panel(0); $("d1").innerHTML = panel(1);
  const tag = { d1: "D1", d2: "D2", both: "E-stop" };
  const items = seen().slice().reverse().map(e =>
    `<li><span class="num">${e[0].toFixed(2)} s</span><span class="tag ${e[1]}">${tag[e[1]]}</span><span>${e[2]}</span></li>`);
  $("log").innerHTML = items.join("") || `<li class="empty">Nothing yet. Press Play to start the replay.</li>`;
  draw();
}

function loop(now) {
  if (playing) { if (lastFrame !== null) advance(T + (now - lastFrame) / 1000 * speed); lastFrame = now; render(); }
  else lastFrame = null;
  requestAnimationFrame(loop);
}

function togglePlay() { if (T >= S.end) clearState(); playing = !playing; render(); }

DATA.forEach((s, i) => {
  const b = document.createElement("button"); b.dataset.id = s.id;
  b.innerHTML = `<kbd>${i + 1}</kbd>${s.title}`; b.onclick = () => choose(s); $("scen").appendChild(b);
});
[0.5, 1, 2, 4].forEach(v => {
  const b = document.createElement("button"); b.textContent = `${v}x`; b.classList.toggle("on", v === 1);
  b.onclick = () => { speed = v; document.querySelectorAll("#speeds button").forEach(x => x.classList.toggle("on", x === b)); };
  $("speeds").appendChild(b);
});
$("play").onclick = togglePlay;
$("track").onclick = e => { const r = $("track").getBoundingClientRect();
  seek(S.start + (e.clientX - r.left) / r.width * (S.end - S.start)); };
document.addEventListener("keydown", e => {
  if (e.target.tagName === "BUTTON" && (e.code === "Space" || e.code === "Enter")) return;
  if (e.code === "Space") { e.preventDefault(); togglePlay(); }
  else if (e.key === "r" || e.key === "R") choose(S);
  else if (e.key >= "1" && e.key <= String(DATA.length)) choose(DATA[+e.key - 1]);
  else if (e.code === "ArrowRight") seek(T + 1);
  else if (e.code === "ArrowLeft") seek(T - 1);
});
window.addEventListener("resize", render);
choose(DATA[0]);
requestAnimationFrame(loop);
</script>
</body>
</html>
'''


data = [build(*d) for d in DEMO]
html = TEMPLATE
html = html.replace("__DATA__", json.dumps(data, separators=(",", ":")))
OUT_FILE.write_text(html, encoding="utf-8")
print(f"Saved: {OUT_FILE}")
print("Open it by double-clicking the file in File Explorer (or right-click > Open with > your browser).")
