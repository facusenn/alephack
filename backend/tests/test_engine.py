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
