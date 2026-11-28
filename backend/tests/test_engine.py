import pandas as pd
import pytest

from backend.analyze import contrasts, single_strip_pairs, strip_means
from backend.clean import clean
from backend.design import strip_layout
from backend.simulate import simulate

TREATMENTS = ["Testigo", "N medio", "N alto"]
EFFECTS = {"Testigo": 0, "N medio": 350, "N alto": 600}
SEEDS = [1, 2, 3, 4, 5]  # fijas: un IC 95% puede fallar en 1 de 20 por azar


def _design(seed):
    return strip_layout(TREATMENTS, reps=4, strip_width_m=10.5, length_m=400, seed=seed)


def test_blocks_are_neighbor_strips_with_all_treatments():
    d = _design(7)
    for b in range(1, 5):
        strips = [s for s in d["strips"] if s["block"] == b]
        assert sorted(s["treatment"] for s in strips) == sorted(TREATMENTS)
        ids = [s["strip_id"] for s in strips]
        assert ids == list(range(min(ids), min(ids) + 3))  # vecinas


def test_known_small_rcbd_by_hand():
    # 2 tratamientos x 3 bloques; diferencias pareadas 1, 2, 1 -> media 1,333, se 0,333, gl 2
    means = pd.DataFrame({"block": [1, 2, 3] * 2, "treatment": ["A"] * 3 + ["B"] * 3,
                          "rinde": [10, 12, 14, 11, 14, 15]})
    c = contrasts(means, control="A")["B"]
    assert c["estimate"] == pytest.approx(4 / 3)
    assert c["se"] == pytest.approx(1 / 3)
    assert c["df"] == 2


@pytest.mark.parametrize("rule", ["iqr", "sd2"])
def test_cleaning_counts_add_up_and_remove_injected(rule):
    d = _design(1)
    pts = simulate(d, EFFECTS, seed=1)
    kept, counts = clean(pts, d, rule)
    removed = sum(v for k, v in counts.items() if k not in ("total", "limpios"))
    assert removed + counts["limpios"] == counts["total"]
    assert not kept.injected.isin(["headland", "flow_delay", "slow"]).any()
    zeros = kept[(kept.injected == "outlier") & (kept.yield_kg_ha == 0)]
    assert zeros.empty  # los ceros del cabezal girando siempre salen
    assert kept.groupby("strip_id").size().min() >= 100


@pytest.mark.parametrize("rule", ["iqr", "sd2"])
def test_recovers_true_effect(rule):
    hits = 0
    for seed in SEEDS:
        d = _design(seed)
        kept, _ = clean(simulate(d, EFFECTS, seed=seed), d, rule)
        c = contrasts(strip_means(kept), "Testigo")
        ok = all(abs(c[t]["estimate"] - EFFECTS[t]) <= 150
                 and c[t]["ci_low"] <= EFFECTS[t] <= c[t]["ci_high"]
                 for t in ("N medio", "N alto"))
        hits += ok
    assert hits >= 4


def test_single_strip_comparison_is_biased_somewhere():
    d = _design(1)
    kept, _ = clean(simulate(d, EFFECTS, seed=1), d)
    pairs = single_strip_pairs(strip_means(kept), "Testigo", "N alto")
    assert len(pairs) == 16
    assert (pairs - 600).abs().max() > 300  # alguna franja suelta engaña por más de 300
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


# ---- semáforo, economía y texto OFN (revisión /review D4) ----
from backend.analyze import economics, evidence, traffic_light  # noqa: E402


@pytest.mark.parametrize("c,mode,warn,f_sig,expected", [
    ({"p_beats_control": .95, "margin_usd_ha": 10}, "B", False, True, "conviene"),
    ({"p_beats_control": .95, "margin_usd_ha": 10}, "B", True, True, "poca_seguridad"),
    ({"p_beats_control": .80, "margin_usd_ha": 10}, "B", False, True, "poca_seguridad"),
    ({"p_beats_control": .95, "margin_usd_ha": -1}, "B", False, True, "no_paga"),
    ({"p_beats_control": .50, "margin_usd_ha": 10}, "B", False, True, "sin_evidencia"),
    ({"p_beats_control": .95, "p_beats_break_even": .95}, "A", False, False, "sin_diferencia"),
    ({"p_beats_control": .95, "p_beats_break_even": .95}, "A", False, True, "conviene"),
    ({"p_beats_control": .95, "p_beats_break_even": .80}, "A", False, True, "poca_seguridad"),
    ({"p_beats_control": .95, "p_beats_break_even": .50}, "A", False, True, "no_paga"),
    ({"p_beats_control": .50, "p_beats_break_even": .30}, "A", False, True, "sin_evidencia"),
])
def test_traffic_light_every_state(c, mode, warn, f_sig, expected):
    assert traffic_light(c, mode, warn, f_sig) == expected


def test_economics_break_even_and_margin():
    e = economics({"estimate": 222.2, "se": 100, "df": 6}, price_usd_t=180, extra_cost_usd_ha=40)
    assert e["break_even_kg_ha"] == pytest.approx(222.2, abs=0.1)
    assert e["p_beats_break_even"] == pytest.approx(0.5, abs=0.01)
    assert e["margin_usd_ha"] == pytest.approx(0, abs=0.1)


@pytest.mark.parametrize("p,starts,few_reps_note", [
    (0.01, "evidencia fuerte", False), (0.07, "alguna evidencia", False), (0.30, "sin evidencia", True)])
def test_evidence_text(p, starts, few_reps_note):
    t = evidence(p)
    assert t.startswith(starts) and ("pocas repeticiones" in t) == few_reps_note


def test_headline_prefers_best_decision_over_highest_yield():
    from backend.analyze import report
    d = _design(1)
    kept, counts = clean(simulate(d, EFFECTS, seed=1), d)
    r = report(kept, counts, d, "Testigo", TREATMENTS, 180, {"N alto": 2000, "N medio": 0})
    states = {c["tratamiento"]: c["estado"] for c in r["contrastes"]}
    assert states["N alto"] == "no_paga" and states["N medio"] == "conviene"
    assert r["titular"]["tratamiento"] == "N medio" and r["titular"]["estado"] == "conviene"
