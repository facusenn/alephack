import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "engine"))
from field_io import relative_position  # noqa: E402
from shapely.geometry import Point  # noqa: E402
from terrain import priority_flood  # noqa: E402
from trial_design import balanced_orders, n_per_treatment, strip_width  # noqa: E402


def test_strip_width_single_machine_exact_header():
    sw = strip_width([{"nombre": "sembradora", "ancho_m": 8.4}], 8.4, 1.0)
    assert sw["width"] == 8.4 and sw["passes"] == 1 and sw["margin"] == 0


def test_strip_width_sprayer_wider_than_header_keeps_margins():
    sw = strip_width([{"nombre": "pulverizadora", "ancho_m": 28}], 9.1, 1.0)
    assert sw["width"] == 28 and sw["passes"] == 2
    assert sw["margin"] == pytest.approx((28 - 2 * 9.1) / 2)


def test_strip_width_broadcast_needs_two_passes_and_sprayer_uses_sections():
    machines = [{"nombre": "fertilizadora", "ancho_m": 18, "voleo": True},
                {"nombre": "pulverizadora", "ancho_m": 28, "seccion_m": 4}]
    sw = strip_width(machines, 8.4, 1.0)
    assert sw["width"] == 36 and sw["passes"] == 4
    assert sw["margin"] == pytest.approx(1.2)


def test_strip_width_impossible_returns_none():
    assert strip_width([{"nombre": "a", "ancho_m": 17}, {"nombre": "b", "ancho_m": 23}], 9, 1.0) is None


@pytest.mark.parametrize("n_trt,n_blocks", [(2, 4), (3, 4), (3, 6), (4, 4)])
def test_balanced_orders_spread_positions(n_trt, n_blocks):
    orders = balanced_orders(n_trt, n_blocks, np.random.default_rng(1))
    assert all(sorted(o) == list(range(n_trt)) for o in orders)
    counts = np.zeros((n_trt, n_trt), int)
    for o in orders:
        for pos, t in enumerate(o):
            counts[t, pos] += 1
    assert counts.max() - counts.min() <= 1


def test_n_per_treatment_urea_and_liquid():
    trial = {"detalle_tratamientos": {
        "U": [{"producto": "Urea", "dosis": 135, "unidad": "kg/ha", "N_pct": 46}],
        "L": [{"producto": "X", "dosis": 6, "unidad": "L/ha", "N_pct": 5, "densidad_kg_l": 1.2}],
    }}
    n, notes = n_per_treatment(trial)
    assert n["U"] == pytest.approx(62.1) and n["L"] == pytest.approx(0.4)
    assert notes == []


def test_priority_flood_fills_closed_pit_only():
    dem = np.array([[5, 5, 5, 5, 5],
                    [5, 4, 4, 4, 5],
                    [5, 4, 1, 4, 5],
                    [5, 4, 4, 4, 5],
                    [5, 5, 5, 5, 3]], float)
    depth = priority_flood(dem) - dem
    assert depth[2, 2] == pytest.approx(3.0)
    assert depth[1, 1] == pytest.approx(0.0)
    assert depth[4, 4] == 0


def test_relative_position_names():
    b = (0, 0, 90, 90)
    assert relative_position(Point(10, 10), b) == "suroeste"
    assert relative_position(Point(80, 80), b) == "noreste"
    assert relative_position(Point(45, 45), b) == "centro"
    assert relative_position(Point(80, 45), b) == "centro-este"
