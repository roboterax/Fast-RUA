# Preemptible 150 ms Micro-Step Execution & Full-Duplex Voice Integration

By default, `ArmServer.op_goto` executes an entire trapezoidal trajectory plus settling (`2–6 s`, `40–120` physics steps at `20 Hz`) inside a single blocking RPC. While well suited for turn-based benchmark throughput, monolithic motion calls prevent real-time spoken barge-in, mid-air target corrections, or sub-150 ms safety stops.

## Streaming Micro-Step Protocol (`ArmServer`)

`rua_harness.benches.armserver.ArmServer` provides three backward-compatible operations alongside `op_goto` (which remains unchanged):

| Operation | Description |
| --- | --- |
| `goto_begin(pose, grip=None, speed=None)` | Validates IK reachability & elbow clearance once and initializes a continuous `hand_path` trajectory on the server. |
| `goto_step(max_steps=3)` | Advances the active trajectory by `3` control steps (`150 ms` at `20 Hz`) with full velocity/acceleration feedforward and **zero intermediate rest-to-rest or settle overhead**. Settles once when the final slice completes (`done=True`). |
| `goto_brake(retreat_z_m=0.0)` | Reads instantaneous end-effector velocity `self.robot.velocity()` and executes a `<= 3`-step (`<= 150 ms`) C2 minimum-jerk deceleration-to-rest while **preserving `self.robot.grip_goal`** (preventing held objects from dropping), with an optional vertical Z retreat out of contact zones. |

## Quick Start & Verification

### 1. Run Pure-CPU Streaming Parity & Braking Unit Tests

```bash
pytest -v harness/tests/test_armserver_streaming.py
```

[`test_armserver_streaming.py`](../../harness/tests/test_armserver_streaming.py) verifies bit-for-bit numerical parity (`atol=1e-12` on final TCP pose, identical `steps` and `settle` counts) between `op_goto` and `goto_begin` + `N * goto_step(max_steps=3)`, `<= 3`-step C2 deceleration, `grip_goal` lock preservation, and vertical Z retreat.

### 2. Run Standalone Preemptible LIBERO Demo

```bash
python examples/duplex_voice/interactive_preempt_demo.py \
  --task libero_spatial_swap_t0 \
  --libero-python /path/to/envs/bench-libero/bin/python \
  --libero-env /path/to/libero_data/env.sh
```

### 3. Attach an Asynchronous Full-Duplex Voice Frontend (`AmphionLive-1.0`)

Wrap any live `ArmHost` (`LiberoHost`, `CasaHost`, etc.) with [`install_preemptible_goto`](./preemptible_arm_client.py):

```python
from examples.duplex_voice.preemptible_arm_client import install_preemptible_goto

# Poll an atomic cancellation token set by an 80 ms full-duplex voice thread:
install_preemptible_goto(
    session.host,
    should_preempt=lambda: voice_token.reason if voice_token.is_cancelled else None,
    prefix_steps=3,           # 150 ms micro-step commitment @ 20 Hz
    contact_retreat_z_m=0.05, # +5 cm safe Z retreat on mid-contact hot-patch
)
```

When `should_preempt()` fires mid-motion:
1. `goto_brake` brings the arm to a C2 minimum-jerk stop within `<= 3` physics steps while locking `grip_goal`;
2. `install_preemptible_goto` raises `rua_harness.kernel.host.Stop("PREEMPTED:...")`, cleanly halting the active Python cell without restarting the persistent worker (`kernel.stopped = False` resets the host flag for the next turn);
3. The episode loop captures fresh wrist/agentview observations at the mid-air hover pose and sends the updated instruction to `Fast-RUA-27B-RL` (`+ DFlash2`) for residual-pose replanning.

## Verified Closed-Loop Benchmark (`LIBERO-PRO` on `2 × RTX PRO 5000 72GB`)

Multi-episode closed-loop evaluation (`N=10` full backchannel + mid-air `HOT_PATCH` episodes across `libero_spatial_swap_t0..t4` × 2 seeds, plus `N=5` mid-carry `HARD_ABORT` trials) pairing `Fast-RUA-27B-RL` + `Qwen3.8-27B-DFlash2` (`vLLM 0.28.0`, `SPEC_METHOD=dflash`) + `SAM3` with a live `80 ms` `AmphionLive-1.0-9B` + `Nemotron-3.5-ASR-Streaming-0.6B` WebSocket voice frontend:

| Metric (Stage-Decomposed) | Measured Value |
| --- | --- |
| **Step-Budget Overhead vs. Monolithic `op_goto`** | **`0%`** (exact step & pose parity when un-preempted; zero intermediate settle steps) |
| **`HOT_PATCH` Controller Detect -> Physical C2 Brake (`N=10`)** | **`27.5 ms` mean / `25.5 ms` p50 / `35.0 ms` p95** (`<= 3` physics steps) |
| **`HARD_ABORT` Controller Detect -> Physical C2 Brake (`N=5`)** | **`24.3 ms` p50 / `61.2 ms` mean / `120.8 ms` p95** |
| **`HARD_ABORT` Acoustic Speech Onset -> Physical Brake (`N=5`)** | **`994.6 ms` p50 / `1,063.7 ms` mean** (`741.8 ms` min, streaming partial-ASR reflex) |
| **Mid-Carry Held-Object Retention on `HARD_ABORT`** | **`100.0%` (`4 / 4` grasped trials preserved `holding = True`, 0 object drops)** |
| **Overlapping Backchannel False Brake Rate (`FBR`, `N=10`)** | **`0.0%` (`0 / 10`)** |
| **Post-EOS `Fast-RUA-27B-RL + DFlash2` Replan Turn (`N=10`)** | **`2,172.8 ms` mean / `2,214.3 ms` p50** (`1,974.8 ms` normal turn median) |
| **Post-Detour Task Completion (`220`-step unmodified cap)** | **`100.0%` (`4 / 4`)** on tabletop swap (`t0, t2`); **`40.0%` (`4 / 10`)** across `t0..t4` after ~31-step detour |
