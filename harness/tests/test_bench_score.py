import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from bench_score import load, main


def test_load_uses_numeric_record_collision_suffix(tmp_path: Path):
    older = tmp_path / "task_s1-20261218T100000-2"
    newer = tmp_path / "task_s1-20261218T100000-10"
    older.mkdir()
    newer.mkdir()
    (older / "result.json").write_text(json.dumps({"task": "task", "seed": 1, "success": True, "end": "finish"}))
    (newer / "result.json").write_text(json.dumps({"task": "task", "seed": 1, "success": False, "end": "time_limit"}))

    assert load(str(tmp_path))[("task", 1)]["success"] is False


def test_score_mixed_benchmarks(tmp_path: Path, monkeypatch, capsys):
    for bench, task in [("robocasa", "CloseFridge"), ("libero", "libero_goal_swap_t3")]:
        record = tmp_path / f"{task}_s20-20261218T100000"
        record.mkdir()
        result = {"bench": bench, "task": task, "seed": 20, "success": bench == "libero", "step": 300}
        (record / "result.json").write_text(json.dumps(result))

    monkeypatch.setattr(sys, "argv", ["bench_score.py", str(tmp_path)])
    main()

    output = capsys.readouterr().out
    assert "1/2 (50.0 %)" in output
    assert "atomic_seen" in output
    assert "1/1 (1)" in output
