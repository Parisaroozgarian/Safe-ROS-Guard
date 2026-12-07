# Step 5 results - SAFE-ROS Guard (real data, evaluation split)

## Main results (from results/summary_main.csv)
| Detector | Recall | S1 latency | False alarms | E-stops forwarded (S8) | Operator availability during attack |
|---|---|---|---|---|---|
| D1n (rate, normal tuning) | 57-71% | 5.9-102 ms | 0-7.4% | 0% | ~40% (S1: 5.7%) |
| D1e (rate, e-stop tuning) | 57% | 9.6-654 ms | 0% | 0% | ~41-45% (S1: 10.8%) |
| D2 (context-aware), W>=250 ms | 100% | 2.0 ms | 0% | 100% | ~81% (S1: 100%) |
Time-to-stop = 0 ms for all detectors (0.5 s controller timeout).

## Findings

1. D2 achieved 100% attack-detection recall at window sizes of 250 ms or longer and generated its first warning approximately 2 ms after the recorded flood began.

2. Detection latency represents the time to the first warning or critical alert, rather than successful attack containment.

3. D1n produced false alarms during legitimate traffic, while D1e reduced false alarms at the cost of detection sensitivity and latency.

4. In scenario S8, D2 forwarded all 200 legitimate emergency-stop commands, whereas both rate-only configurations forwarded none.

5. Modelled time-to-stop was 0 ms for all configurations because of the assumed controller timeout and the robot's stopped state. The experiment does not establish physical robot safety.

6. Unreliable context increased false alarms and reduced operator availability. Legitimate emergency-stop delivery remained at 100% in the tested context-noise scenarios.

## Limitations

- Sender identities and emergency-stop states were simulated.
- The evaluation relied on one robotic system and one recorded flooding attack.
- Context-noise experiments used a simplified error model and three random seeds.
- The 0.5-second controller timeout was an experimental assumption.
- Some legitimate operator stop commands may have been labelled as attack traffic.
- Post-attack recovery could not be evaluated because the recording ended during the flood.
- The prototype was evaluated offline rather than deployed on a physical robot.

## Recommended Configuration

D2 with W = 1000 ms is the recommended configuration based on the experimental results:

- Attack-detection recall: 100%
- False-positive rate: 0%
- Initial warning latency for S1: 2 ms
- Legitimate emergency-stop delivery: 100%
- Operator availability during attacks: 81.1%

This recommendation applies to the evaluated scenarios and assumes reliable contextual information.

## Per-Attack Clarifications

- **S4:** For the 10 Hz flood at W = 1000 ms, D2 generated an initial warning after approximately 0.25 ms and quarantined the unknown sender after 2100.25 ms.
- **S5:** When the attacker impersonated TELEOP, D2 relied on rate-based detection.
- **S6:** A spoofed ESTOP identity exploited the trusted-stop exception. D2 generated a warning at W = 1000 ms but did not contain the availability attack.
- **S8:** D2 generated its first warning approximately 2 ms after flood onset and quarantined the attacker approximately 139 ms after onset.

## Future Work

- Integrate authenticated publisher identities and real emergency-stop signals.
- Evaluate additional robotic systems and attack recordings.
- Investigate persistence rules that tolerate brief interruptions.
- Evaluate recovery using recordings that include post-attack activity.
- Integrate SROS2 to reduce unauthorized publisher impersonation.

## Demo (08_replay_demo.py, S8, D1n_W100 vs D2_W1000)
- Legitimate e-stop forwarded: D1 0/200, D2 200/200.
- Operator motion forwarded: D1 43/312, D2 234/312 (78 dropped by the e-stop interlock, rule R2).
- Attacker forwarded: D1 20/6073, D2 854/6073 = 108 before quarantine (R6 fail-safe) + 746 during
  the e-stop (R2 forwards every stop while pressed).
- D1 blocks the topic at 25.104 s; D2 quarantines UNKNOWN_1 at 25.237 s.