import pandas as pd
import pytest
from nfledge import ledger as LG


@pytest.fixture(autouse=True)
def tmp_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(LG, "PRED_FILE", tmp_path / "predictions.csv")


def _ctx():
    return pd.DataFrame([{"game_id": "G1", "played": True, "home_score": 27, "away_score": 20}]).assign(home_team="AAA", away_team="BBB")


ROW = dict(game_id="G1", season=2026, week=15, market="spread", selection="home", player="", stat="", line=-3.5, odds_dec=1.909,
           p_model=0.55, p_push=0.0, p_market_novig=0.5, ev=0.05, confidence=60, tier="VIGILAR")


def test_append_only_and_no_duplicates():
    assert LG.append_predictions([ROW]) == 1
    assert LG.append_predictions([ROW]) == 0              # misma predicción no se duplica ni se reescribe
    assert len(pd.read_csv(LG.PRED_FILE)) == 1


def test_settle_spread_win_and_push_and_total():
    rows = [ROW, {**ROW, "line": -7.0, "selection": "home"}, {**ROW, "market": "total", "selection": "over", "line": 46.5},
            {**ROW, "market": "moneyline", "selection": "away", "line": ""}]
    LG.append_predictions(rows)
    assert LG.settle(_ctx(), pd.DataFrame()) == 4
    df = pd.read_csv(LG.PRED_FILE)
    res = {(r.market, r.selection, str(r.line)): r.result for r in df.itertuples()}
    assert res[("spread", "home", "-3.5")] == "win"       # 27-20: gana por 7 > 3.5
    assert res[("spread", "home", "-7.0")] == "push"      # exactamente 7
    assert res[("total", "over", "46.5")] == "win"        # 47 > 46.5
    assert res[("moneyline", "away", "nan")] == "loss"    # el visitante pierde 20-27
    perf = LG.performance()
    assert perf["n_settled"] == 4 and "todos" in perf["por_mercado"]


def test_profit_units():
    LG.append_predictions([ROW])
    LG.settle(_ctx(), pd.DataFrame())
    df = pd.read_csv(LG.PRED_FILE)
    assert df.loc[0, "profit_units"] == pytest.approx(0.909)
