"""Preemptible 150 ms Micro-Step Client Example for Fast-RUA ``ArmServer``.

Demonstrates how to drive ``ArmServer``'s streaming micro-step operations
(``goto_begin`` -> ``goto_step(max_steps=3)`` -> ``goto_brake``) so any asynchronous
voice frontend (such as AmphionLive-1.0) or safety monitor can smoothly brake or
reroute a running ``robot.goto(...)`` motion within 150 ms without losing held objects.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import numpy as np


def install_preemptible_goto(
    arm_host: Any,
    should_preempt: Callable[[], str | None],
    *,
    prefix_steps: int = 3,
    contact_retreat_z_m: float = 0.0,
) -> None:
    """Wrap ``arm_host._goto`` in-place with 150 ms (3-step @ 20 Hz) streaming micro-step checks.

    Parameters
    ----------
    arm_host:
        A live :class:`rua_harness.benches.armhost.ArmHost` instance (LIBERO, RoboCasa, etc.).
    should_preempt:
        Zero-arg callback polled every ``prefix_steps`` (150 ms). Return ``None`` to continue,
        ``"HARD_ABORT"`` for an emergency freeze (locks gripper state), or ``"HOT_PATCH:<new_goal>"``
        to smoothly brake (with optional vertical retreat) and raise ``Kernel`` ``Stop`` so the
        outer episode loop can replan immediately from the residual 3D pose.
    prefix_steps:
        Physics steps per bounded commitment slice (default ``3`` = ``150 ms`` at ``DT = 0.05 s``).
    contact_retreat_z_m:
        Optional vertical retreat distance (m) applied after braking on ``HOT_PATCH``.
    """
    from rua_harness.benches.armhost import opening_of, rotation_of, speed_of
    from rua_harness.kernel.host import Stop

    orig_goto = arm_host._goto
    lock = threading.Lock()

    def _streaming_goto(xyz=None, *, by=None, pitch=None, yaw=None, roll=None, grip=None, speed=None, dry_run=False):
        if dry_run:
            return orig_goto(xyz, by=by, pitch=pitch, yaw=yaw, roll=roll, grip=grip, speed=speed, dry_run=True)

        dry_move = orig_goto(xyz, by=by, pitch=pitch, yaw=yaw, roll=roll, grip=grip, speed=speed, dry_run=True)
        if not getattr(dry_move, "reached", True):
            return orig_goto(xyz, by=by, pitch=pitch, yaw=yaw, roll=roll, grip=grip, speed=speed, dry_run=False)

        target_p = np.asarray(dry_move.target, dtype=float)
        angles = tuple(float(a) for a in dry_move.target_angles)
        pose = np.eye(4, dtype=float)
        pose[:3, :3] = rotation_of(*angles)
        pose[:3, 3] = target_p
        opening = None if grip is None else opening_of(grip)
        v = speed_of(speed)

        with lock:
            begin = arm_host._call("goto_begin", pose=pose, grip=opening, speed=v)["result"]
        if not begin.get("started"):
            return orig_goto(xyz, by=by, pitch=pitch, yaw=yaw, roll=roll, grip=grip, speed=speed, dry_run=False)

        while True:
            with lock:
                step_res = arm_host._call("goto_step", max_steps=prefix_steps)["result"]

            reason = should_preempt()
            if reason is not None:
                retreat = contact_retreat_z_m if reason.startswith("HOT_PATCH") else 0.0
                with lock:
                    arm_host._call("goto_brake", retreat_z_m=float(retreat))
                arm_host.asked = angles
                raise Stop(f"PREEMPTED:{reason}")

            if step_res.get("done"):
                arm_host.asked = angles
                if opening is not None:
                    arm_host._grip_asked(opening, pose)
                return arm_host._move(step_res, target_p, angles, False)

    arm_host._goto = _streaming_goto
