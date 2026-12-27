"""Batch queues accept zero-padded seeds, but episode records use the parsed integer."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.mark.parametrize(("seed", "record"), [("000008", "8"), ("000", "0"), ("8", "8")])
def test_pool_matches_decimal_seed(tmp_path, monkeypatch, seed, record):
    pytest.importorskip("fcntl")
    monkeypatch.setenv("RUA_HARNESS_POOL_ENV", "1")
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import bench_pool

    monkeypatch.setattr(bench_pool, "HERE", tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    pool = bench_pool.Pool("test", [], 1)
    folder = pool.results / f"CloseFridge_s{record}-20261218T100000"
    folder.mkdir()
    (folder / "result.json").write_text(json.dumps({"end": "finish"}))

    assert pool.outcome("CloseFridge", seed, 0) == "ok"
    assert pool.outcome("CloseFridge", "80", 0) == "no record"


@pytest.mark.skipif(sys.platform != "linux", reason="bench_batch.sh needs flock and GNU find -newermt")
def test_batch_matches_decimal_seed(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    batch = shutil.copy(SCRIPTS / "bench_batch.sh", scripts)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/test.todo").write_text("robocasa CloseFridge 000008\n")
    config = tmp_path / "env.sh"
    config.write_text('nvidia-smi() { echo "0, 20000"; }\nsleep() { command sleep 0.05; }\n')
    # Stand in for the simulator, using the integer --seed parsed by benches.run.
    module = tmp_path / "src/rua_harness/benches/run.py"
    module.parent.mkdir(parents=True)
    (module.parents[1] / "__init__.py").touch()
    module.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "seed = int(sys.argv[sys.argv.index('--seed') + 1])\n"
        "out = Path(sys.argv[sys.argv.index('--out') + 1]) / f'CloseFridge_s{seed}-20261218T100000'\n"
        "out.mkdir()\n"
        """(out / 'result.json').write_text('{"end":"finish"}')\n"""
    )
    env = {"RUA_HARNESS_ENV": str(config), "RUA_HARNESS_PYTHON": sys.executable, "GPUS": "0", "ATTEMPTS": "1"}
    result = subprocess.run(["bash", batch, "test"], env=env, capture_output=True, text=True, timeout=10, check=True)
    assert "s: ok" in result.stdout
