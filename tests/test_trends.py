import pandas as pd

from nfledge import trends as TR, trends_backtest as TB


def test_hit_rate_counts_over_and_ignores_pushes():
    assert TR.hit_rate([60, 70, 80, 90, 50, 100, 20, 30], 55.5)[1:] == (5, 8)
    rate, over, n = TR.hit_rate([50, 50, 50, 60, 70, 40, 30, 80], 50)     # 3 empates no cuentan
    assert (over, n) == (3, 5) and rate == 0.6
    assert TR.hit_rate([60, 70, 80], 50)[0] is None                      # muy pocos partidos


def test_recommend_requires_both_signals_on_the_same_side():
    assert TR.recommend(0.75, 1.2) == ("over", "fuerte")
    assert TR.recommend(0.25, 0.8) == ("under", "fuerte")
    assert TR.recommend(0.75, 0.8) == (None, None)       # señales contrarias
    assert TR.recommend(0.75, 1.0) == (None, None)       # matchup neutro
    assert TR.recommend(None, 1.3) == (None, None)


def test_group_and_minimum_lines():
    assert TR.group_for("WR", "rec_yds") == "WR" and TR.group_for("RB", "rec") == "RB_rec"
    assert TR.group_for("QB", "rush_yds") is None and TR.group_for("WR", "pass_yds") is None
    assert not TR.eligible("rec_yds", 9.5) and TR.eligible("rec_yds", 45.5)


def test_build_uses_only_games_before_the_current_one():
    pg = pd.DataFrame({"pid": ["a"] * 9, "gidx": list(range(1, 10)), "recyds": [80, 90, 70, 85, 95, 60, 75, 88, 5],
                       "opp": ["DAL", "NYG"] * 4 + ["DAL"], "home": [True, False] * 4 + [True]})
    dvp = {"DAL": {"WR": {"allowed": 150.0, "league": 120.0, "rank": 3, "n": 32}}}
    pl = [{"pid": "a", "name": "A", "pos": "WR", "team": "PHI", "p_active": 1.0}]
    out = TR.build(pl, lambda pid, stat: 50.5 if stat == "rec_yds" else None, pg, dvp, {"PHI": "DAL"}, gidx_now=9, home_of={"PHI": True})   # el partido 9 (5 yds) es el actual
    assert len(out) == 1 and out[0]["side"] == "over" and out[0]["hits"] == 8 and out[0]["n"] == 8
    assert out[0]["vs_opp"] == {"hits": 4, "n": 4} and out[0]["venue"]["home"] is True


def test_wilson_interval_contains_rate():
    lo, hi = TB.wilson(50, 100)
    assert lo < 0.5 < hi and 0.40 < lo and hi < 0.60
