"""
01_list_topics.py
SAFE-ROS Guard - Step 1D: open each Experiment 1 bag and list what is inside.
This script only READS the raw data. 
"""

from pathlib import Path

from rosbags.highlevel import AnyReader
from rosbags.typesys import Stores, get_typestore


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
BAG_NAMES = ["E1-1", "E1-2"]

# Message definitions for ROS 2 Humble 
typestore = get_typestore(Stores.ROS2_HUMBLE)

for bag_name in BAG_NAMES:
    bag_path = RAW_DIR / bag_name
    print("=" * 80)
    print(f"Bag: {bag_name}")
    print(f"Path: {bag_path}")

    with AnyReader([bag_path], default_typestore=typestore) as reader:
        duration_s = (reader.end_time - reader.start_time) / 1e9
        print(f"Duration: {duration_s:.2f} seconds")
        print(f"Total messages: {reader.message_count}")
        print()
        print(f"{'Topic':<35} {'Message type':<40} {'Count':>8}")
        print("-" * 85)
        for conn in reader.connections:
            print(f"{conn.topic:<35} {conn.msgtype:<40} {conn.msgcount:>8}")

print("=" * 80)
print("Done.")