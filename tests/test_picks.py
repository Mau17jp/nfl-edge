import numpy as np
import pytest
from nfledge import picks as PK, risk as RK


def test_count_distribution_over_push_matches_empirical():
    rng = np.random.default_rng(0)
    x = rng.poisson(5, 200000)
    d = PK.make_dist(x, "rec")
    for L in (4.5, 5.0, 6.5):
        over, push = PK.over_push(d, L)
        assert over == pytest.approx((x > L).mean(), abs=0.003)
        assert push == pytest.approx((x == L).mean(), abs=0.003)


def test_yard_distribution_matches_empirical_within_resolution():
    rng = np.random.default_rng(1)
    x = rng.gamma(3, 25, 200000)
    d = PK.make_dist(x, "rec_yds")
    xr = np.rint(x)
    for L in (50.5, 75.5, 100.5):
        assert PK.over_push(d, L)[0] == pytest.approx((xr > L).mean(), abs=0.012)
    over, push = PK.over_push(d, 75.0)               # línea entera: hay push
    assert 0 < push < 0.03


def test_shift_changes_probability_in_expected_direction():
    rng = np.random.default_rng(2)
    d = PK.make_dist(rng.gamma(3, 25, 50000), "rec_yds")
    base = PK.over_push(d, 70.5)[0]
    assert PK.over_push(d, 70.5, shift=0.10)[0] > base      # media más alta → más prob. de over
    assert PK.over_push(d, 70.5, shift=-0.10)[0] < base


def test_score_pmf_resolves_ties_and_normalizes():
    rng = np.random.default_rng(3)
    hp = np.clip(np.rint(rng.normal(24, 9, 100000)), 0, None).astype(int)
    ap = np.clip(np.rint(rng.normal(21, 9, 100000)), 0, None).astype(int)
    pm, pt = PK.margin_total_pmf(hp, ap, None)
    assert pm.sum() == pytest.approx(1) and pt.sum() == pytest.approx(1)
    assert pm[60] == pytest.approx(PK.TIE_RATE, abs=1e-6)        # empates ≈ 0.3 %
    w, l, t = PK.moneyline_probs(pm)
    assert w > l and w + l + t == pytest.approx(1)


def test_spread_probs_push_only_on_integer_lines():
    pm = np.zeros(121); pm[60 + 3] = 0.2; pm[60 + 7] = 0.3; pm[60 - 4] = 0.5
    w, l, p = PK.spread_probs(pm, -3.0)       # local favorito por 3
    assert p == pytest.approx(0.2) and w == pytest.approx(0.3) and l == pytest.approx(0.5)
    w, l, p = PK.spread_probs(pm, -3.5)
    assert p == 0 and w == pytest.approx(0.3)


def test_recommend_never_gives_value_to_unproven_markets():
    r = RK.recommend(p_win=0.6, p_lo=0.58, ev=0.12, ev_lo=0.08, edge=0.07, margin_err=0.03, conf=80, market_proven=False)
    assert r["tier"] not in ("VALOR POSIBLE", "VIGILAR")
    r = RK.recommend(p_win=0.6, p_lo=0.58, ev=0.12, ev_lo=0.08, edge=0.07, margin_err=0.03, conf=80, market_proven=True)
    assert r["tier"] == "VALOR POSIBLE"


def test_edge_below_error_margin_is_no_bet():
    r = RK.recommend(p_win=0.53, p_lo=0.49, ev=0.02, ev_lo=-0.05, edge=0.005, margin_err=0.03, conf=70)
    assert r["tier"] == "NO BET" and any("margen de error" in a for a in r["alertas"])


def test_confidence_independent_of_probability_and_bounded():
    comp = {k: 0.8 for k in RK.WEIGHTS_PROP}
    c = RK.confidence(comp, "prop")
    assert 79 < c["score"] < 81
    comp["lesiones"] = 0.0
    assert RK.confidence(comp, "prop")["score"] < c["score"]
    assert abs(sum(RK.WEIGHTS_PROP.values()) - 1) < 1e-9 and abs(sum(RK.WEIGHTS_GAME.values()) - 1) < 1e-9


def test_missing_component_is_not_ignored_silently():
    comp = {k: 1.0 for k in RK.WEIGHTS_PROP}
    comp["acuerdo_modelos"] = None
    c = RK.confidence(comp, "prop")
    assert "acuerdo_modelos" in c["faltantes"] and c["score"] < 100


def test_cap_if_unproven():
    c = RK.cap_if_unproven({"score": 85.0, "nivel": "Alta"}, skill=0.35)
    assert c["score"] == 60 and c["nivel"] == "Media"
    assert RK.cap_if_unproven({"score": 85.0, "nivel": "Alta"}, skill=0.8)["score"] == 85.0


def test_extreme_probability_is_capped_to_watch():
    r = RK.recommend(p_win=0.93, p_lo=0.88, ev=0.7, ev_lo=0.6, edge=0.4, margin_err=0.05, conf=85)
    assert r["tier"] == "VIGILAR" and any("extrema" in a for a in r["alertas"])


def test_anchored_probability_is_tempered_and_keeps_shape():
    import numpy as np
    from nfledge import picks as P
    d = P.make_dist(np.random.default_rng(1).normal(60, 20, 50_000).clip(0), "rec_yds")
    cal = {"a": -0.1, "b": 0.2}
    raw = P.over_push(d, 45.5)[0]
    adj = P.anchored_over(d, 45.5, 45.5, cal)[0]
    assert raw > 0.7 and 0.47 < adj < 0.56                                   # en la línea de mercado: muy moderada
    assert P.anchored_over(d, 25.5, 45.5, cal)[0] > adj + 0.1                # otra línea: conserva la forma
    s = P.evaluate_prop(d, "rec_yds", 45.5, "over", 1.91, 80, cal=cal)       # sin ancla: no se recomienda
    assert s["tier"] == "NO BET" or s["tier"] == "EVITAR"
    assert P.NO_ANCHOR_ALERT in s["alertas"]
