"""
02_extract_cmd_vel.py
SAFE-ROS Guard - Step 1E: extract every velocity command from each bag into a CSV file.
Reads data/raw and writes data/processed/<bag>_cmd_vel.csv
"""

from pathlib import Path

import pandas as pd
from rosbags.highlevel import AnyReader
from rosbags.typesys import Stores, get_typestore

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
BAG_NAMES = ["E1-1", "E1-2"]
TOPIC = "/mobile_base_controller/cmd_vel"   # the velocity topic found in Step 1D

typestore = get_typestore(Stores.ROS2_HUMBLE)
OUT_DIR.mkdir(parents=True, exist_ok=True)

for bag_name in BAG_NAMES:
    bag_path = RAW_DIR / bag_name
    rows = []

    with AnyReader([bag_path], default_typestore=typestore) as reader:
        connections = [c for c in reader.connections if c.topic == TOPIC]
        if not connections:
            raise SystemExit(f"Topic {TOPIC} not found in {bag_name}")

        bag_start_ns = reader.start_time

        for conn, timestamp_ns, rawdata in reader.messages(connections=connections):
            msg = reader.deserialize(rawdata, conn.msgtype)
            rows.append({
                "t_ns": timestamp_ns,
                "t_s": (timestamp_ns - bag_start_ns) / 1e9,
                "linear_x": msg.linear.x,
                "linear_y": msg.linear.y,
                "linear_z": msg.linear.z,
                "angular_x": msg.angular.x,
                "angular_y": msg.angular.y,
                "angular_z": msg.angular.z,
            })

    df = pd.DataFrame(rows)
    velocity_cols = ["linear_x", "linear_y", "linear_z", "angular_x", "angular_y", "angular_z"]
    df["is_zero"] = (df[velocity_cols] == 0.0).all(axis=1)

    out_file = OUT_DIR / f"{bag_name}_cmd_vel.csv"
    df.to_csv(out_file, index=False)

    print("=" * 60)
    print(f"Bag: {bag_name}")
    print(f"Messages extracted: {len(df)}")
    print(f"First command at: {df['t_s'].iloc[0]:.3f} s  |  Last command at: {df['t_s'].iloc[-1]:.3f} s")
    print(f"All-zero commands: {df['is_zero'].sum()}")
    print(f"Saved to: {out_file}")
    print()
    print("First 5 rows:")
    print(df[["t_s", "linear_x", "angular_z", "is_zero"]].head().to_string(index=False))

print("=" * 60)
print("Done.")