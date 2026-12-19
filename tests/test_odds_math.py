import math
import pytest
from nfledge import odds_math as OM


def test_american_decimal_roundtrip():
    assert OM.american_to_decimal(-110) == pytest.approx(1.90909, abs=1e-4)
    assert OM.american_to_decimal(150) == pytest.approx(2.5)
    assert OM.decimal_to_american(2.5) == 150
    assert OM.decimal_to_american(1.909091) == -110


def test_parse_odds_accepts_both_formats():
    assert OM.parse_odds("-110") == pytest.approx(1.90909, abs=1e-4)
    assert OM.parse_odds("+150") == pytest.approx(2.5)
    assert OM.parse_odds("1.91") == pytest.approx(1.91)
    assert OM.parse_odds("−110") == pytest.approx(1.90909, abs=1e-4)   # signo menos tipográfico
    with pytest.raises(ValueError):
        OM.parse_odds("0.5")


def test_no_vig_sums_to_one_and_removes_margin():
    a, b, vig = OM.two_way_no_vig(1.909091, 1.909091)
    assert a == pytest.approx(0.5) and b == pytest.approx(0.5)
    assert vig == pytest.approx(0.0476, abs=1e-3)
    a, b, _ = OM.two_way_no_vig(1.5, 2.6)
    assert a + b == pytest.approx(1.0)
    assert a > 0.6                                   # favorito sigue siendo favorito


def test_ev_without_push():
    # 55 % a cuota -110 → EV = 0.55*0.90909 - 0.45 = 0.05
    assert OM.ev(0.55, 1.909091) == pytest.approx(0.05, abs=1e-4)
    assert OM.breakeven_prob(1.909091) == pytest.approx(0.52381, abs=1e-4)


def test_ev_with_push_uses_refund():
    # P(win)=.45, P(push)=.10, P(loss)=.45 a cuota 2.0 → EV = .45*1 - .45 = 0
    assert OM.ev(0.45, 2.0, 0.10) == pytest.approx(0.0, abs=1e-12)
    # la prob. de equilibrio con push es (1-push)/cuota
    assert OM.breakeven_prob(2.0, 0.10) == pytest.approx(0.45)
    # cuota justa: gana .45 push .10 → 1 + .45/.45 = 2
    assert OM.fair_odds(0.45, 0.10) == pytest.approx(2.0)


def test_kelly_zero_without_edge_and_capped():
    assert OM.kelly_fraction(0.50, 1.909091) == 0.0
    assert OM.kelly_fraction(0.99, 3.0) <= 0.02


def test_traffic_light_thresholds():
    assert OM.risk_tier(0.70)[0] == "green"
    assert OM.risk_tier(0.699)[0] == "yellow"
    assert OM.risk_tier(0.60)[0] == "yellow"
    assert OM.risk_tier(0.50)[0] == "orange"
    assert OM.risk_tier(0.499)[0] == "red"


def test_parlay_odds_product():
    assert OM.parlay_odds([2.0, 1.5, 1.9]) == pytest.approx(5.7)
