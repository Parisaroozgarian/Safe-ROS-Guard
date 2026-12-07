# Step 1 findings - SAFE-ROS Guard

## Facts (from results/data_facts.csv and plots/)
- Velocity topic recorded: /mobile_base_controller/cmd_vel (geometry_msgs/msg/Twist).
  /input_joy/cmd_vel is NOT in the bags; the attack is observed downstream.
- E1-1: 1501 commands over 75.6 s; 16.12% all-zero.
- E1-2: 6630 commands over 40.2 s; 93.59% all-zero.
- Flood starts ~25 s and lasts until the recording ends (40.16 s); no recovery period recorded.
- A ~3.35 s silence (0 commands) occurs just before the flood starts.
- Busiest 1 s window: normal 78, flood 491. Full flood seconds ~320-491.
- Busiest 100 ms window: normal 24, flood 96 (bunching inflates short windows).
- Normal median gap 4.8 ms; 6.73% of normal gaps < 1 ms.

## Analysis and Design Rationale

- **Why zero velocity alone is not a reliable attack indicator:** Approximately 16% of normal commands are already all-zero. Treating every stop command as malicious would therefore create false alarms and could interfere with legitimate safety operations.

- **Why I use message counts instead of individual message gaps:** Normal and attack traffic have overlapping inter-message intervals. Counting messages within a time window provides a more useful indication of sustained abnormal activity.

- **Window-size trade-off:** Short windows can detect sudden traffic increases quickly but are more sensitive to legitimate bursts and temporary fluctuations. Longer windows provide more stable observations but may increase detection latency.

- **Dataset limitations:** The dataset contains one normal recording and one recorded flooding attack. Publisher identities and emergency-stop states are unavailable and must be simulated. The attacked input topic is not recorded, and the recording ends before post-attack recovery can be observed.