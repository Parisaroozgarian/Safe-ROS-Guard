# Step 2 - Design specification - SAFE-ROS Guard

## 2A. Threat model

### System and command path
Operator joystick -> /input_joy/cmd_vel -> velocity selector (assumption: a "twist mux",
inferred from topic names) -> /mobile_base_controller/cmd_vel -> base controller -> wheels.

- Data observation point: /mobile_base_controller/cmd_vel, the only velocity topic recorded.
  It supplies message timing and values for all experiments.
- Design (deployment) point: SAFE-ROS Guard is a command gate at the selector's INPUTS, in front
  of the controller. Reason: after the selector re-publishes, every message appears to come from
  the selector, so the original sender (needed by Detector 2) is lost downstream.
- In this project, sender labels and safety state are simulated by the harness.

### Assets (what we protect)
1. Motion availability: legitimate operators and navigation can move the robot when needed.
2. Stop authority (safety): a legitimate emergency stop always reaches the controller, immediately.
3. Command-stream integrity: only authorised nodes command the robot.
4. Evidence: a log of what the guard saw and decided, for incident response.

### Trust boundary and vulnerability
All nodes in the same ROS 2 (DDS) domain can discover each other and publish to any topic.
Without SROS2, publishers are NOT authenticated or authorised (Week 3: identity and access).
-> Any node on the robot's network can send velocity commands.

### Threat actor
- Access: a node on the robot's ROS 2 network (compromised process on the robot, or a device on
  the same network/domain). (assumption)
- Capabilities: create publishers; choose topic, message values and publish rate (e.g. 500 Hz).
- Cannot: modify the base controller, the guard, or touch the robot physically. (assumption)
- Goal: deny service - stop the robot from doing its job.

### Attack: zero-velocity command flood
The attacker publishes Twist messages with all fields = 0 ("stop") at high rate on /input_joy/cmd_vel.
They pass through the selector, so the controller receives a constant stream of stops and the
operator's commands are drowned out.
Observed in E1-2 (Step 1): flood from ~25 s to end of recording, ~320-491 commands/s, 93.59% zeros.

### Why this attack is hard to handle
The messages look "safe": a stop command never drives the robot into anything.
Legitimate emergency stops are also zero commands, and can also come in fast bursts.
-> A guard that blocks zero-velocity bursts blindly could block a REAL emergency stop.
-> A guard that always allows zero commands can never stop the flood.

### Impact (CIA + safety)
- Availability (primary): robot motion denied; operator loses control; mission halted.
- Integrity: unauthorised commands enter the control path.
- Confidentiality: not affected (out of scope).
- Safety: the flood itself stops the robot (low direct harm), but the DEFENCE can cause harm if it
  drops or delays a real stop. Requirement: the guard must fail safe.

### STRIDE view (Week 1)

| STRIDE | Applies? | How |
|---|---|---|
| Spoofing | Yes | Any node can pretend to be the joystick (no authentication) |
| Tampering | Yes | Attacker injects commands into the control stream |
| Repudiation | Yes | Bag/topic records no sender, so the attacker leaves no attribution |
| Information disclosure | No | Out of scope |
| Denial of service | Yes - main | Flood denies motion |
| Elevation of privilege | Yes | Any node gains command authority over the robot |

### Attack variants the guard must be tested against (feeds 2F)
1. Low-rate flood: below the rate threshold.
2. Compromised trusted publisher: flood sent from a node the guard trusts.
3. Flood shaped like an emergency-stop burst.
4. Missing or noisy safety context (trust/e-stop signals wrong or absent).

### Assumptions and out of scope
- Publisher identity: available to a real ROS 2 subscriber per message, but unauthenticated
  without SROS2, so it is a HINT, not proof. In this project it is simulated.
- Safety state (e-stop pressed, robot moving): simulated; not in the dataset.
- Out of scope: SROS2 deployment, DDS packet-level floods, physical attacks, Experiment 2
  (camera attack), machine learning, certified safety claims.

## 2B. Requirements (each one is tested in 2F)

| ID | Requirement | How it is measured |
|---|---|---|
| SR1 | Stop preservation (highest priority): a stop command from a trusted stop source while the e-stop is active is NEVER dropped or delayed by the guard. | Legitimate-stop preservation = 100%; added time-to-stop = 0 |
| SR2 | Fail safe: when the guard cannot decide (missing or contradictory context), it holds the robot stopped and alerts. It never forwards motion from a suspicious source. | Behaviour in "missing/noisy context" scenarios |
| SR3 | Detection: a flood is detected quickly after it starts. | Recall; detection latency (target: within 1 s of onset) |
| SR4 | Low false alarms on legitimate traffic, including e-stop bursts and normal driving. | False-positive rate on benign scenarios; target: no alert on E1-1 |
| SR5 | Restore availability: during a flood, legitimate operator commands still reach the robot where safe. | Share of legitimate commands forwarded during an attack |
| SR6 | Accountability: every decision is logged with its evidence (time, window count, sender, context, decision, alert level). | Event log is complete for every scenario |
| SR7 | Controlled recovery: quarantine is lifted only by a manual operator reset, never automatically. | Shown in the replay demo |

Priority when requirements conflict: SR1 > SR2 > SR3 > SR4 > SR5.

## 2C. Detector 1 - rate-and-window baseline (no context)

### Input
The stream of velocity commands: (arrival time, velocity values). Nothing else.

### Rule
- At every message arrival, count the messages in the TRAILING window of length W
  (the last W milliseconds, ending now).
- ALERT when count > T_W.
- CLEAR the alert only after the count has stayed <= T_W for a hold time H (hysteresis),
  so the alert does not flicker when the flood briefly dips (seen in Figure 1 around 25-30 s).

### Parameters
- Window sizes tested: W = 100, 250, 500, 1000 ms.
- Threshold: T_W = ceil(1.2 x the highest trailing-window count seen in BENIGN tuning traffic).
  The 1.2 margin adds 20% headroom so normal bursts do not trigger it.
- Hold time: H = 1 s.
- Controller command timeout (assumption): 0.5 s.
- Two tuning variants are tested: D1n (thresholds from normal driving only) and D1e (thresholds
  that also include legitimate e-stop and NAV bursts). This shows the rate-only dilemma: a
  threshold low enough to catch floods false-alarms on e-stops; one high enough to tolerate
  e-stops reacts later to floods.

### Response (what a rate-only guard can do)
It cannot tell senders apart, so while the alert is active it BLOCKS THE WHOLE TOPIC
(drops every command, from everyone).

### Expected weakness (the hypothesis this project tests)
- Blocking the topic also drops legitimate stops and operator commands.
- The controller then stops the robot only after its command timeout
  -> a DELAYED stop, violating SR1.
- A legitimate e-stop burst can itself exceed T_W -> a false alarm (SR4).
- A flood slower than T_W per window is never detected (evasion).

### Step 1 evidence behind these choices
- Single gaps cannot separate normal from flood (normal median gap 4.8 ms vs flood ~2 ms),
  so the detector counts messages per window.
- 100 ms windows: normal max 24 vs flood up to 96, with dips to 0 -> fast but unstable.
- 1 s windows: normal max 78 vs flood 320-491 -> clear separation but slower.
- Step 1 used FIXED windows; the detector uses TRAILING windows, so exact thresholds will
  be recomputed in code.
  ## 2D. Detector 2 - context-aware detector

### Inputs (per message)
- Arrival time and velocity values (same as Detector 1).
- Message kind: STOP (all six values = 0) or MOTION (anything else).
- Sender role, from an allowlist (simulated):
  - ESTOP: the emergency-stop node (trusted stop source)
  - TELEOP: the operator joystick (trusted)
  - NAV: autonomous navigation (trusted)
  - UNKNOWN: any sender not on the allowlist
- Safety state (simulated): estop_active = true / false / MISSING.

### Per-sender rate tracking
Each sender has its own trailing-window count (same window W as Detector 1).
- Trusted senders: threshold T_s = ceil(1.2 x that sender's highest benign count).
- UNKNOWN senders: threshold = Detector 1's T_W, PLUS a persistence limit P = 2 s
  (an unknown sender active for longer than P is treated as an attack even at a low rate).

### Decision rules (checked in order - the first rule that matches decides)

| # | Condition | Action | Alert | Requirement |
|---|---|---|---|---|
| R1 | Context MISSING or stale (no sender info or no safety state) | FAIL-SAFE MODE: forward STOP, drop MOTION | CRITICAL if topic rate > T_W, else WARNING | SR2, SR1 |
| R2 | estop_active = true | Forward every STOP; drop every MOTION (safety interlock) | INFO | SR1 |
| R3 | Sender is quarantined | Drop | INFO (logged) | SR7 |
| R4 | Sender = ESTOP and kind = STOP | ALWAYS forward, never rate-limited | WARNING only if its rate > T_s for longer than P | SR1 |
| R5 | Sender = UNKNOWN and (rate > T_W or active > P) | Quarantine the sender; drop | CRITICAL | SR3, SR5 |
| R6 | Sender = UNKNOWN (below both limits) | Forward STOP (fail safe); drop MOTION | WARNING | SR2 |
| R7 | Trusted sender (TELEOP/NAV) with rate > T_s | "Compromised trusted publisher suspected": forward its STOP, drop its MOTION, do NOT quarantine | CRITICAL | SR1 > SR5 |
| R8 | Anything else | Forward | none | SR5 |

### Why each rule is there
- R1: without context, the guard cannot tell attack from emergency, so it chooses the state that
  is always safe: robot stopped, stops still delivered.
- R2: while the e-stop is pressed, nothing may move the robot, and no stop may be blocked.
- R4: a stop from the e-stop node is never blocked by a rate rule. This is the main difference
  from Detector 1, which blocks the whole topic.
- R5: an unknown sender flooding (or persisting) is quarantined, so ONLY the attacker is cut off
  and the operator's commands keep flowing (availability restored).
- R6: a single stop from an unknown sender might be legitimate, so it is honoured, but flagged.
- R7: identity is only a hint (no SROS2). A trusted sender behaving like a flood may be
  compromised OR legitimate, so the guard alerts and blocks motion but keeps delivering its
  stops. It does not cut it off automatically.

### Hypothesis: expected Detector 1 vs Detector 2 behaviour (tested in 2F)

| Scenario | Detector 1 (rate only) | Detector 2 (context-aware) |
|---|---|---|
| Recorded 500 Hz flood from unknown sender | Detects; blocks everything (operator cut off too) | Detects; quarantines only the attacker; operator keeps control |
| Legitimate e-stop burst | Likely false alarm; blocks the topic -> stop delayed by timeout | No false alarm; stops forwarded immediately |
| Low-rate flood (below T_W) | Missed | Caught by persistence P after ~2 s |
| Compromised trusted publisher | Detects by rate; blocks everything | Detects; blocks motion only; robot held safe, NOT recovered automatically |
| Flood spoofing the ESTOP identity | Detects by rate; blocks everything | Stops forwarded (robot held stopped = safe), WARNING only -> DoS succeeds |
| Missing / noisy context | Not affected (uses no context) | Falls back to fail-safe mode; advantage shrinks as noise grows |

The last three rows are expected LIMITATIONS of Detector 2. They are reported, not hidden.
## 2E. Response policy and event log (Week 11)

Defaults chosen for Detector 2: persistence P = 2 s; R6 = honour unknown low-rate stops and warn.

### Alert levels
| Level | Meaning | Example |
|---|---|---|
| INFO | Normal decision, logged for the record | Stop forwarded during e-stop (R2) |
| WARNING | Suspicious, no containment yet | Unknown sender below limits (R6); context lost but no flood (R1) |
| CRITICAL | Attack or unsafe condition; containment action taken | Unknown sender quarantined (R5); trusted sender flooding (R7) |

### Actions
| Action | Effect | Used by |
|---|---|---|
| FORWARD | Message passes to the controller | D1, D2 |
| DROP | Message is discarded (and logged) | D1, D2 |
| BLOCK_TOPIC | Drop ALL messages while the alert is active | D1 only |
| QUARANTINE(sender) | Drop all future messages from this sender until manual reset | D2 only |
| FAIL_SAFE | Forward STOP, drop MOTION (robot held stopped) | D2 only |

### Incident-response mapping
| IR phase | SAFE-ROS Guard |
|---|---|
| Detection and analysis | Rate rules + context rules raise WARNING/CRITICAL alerts |
| Containment | QUARANTINE (attacker only) or FAIL_SAFE (when unsure) |
| Eradication | Out of scope: removing the attacker node is the operator's job |
| Recovery | Manual operator reset lifts a quarantine (SR7); the reset is logged |
| Lessons learned / evidence | Event log below |

### Event log (one JSON line per message, per detector, per scenario)
Fields: t_s, scenario, detector, sender, kind (STOP/MOTION), window_count, threshold,
estop_state, rule_id, action, alert_level, note.
Example (illustrative only):
{"t_s": 25.103, "scenario": "S1", "detector": "D2", "sender": "UNKNOWN_1", "kind": "STOP",
 "window_count": 61, "threshold": 30, "estop_state": false, "rule_id": "R5",
 "action": "QUARANTINE", "alert_level": "CRITICAL", "note": "unknown sender flooding"}

Ground-truth labels (attack / legitimate) are NOT written into the detector's input or log.
They are kept in a separate file and only joined during evaluation, so the detectors cannot "cheat".