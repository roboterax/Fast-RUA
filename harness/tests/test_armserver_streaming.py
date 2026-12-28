"""Unit tests for ArmServer streaming micro-step motion (goto_begin / goto_step / goto_brake)."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_SRC = REPO_ROOT / "harness" / "src"
for p in (str(HARNESS_SRC), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from rua_harness.benches import arm as A  # noqa: E402
from rua_harness.benches.armserver import ArmServer, Refused  # noqa: E402


class _KinematicSim:
    """Deterministic critically-damped 20 Hz task-space plant for pure-CPU ArmServer tests."""

    def __init__(self) -> None:
        self.steps = 0
        self.over = False
        self.link0_id = 0
        self.site_id = 0
        self.arm_dof = np.arange(7)
        self.arm_limits = np.tile(np.array([-2.8, 2.8]), (7, 1))
        self._joints = np.zeros(7, dtype=float)
        self._site = np.eye(4, dtype=float)
        self._site[:3, 3] = [0.35, 0.0, 0.25]
        self._vel = np.zeros(3, dtype=float)
        self._ang_vel = np.zeros(3, dtype=float)
        self._finger_w = 0.08
        self.data = SimpleNamespace(
            xmat=np.eye(3, dtype=float).reshape(1, 9),
            ctrl=np.zeros(7, dtype=float),
            qvel=np.zeros(7, dtype=float),
        )

    def link0(self) -> np.ndarray:
        return np.eye(4, dtype=float)

    def shoulder(self) -> np.ndarray:
        return np.array([0.0, 0.0, 0.33], dtype=float)

    def site_pose(self) -> np.ndarray:
        return self._site.copy()

    def tcp(self) -> np.ndarray:
        t = self._site.copy()
        t[:3, :3] = t[:3, :3] @ A.PANDA_SITE_TO_TOOL
        return t

    def arm_joints(self) -> np.ndarray:
        return self._joints.copy()

    def finger_width(self) -> float:
        return self._finger_w

    def finger_speed(self) -> float:
        return 0.0

    def proprio(self) -> dict:
        return {"step": self.steps, "tcp": self.tcp().tolist()}

    def status(self) -> dict:
        return {"step": self.steps, "horizon": 220, "success": False, "over": self.over}


class _KinematicElbow:
    straight = math.radians(170.0)
    shoulder = np.array([0.0, 0.0, 0.33], dtype=float)

    def room(self, site: np.ndarray) -> float:
        dist = float(np.linalg.norm(site[:3, 3] - self.shoulder))
        return max(math.radians(20.0), math.radians(105.0) - 0.9 * dist)

    def margin(self, bend: float) -> float:
        return 0.45 * (1.0 - math.cos(max(0.0, bend)))


class _KinematicArm(A.Arm):
    """Subclass of real ``rua_harness.benches.arm.Arm`` backed by ``_KinematicSim`` (no MuJoCo needed)."""

    def __init__(self, sim: _KinematicSim) -> None:
        self.sim = sim
        self.log = lambda row: None
        self.osc = SimpleNamespace(
            name="OSC_POSE",
            input_type="delta",
            kp=np.full(6, 150.0),
            kd=np.full(6, 24.5),
            input_min=np.full(6, -1.0),
            input_max=np.full(6, 1.0),
            output_min=np.array([-0.05, -0.05, -0.05, -0.5, -0.5, -0.5]),
            output_max=np.array([0.05, 0.05, 0.05, 0.5, 0.5, 0.5]),
            origin_ori=np.eye(3),
        )
        self.gripper_model = SimpleNamespace(current_action=np.array([-1.0]))
        self.scale = np.abs(self.osc.output_max - self.osc.output_min) / np.abs(self.osc.input_max - self.osc.input_min)
        self.out_mid = (self.osc.output_max + self.osc.output_min) / 2.0
        self.in_mid = (self.osc.input_max + self.osc.input_min) / 2.0
        self.integral = np.zeros(6)
        self.elbow = _KinematicElbow()
        self.motors = np.arange(7)
        self.torque_max = np.full(7, 87.0)
        self.gave_way = 0
        self.gave_way_stretched = 0
        self.gave_way_back = False
        self.gave_way_m = 0.0
        self.came_from = sim.arm_joints()
        self.last_give_way = (False, 0.0)
        _, site = self.site_now()
        self.hold = site
        self.start_site = site.copy()
        self.grip_goal = self.level()
        self.history = []

    def velocity(self) -> tuple[np.ndarray, np.ndarray]:
        return self.sim._vel.copy(), self.sim._ang_vel.copy()

    def bend(self) -> float:
        return self.elbow.room(self.sim._site)

    def action(self, arm6: np.ndarray, grip: float, **extra) -> np.ndarray:
        return np.append(arm6, grip)

    def step(self, arm6: np.ndarray, **extra) -> bool:
        # Integrate 25 substeps (500 Hz, matching robosuite control_freq=20 / sim_timestep=0.002)
        delta = (np.asarray(arm6, float) - self.in_mid) * self.scale + self.out_mid
        target_pos = self.sim._site[:3, 3] + delta[:3]
        target_rot = A.rotation(delta[3:]) @ self.sim._site[:3, :3]
        kp, kd = 150.0, 24.5
        dt_sub = A.DT / 25.0
        for _ in range(25):
            pos_err = target_pos - self.sim._site[:3, 3]
            acc = kp * pos_err - kd * self.sim._vel
            self.sim._vel = self.sim._vel + acc * dt_sub
            self.sim._site[:3, 3] = self.sim._site[:3, 3] + self.sim._vel * dt_sub

            rot_err = A.rotvec(target_rot @ self.sim._site[:3, :3].T)
            ang_acc = kp * rot_err - kd * self.sim._ang_vel
            self.sim._ang_vel = self.sim._ang_vel + ang_acc * dt_sub
            self.sim._site[:3, :3] = A.rotation(self.sim._ang_vel * dt_sub) @ self.sim._site[:3, :3]

        g_sign = self._grip_sign()
        cur_lvl = float(self.gripper_model.current_action[0])
        new_lvl = float(np.clip(cur_lvl + g_sign * A.GRIP_STEP, -1.0, 1.0))
        self.gripper_model.current_action[0] = new_lvl
        self.sim._finger_w = 0.04 * (1.0 - new_lvl)
        self.sim.steps += 1
        self._record()
        return not self.sim.over


class _TestableArmServer(ArmServer):
    def __init__(self) -> None:
        super().__init__()
        self.sim = _KinematicSim()
        self.robot = _KinematicArm(self.sim)
        self.home_joints = self.sim.arm_joints()
        self._home_pose = self.sim.tcp()

    def home_goal(self) -> np.ndarray:
        return self._home_pose.copy()

    def _check(self, tool_pose: np.ndarray) -> dict:
        if tool_pose.shape != (4, 4) or not np.all(np.isfinite(tool_pose)):
            raise Refused("a pose is a finite 4x4 matrix")
        p = tool_pose[:3, 3]
        dist = float(np.linalg.norm(p - self.sim.shoulder()))
        if p[2] < self.floor_z or dist > A.REACH_M:
            return {"ok": False, "distance": dist, "floor": p[2] < self.floor_z, "why": "out of reach"}
        bend = self.robot.elbow.room(self._link0_goal(tool_pose))
        return {"ok": bend >= self.elbow_room, "distance": dist, "floor": False, "elbow_deg": math.degrees(bend)}


def test_streaming_goto_matches_monolithic_op_goto_bit_for_bit() -> None:
    """When un-preempted, goto_begin + N*goto_step(3) must match monolithic op_goto identically."""
    srv_mono = _TestableArmServer()
    srv_stream = _TestableArmServer()

    goal = srv_mono.sim.tcp()
    goal[:3, 3] = [0.52, -0.18, 0.16]

    mono_out = srv_mono.handle("goto", {"pose": goal, "speed": 0.22})["result"]

    begin_out = srv_stream.handle("goto_begin", {"pose": goal, "speed": 0.22})["result"]
    assert begin_out["started"] is True
    assert begin_out["planned"] == mono_out["planned"]

    slices = 0
    while True:
        step_out = srv_stream.handle("goto_step", {"max_steps": 3})["result"]
        slices += 1
        if step_out["done"]:
            break

    assert slices >= 3
    assert step_out["reached"] == mono_out["reached"] is True
    assert step_out["steps"] == mono_out["steps"]
    assert step_out["settle"] == mono_out["settle"]
    np.testing.assert_allclose(srv_stream.sim.tcp(), srv_mono.sim.tcp(), atol=1e-12)


def test_goto_step_refused_without_active_plan() -> None:
    srv = _TestableArmServer()
    with pytest.raises(Refused, match="goto_begin first"):
        srv.handle("goto_step", {"max_steps": 3})


def test_goto_brake_decelerates_within_3_steps_and_preserves_locked_gripper() -> None:
    srv = _TestableArmServer()
    # Close gripper around an object (grip_goal = +1.0)
    srv.handle("gripper", {"opening": 0.0})
    assert srv.robot.grip_goal == pytest.approx(1.0)

    goal = srv.sim.tcp()
    goal[:3, 3] = [0.58, 0.24, 0.20]
    srv.handle("goto_begin", {"pose": goal, "speed": 0.25})
    # Advance 2 micro-step slices so arm builds mid-flight velocity
    srv.handle("goto_step", {"max_steps": 3})
    srv.handle("goto_step", {"max_steps": 3})
    speed_before = float(np.linalg.norm(srv.robot.velocity()[0]))
    assert speed_before > 0.05

    # Emergency C2 brake mid-carry + optional 4 cm vertical Z retreat
    brake_res = srv.handle("goto_brake", {"retreat_z_m": 0.0})["result"]
    assert brake_res["braked"] is True
    assert 1 <= brake_res["brake_steps"] <= 3
    speed_after = float(np.linalg.norm(srv.robot.velocity()[0]))
    assert speed_after < speed_before
    # Gripper goal MUST remain locked closed (+1.0) so held objects never drop!
    assert srv.robot.grip_goal == pytest.approx(1.0)
    # Streaming plan cleared after brake
    with pytest.raises(Refused):
        srv.handle("goto_step", {"max_steps": 3})


def test_goto_brake_with_vertical_retreat_lifts_hand_safely() -> None:
    srv = _TestableArmServer()
    goal = srv.sim.tcp()
    goal[:3, 3] = [0.50, 0.12, 0.12]
    srv.handle("goto_begin", {"pose": goal, "speed": 0.20})
    srv.handle("goto_step", {"max_steps": 3})
    z_before = float(srv.sim.tcp()[2, 3])

    res = srv.handle("goto_brake", {"retreat_z_m": 0.05})["result"]
    assert res["braked"] is True and res["retreated"] is True
    assert float(srv.sim.tcp()[2, 3]) > z_before + 0.035
