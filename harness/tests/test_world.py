import pytest

from rua_harness.world import (
    FREE_GAP_AT_ZERO,
    FREE_GAP_PER_UNIT,
    GAP0,
    GAP_PER_UNIT,
    finger_gap,
)


def test_squeezing_gap_follows_width_formula() -> None:
    assert finger_gap(0.0, True) == pytest.approx(GAP0)
    assert finger_gap(1.0, True) == pytest.approx(GAP0 + GAP_PER_UNIT)
    assert finger_gap(0.2, True) < finger_gap(0.8, True)


def test_free_gap_follows_travel_formula() -> None:
    assert finger_gap(1.0, False) == pytest.approx(FREE_GAP_AT_ZERO + FREE_GAP_PER_UNIT)


def test_gap_never_goes_negative() -> None:
    assert finger_gap(-1.0, True) == 0.0
    assert finger_gap(0.0, False) == 0.0
    assert finger_gap(-5.0, False) == 0.0
