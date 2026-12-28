import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from bench_score import libero_table


def test_standard_object_has_no_pro_table(capsys):
    standard = {("libero_object_t0", 20): {"bench": "libero", "success": True, "step": 154}}
    libero_table(standard)
    assert capsys.readouterr().out == ""


def test_standard_object_does_not_change_pro_totals(capsys):
    pro = {
        ("libero_object_object_t0", 20): {"bench": "libero", "success": False, "step": 280},
        ("libero_goal_swap_t1", 20): {"bench": "libero", "success": True, "step": 300},
    }
    libero_table(pro)
    expected = capsys.readouterr().out
    assert "0/1 (0)" in expected
    assert "1/2 (1)" in expected

    standard = {("libero_object_t0", 20): {"bench": "libero", "success": True, "step": 154}}
    libero_table({**pro, **standard})
    assert capsys.readouterr().out == expected
