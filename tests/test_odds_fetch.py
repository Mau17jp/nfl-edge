import pytest
from nfledge import odds_fetch as OF, config as CFG

EVENT = {"id": "evt1", "home_team": "Buffalo Bills", "away_team": "Chicago Bears", "commence_time": "2026-12-20T01:20:00Z",
         "bookmakers": [{"key": "bk1", "title": "Book1", "last_update": "2026-12-19T12:00:00Z", "markets": [
             {"key": "h2h", "outcomes": [{"name": "Buffalo Bills", "price": -165}, {"name": "Chicago Bears", "price": 140}]},
             {"key": "spreads", "outcomes": [{"name": "Buffalo Bills", "price": -110, "point": -3.0}, {"name": "Chicago Bears", "price": -110, "point": 3.0}]},
             {"key": "totals", "outcomes": [{"name": "Over", "price": -108, "point": 56.5}, {"name": "Under", "price": -112, "point": 56.5}]}]}]}
PROPS = {"id": "evt1", "bookmakers": [
    {"key": "bk1", "markets": [{"key": "player_reception_yds", "outcomes": [
        {"name": "Over", "description": "Khalil Shakir", "price": -115, "point": 49.5}, {"name": "Under", "description": "Khalil Shakir", "price": -105, "point": 49.5}]},
        {"key": "player_anytime_td", "outcomes": [{"name": "Yes", "description": "James Cook", "price": -150}]}]},
    {"key": "bk2", "markets": [{"key": "player_reception_yds", "outcomes": [
        {"name": "Over", "description": "Khalil Shakir", "price": -110, "point": 49.5}, {"name": "Under", "description": "Khalil Shakir", "price": -110, "point": 49.5}]}]}]}
GAMES = [{"game_id": "2026_15_CHI_BUF", "home_team": "BUF", "away_team": "CHI"}]


def test_team_name_mapping_covers_all_teams():
    names = OF.team_full_names()
    for full in ["Buffalo Bills", "Chicago Bears", "Los Angeles Rams", "Los Angeles Chargers", "New York Jets", "New York Giants",
                 "Washington Commanders", "Las Vegas Raiders", "Kansas City Chiefs", "Green Bay Packers", "New England Patriots"]:
        assert full.lower() in names, full
    assert len(set(names.values())) == 32


def test_normalize_game_lines():
    rows = OF.normalize_game_lines([EVENT], GAMES)
    assert {r["market"] for r in rows} == {"moneyline", "spread", "total"}
    sp = [r for r in rows if r["market"] == "spread"]
    assert {(r["side"], r["line"]) for r in sp} == {("home", -3.0), ("away", 3.0)}
    assert OF.match_event(EVENT, GAMES) == "2026_15_CHI_BUF"


def test_props_normalization_and_best_odds():
    rows = OF.normalize_props(PROPS, "2026_15_CHI_BUF")
    best = OF.best_and_consensus(rows)
    shak = [b for b in best if b["norm"] == "khalilshakir"][0]
    assert shak["n_books"] == 2 and shak["line"] == 49.5
    assert shak["best"]["over"]["odds"] == -110            # la mejor cuota entre casas
    assert 0.45 < shak["p_over_novig"] < 0.55
    td = [b for b in best if b["stat"] == "any_td"][0]
    assert td["line"] == 0.5 and "over" in td["best"] and td["p_over_novig"] is None


def test_name_normalization():
    assert OF.norm_name("Marvin Harrison Jr.") == OF.norm_name("Marvin Harrison")
    assert OF.norm_name("D'Andre Swift") == "dandreswift"


def test_budget_guard_blocks_when_exhausted(tmp_path, monkeypatch):
    monkeypatch.setattr(OF, "USAGE_FILE", tmp_path / "u.json")
    b = OF.Budget(monthly=10, run_cap=100)
    assert b.can_spend(9)
    b.spend(9)
    assert not b.can_spend(3)
    b2 = OF.Budget(monthly=1000, run_cap=5)
    assert b2.can_spend(5) and not b2.can_spend(6)


def test_fetch_without_key_is_graceful(monkeypatch, tmp_path):
    monkeypatch.setattr(OF, "USAGE_FILE", tmp_path / "u.json")
    monkeypatch.setattr(CFG, "ODDS_API_KEY", "")
    ev, notes = OF.fetch_game_lines(OF.Budget())
    assert ev == [] and "ODDS_API_KEY" in notes[0]


def test_fetch_uses_session_and_counts_credits(monkeypatch, tmp_path):
    monkeypatch.setattr(OF, "USAGE_FILE", tmp_path / "u.json")
    monkeypatch.setattr(CFG, "ODDS_API_KEY", "x")
    monkeypatch.setattr(CFG, "ODDS_BOOKMAKERS", [])

    class R:
        status_code = 200; headers = {"x-requests-remaining": "480"}
        def json(self): return [EVENT]
    class S:
        def get(self, url, params=None, timeout=None):
            assert "apiKey" in params and "markets" in params
            return R()
    b = OF.Budget(monthly=100)
    ev, _ = OF.fetch_game_lines(b, session=S())
    assert len(ev) == 1 and b.usage[b.month]["used"] == 3


def test_props_window_and_min_gap(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(OF, "USAGE_FILE", tmp_path / "u.json")
    b = OF.Budget(monthly=100)
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    soon = (now + timedelta(hours=10)).isoformat()
    far = (now + timedelta(hours=100)).isoformat()
    past = (now - timedelta(hours=2)).isoformat()
    assert OF.props_due(b, "g1", soon, now)
    assert not OF.props_due(b, "g2", far, now) and not OF.props_due(b, "g3", past, now)
    OF.mark_props_fetched(b, "g1", now)
    assert not OF.props_due(b, "g1", soon, now + timedelta(hours=5))      # pedido hace 5 h → espera
    late = (now + timedelta(hours=40)).isoformat()                         # partido lejano: entra en ventana más tarde
    OF.mark_props_fetched(b, "g4", now)
    assert not OF.props_due(b, "g4", late, now + timedelta(hours=10))      # fuera de ventana (>36 h) y recién pedido
    assert OF.props_due(b, "g4", late, now + timedelta(hours=21))          # >20 h desde el último pedido y a 19 h del inicio


def test_props_cache_roundtrip_and_expiry(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(OF, "PROPS_CACHE", tmp_path / "pc.json")
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    OF.save_props_cache("g1", [{"game_id": "g1", "x": 1}], now)
    assert OF.load_props_cache(now=now + timedelta(hours=10)) == [{"game_id": "g1", "x": 1}]
    assert OF.load_props_cache(now=now + timedelta(hours=100)) == []
