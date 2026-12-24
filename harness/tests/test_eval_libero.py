import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "posix", reason="The batch launcher requires a POSIX shell environment")
@pytest.mark.parametrize("seeds", [None, "7,2"])
def test_libero_batch_queue(tmp_path: Path, seeds: str | None) -> None:
    root = Path(__file__).resolve().parents[2]
    scripts = tmp_path / "examples/eval"
    scripts.mkdir(parents=True)
    for script in ("eval_libero.sh", "_common.sh"):
        shutil.copy(root / "examples/eval" / script, scripts)

    # Run the launcher with the real protocol, stopping before the first simulator launch.
    runner = tmp_path / "harness/scripts/bench_batch.sh"
    runner.parent.mkdir(parents=True)
    runner.write_text('printf "%s" "$1" > dispatched\n')

    # Keep the launcher's GPU auto-detection off the host's PATH.
    for command in ("bash", "dirname", "mkdir"):
        binary = shutil.which(command)
        if binary is None:
            pytest.skip(f"The batch launcher requires {command}")
        (tmp_path / command).symlink_to(binary)
    env = {
        "PATH": str(tmp_path),
        "PYTHONPATH": str(root / "harness/src"),
        "RUA_HARNESS_PYTHON": sys.executable,
        "MODE": "batch",
        "RUN_NAME": "test",
    }
    if seeds is not None:
        env["SEEDS"] = seeds
    subprocess.run(["bash", "examples/eval/eval_libero.sh"], env=env, cwd=tmp_path, check=True, timeout=15)

    assert (tmp_path / "dispatched").read_text() == "test"
    queue = (tmp_path / "harness/logs/test.todo").read_text().splitlines()
    assert queue == [
        f"libero libero_{suite}_t{task} {seed}"
        for suite in ("spatial", "object", "goal", "10")
        for task in range(10)
        for seed in ([0] if seeds is None else [7, 2])
    ]
