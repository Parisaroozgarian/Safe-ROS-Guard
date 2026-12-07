# SAFE-ROS Guard

CB8105 — Fundamentals of Security Technologies | Track 1: Technical Implementation
Toronto Metropolitan University, Fall 2026

## Overview
SAFE-ROS Guard is an offline Python prototype that compares rate-only detection (D1n and D1e) with context-aware detection (D2) of zero-velocity command flooding. It uses recorded ROS 2 traffic and simulated sender roles and emergency-stop states. It does not control a physical robot. Detection latency refers to the first warning or critical alert, not necessarily successful containment.

## Project layout
- `data/raw/E1-1/` and `data/raw/E1-2/`: local paths for the original ROS bags, each containing its own `metadata.yaml` and `.db3` file.
- `data/processed/`: extracted velocity commands and 100 ms window counts.
- `data/scenarios/`: scenario inputs, ground-truth labels, metadata and index.
- `scripts/`: nine Python scripts for processing, detection, evaluation and replay.
- `results/`: thresholds, metrics, summaries, decisions and event logs.
- `plots/`: figures and self-contained HTML demonstration.
- `notes/`: dataset citation and development notes.
- `requirements.txt`: Python package versions.

## Dataset
D. Sobrín Hidalgo (2025), *Simulated attacks Rosbags against mobile robot in ROS 2*, version 1, Zenodo, https://doi.org/10.5281/zenodo.17649537 (CC BY 4.0). Experiment_1.zip; published MD5: `e8adc1796821264f39580f6aa97c6388`.
The two bags are E1-1 (normal) and E1-2 (flood). The observed topic is `/mobile_base_controller/cmd_vel`. See `notes/dataset_citation.md` for details.

## Setup (Windows PowerShell)
The original environment used Python 3.12.10. From the extracted project root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

ROS 2 installation is not required for this offline analysis. To run the raw-data extraction steps from a fresh clone, extract `Experiment_1.zip` from the cited Zenodo dataset and place the `E1-1` and `E1-2` directories under `data/raw/`. Keep each bag's original filenames and metadata together. The repository includes the processed data and the self-contained HTML demo.

## Reproduce the results
Run the following commands in order from the project root. They regenerate outputs and may overwrite existing generated files; use a separate copy if preserving the submitted evidence.

```powershell
.\.venv\Scripts\python.exe scripts/01_list_topics.py
.\.venv\Scripts\python.exe scripts/02_extract_cmd_vel.py
.\.venv\Scripts\python.exe scripts/03_compute_stats.py
.\.venv\Scripts\python.exe scripts/04_make_plots.py
.\.venv\Scripts\python.exe scripts/05_build_scenarios.py
.\.venv\Scripts\python.exe scripts/06_run_detectors.py
.\.venv\Scripts\python.exe scripts/07_evaluate.py
```

The main evaluation outputs are `results/summary_main.csv`, `results/summary_noise.csv`, `results/metrics_by_scenario.csv` and `results/thresholds.csv`. Scenario ground truth is separate from detector inputs. The evaluation includes 74 scenario instances across tuning and evaluation splits, and four detection window sizes.

## Demonstration
With the generated scenario and decision files available:

```powershell
.\.venv\Scripts\python.exe scripts/08_replay_demo.py
.\.venv\Scripts\python.exe scripts/09_build_visual_demo.py
Start-Process .\plots\safe_ros_guard_demo.html
```

The terminal defaults to S8 and may prompt for a manual reset at the end of the replay. The HTML file can also be opened directly without Python or internet access. The default S8 demonstration compares D1n at 100 ms and D2 at 1000 ms; the report's main results provide matched-window comparisons. The replay illustrates previously recorded decisions, not live robot operation.

## Limitations
Sender identities and emergency-stop states are simulated. The dataset covers one robotic system and one recorded flood. Publisher identities are not cryptographically authenticated in the prototype, and the controller timeout is a modelling assumption. See the technical report for the evaluation methodology, results and limitations.
