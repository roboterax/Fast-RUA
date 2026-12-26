import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="The batch launcher requires a POSIX shell environment")


@pytest.fixture
def batch_env(tmp_path: Path) -> dict[str, str]:
    root = Path(__file__).resolve().parents[2]
    scripts = tmp_path / "examples/eval"
    scripts.mkdir(parents=True)
    for script in ("eval_libero.sh", "_common.sh"):
        shutil.copy(root / "examples/eval" / script, scripts)

    # Run the launcher with the real protocol, stopping before the first simulator launch.
    runner = tmp_path / "harness/scripts/bench_batch.sh"
    runner.parent.mkdir(parents=True)
    runner.write_text('exec 9>"harness/logs/$1.runner.lock"\nflock -n 9 || exit 1\nprintf "%s" "$1" > dispatched\n')

    # Keep the launcher's GPU auto-detection off the host's PATH.
    for command in ("bash", "dirname", "flock", "mkdir"):
        binary = shutil.which(command)
        if binary is None:
            pytest.skip(f"The batch launcher requires {command}")
        (tmp_path / command).symlink_to(binary)
    return {
        "PATH": str(tmp_path),
        "PYTHONPATH": str(root / "harness/src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "RUA_HARNESS_PYTHON": sys.executable,
        "MODE": "batch",
        "RUN_NAME": "test",
    }


@pytest.mark.parametrize("seeds", [None, "7,2", "4294967295"])
def test_libero_batch_queue(tmp_path: Path, batch_env: dict[str, str], seeds: str | None) -> None:
    if seeds is not None:
        batch_env["SEEDS"] = seeds
    subprocess.run(["bash", "examples/eval/eval_libero.sh"], env=batch_env, cwd=tmp_path, check=True, timeout=15)

    assert (tmp_path / "dispatched").read_text() == "test"
    queue = (tmp_path / "harness/logs/test.todo").read_text().splitlines()
    assert queue == [
        f"libero libero_{suite}_t{task} {seed}"
        for suite in ("spatial", "object", "goal", "10")
        for task in range(10)
        for seed in (seeds or "0").split(",")
    ]


def test_active_batch_keeps_drained_queue_empty(tmp_path: Path, batch_env: dict[str, str]) -> None:
    todo = tmp_path / "harness/logs/test.todo"
    todo.parent.mkdir()
    todo.touch()
    launcher = ["bash", "examples/eval/eval_libero.sh"]
    lock = str(todo.with_suffix(".runner.lock"))
    busy = subprocess.run(
        ["flock", "-n", lock, *launcher], env=batch_env, cwd=tmp_path, capture_output=True, text=True, timeout=15
    )
    assert busy.returncode == 1
    assert todo.read_bytes() == b""
    assert "another runner of test is running here" in busy.stderr
    assert not (tmp_path / "dispatched").exists()

    # Once the runner exits, an explicitly restarted empty batch can generate its jobs.
    subprocess.run(launcher, env=batch_env, cwd=tmp_path, check=True, timeout=15)
    assert len(todo.read_text().splitlines()) == 40


def test_batch_preserves_pending_retries(tmp_path: Path, batch_env: dict[str, str]) -> None:
    todo = tmp_path / "harness/logs/test.todo"
    todo.parent.mkdir()
    retry = b"libero libero_goal_t3 8 2\n"
    todo.write_bytes(retry)
    batch_env["SEEDS"] = "7,2"
    subprocess.run(["bash", "examples/eval/eval_libero.sh"], env=batch_env, cwd=tmp_path, check=True, timeout=15)
    assert todo.read_bytes() == retry
    assert (tmp_path / "dispatched").read_text() == "test"


@pytest.mark.parametrize("seeds", [",,", "7,-1", "bad", "4294967296"])
def test_batch_rejects_invalid_seeds(tmp_path: Path, batch_env: dict[str, str], seeds: str) -> None:
    batch_env["SEEDS"] = seeds
    result = subprocess.run(
        ["bash", "examples/eval/eval_libero.sh"],
        cwd=tmp_path,
        env=batch_env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode != 0
    assert not (tmp_path / "harness/logs/test.todo").exists()
    assert not (tmp_path / "dispatched").exists()
    assert "SEEDS" in result.stderr


def test_failed_queue_write_does_not_resume_a_partial_batch(tmp_path: Path, batch_env: dict[str, str]) -> None:
    batch_env["SEEDS"] = "0,1,2"
    todo = tmp_path / "harness/logs/test.todo"
    # Limit writes in the launcher subprocess to less than the 120-row queue.
    failed = subprocess.run(
        ["bash", "-c", "ulimit -f 1 && exec bash examples/eval/eval_libero.sh"],
        cwd=tmp_path,
        env=batch_env,
        capture_output=True,
        timeout=15,
    )
    assert failed.returncode != 0
    assert not todo.exists()
    assert not (tmp_path / "dispatched").exists()

    subprocess.run(["bash", "examples/eval/eval_libero.sh"], env=batch_env, cwd=tmp_path, check=True, timeout=15)
    assert len(todo.read_text().splitlines()) == 120
