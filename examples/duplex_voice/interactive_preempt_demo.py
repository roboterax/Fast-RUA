"""Standalone Preemptible Micro-Step LIBERO Demo for Fast-RUA ``ArmServer``.

Runs a live ``LiberoSession`` wrapped with :func:`install_preemptible_goto` and demonstrates
mid-trajectory 150 ms micro-step preemption + C2 minimum-jerk braking + residual-pose replanning,
either standalone (via ``--preempt-after-slices``) or driven by an external WebSocket voice bridge.

Example usage:
  python examples/duplex_voice/interactive_preempt_demo.py \
    --task libero_spatial_swap_t0 \
    --libero-python /path/to/envs/bench-libero/bin/python \
    --libero-env /path/to/libero_data/env.sh
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_SRC = REPO_ROOT / "harness" / "src"
for p in (str(HARNESS_SRC), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from examples.duplex_voice.preemptible_arm_client import install_preemptible_goto  # noqa: E402


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Demonstrate 150 ms micro-step motion preemption on LIBERO.")
    ap.add_argument("--task", default="libero_spatial_swap_t0", help="LIBERO task name")
    ap.add_argument("--seed", type=int, default=0, help="Evaluation seed")
    ap.add_argument("--libero-python", required=True, help="Path to LIBERO simulator Python binary")
    ap.add_argument("--libero-env", required=True, help="Path to LIBERO data env.sh")
    ap.add_argument("--egl-gpu", default="0", help="EGL GPU device index")
    ap.add_argument("--prefix-steps", type=int, default=3, help="Physics steps per slice (3 = 150 ms @ 20 Hz)")
    ap.add_argument(
        "--preempt-after-slices",
        type=int,
        default=4,
        help="Trigger a simulated mid-flight HOT_PATCH preemption after this many 150 ms slices",
    )
    return ap.parse_args()


def main() -> None:
    from rua_harness.benches.libero.session import LiberoSession
    from rua_harness.benches.run import settings_for
    from rua_harness.kernel.host import Stop
    from rua_harness.runtime.records import Records

    args = parse_args()
    with tempfile.TemporaryDirectory(prefix="fastrua_preempt_demo_") as tmp:
        settings = settings_for("libero", args.task, None, ["depth=false"])
        session = LiberoSession(
            {"task_name": args.task, "eval_seed": args.seed},
            python=args.libero_python,
            env_file=args.libero_env,
            egl_device=str(args.egl_gpu),
            profile="libero",
        )
        rec = Records(Path(tmp), session.info, name="preempt_demo")
        session.open(settings, rec, lambda *a: None)
        try:
            slice_counter = [0]
            preempt_fired = [False]

            def _should_preempt() -> str | None:
                slice_counter[0] += 1
                if not preempt_fired[0] and slice_counter[0] >= args.preempt_after_slices:
                    preempt_fired[0] = True
                    return "HOT_PATCH:reroute to right side of table"
                return None

            install_preemptible_goto(
                session.host,
                should_preempt=_should_preempt,
                prefix_steps=args.prefix_steps,
                contact_retreat_z_m=0.03,
            )

            start_xyz = tuple(float(v) for v in session.host._tcp()[:3, 3])
            print(f"[1/3] Start TCP xyz={start_xyz}, step={session.step}", flush=True)

            t0 = time.monotonic()
            try:
                session.host._goto([0.62, -0.22, 0.16], speed=0.20)
            except Stop as stop_exc:
                dt_ms = (time.monotonic() - t0) * 1000.0
                hover_xyz = tuple(float(v) for v in session.host._tcp()[:3, 3])
                print(
                    f"[2/3] Smoothly preempted ({stop_exc}) after {slice_counter[0]} slices "
                    f"({dt_ms:.1f} ms) at hover TCP xyz={hover_xyz}, step={session.step}",
                    flush=True,
                )

            move_res = session.host._goto([0.52, 0.22, 0.18], speed=0.22)
            final_xyz = tuple(float(v) for v in session.host._tcp()[:3, 3])
            print(
                f"[3/3] Replanned U-turn completed: reached={move_res.reached}, "
                f"final TCP xyz={final_xyz}, total steps={session.step}",
                flush=True,
            )
        finally:
            session.close()
            rec.close()


if __name__ == "__main__":
    main()
