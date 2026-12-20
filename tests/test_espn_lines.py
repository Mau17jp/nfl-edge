from nfledge import espn_lines as EL, odds_fetch as OF


def _item(name, athlete, line, open_=None, updated="2026-12-19T10:00Z"):
    return {"type": {"name": name}, "athlete": {"$ref": f"http://x/athletes/{athlete}?lang=en"}, "lastUpdated": updated,
            "current": {"target": {"value": line}}, "open": {"target": {"value": open_}}}


def test_parse_keeps_only_full_game_totals_and_latest():
    items = [_item("Total Passing Yards (incl. overtime)", "1", 255.5, 250.5),
             _item("Total Passing Yards (incl. overtime)", "1", 256.5, 250.5, "2026-12-19T12:00Z"),
             _item("1st Half Total Rushing Yards", "1", 10.5), _item("Receiving Yards Milestones", "1", 50),
             _item("Total Receptions (incl. overtime)", "99", 4.5)]
    out, unknown = EL.parse_items(items, {"1": "g1"})
    assert out == {"g1": {"pass_yds": {"line": 256.5, "open": 250.5, "updated": "2026-12-19T12:00Z", "book": "DraftKings"}}}
    assert unknown == {"99"}


def test_failed_feed_keeps_last_saved_lines(tmp_path):
    class Boom:
        def get(self, *a, **k):
            raise OSError("sin red")

    class Ok:
        def get(self, *a, **k):
            class R:
                status_code = 200
                def raise_for_status(self): pass
                def json(self): return {"items": [_item("Total Carries (incl. overtime)", "1", 14.5)], "pageCount": 1}
            return R()

    cache = tmp_path / "c.json"
    first, _ = EL.get_lines({"G": "400"}, {"1": "p"}, session=Ok(), cache_file=cache)
    again, notes = EL.get_lines({"G": "400"}, {"1": "p"}, session=Boom(), cache_file=cache)
    assert first == again and first["G"]["p"]["rush_att"]["line"] == 14.5
    assert any("OSError" in n for n in notes)


def test_manual_line_without_odds_overrides_feed_and_makes_no_picks():
    rows = [{"game_id": "G", "player": "Josh Allen", "norm": OF.norm_name("Josh Allen"), "stat": "pass_yds", "side": "over",
             "line": 240.5, "odds": "", "book": "manual", "updated": "x"}]
    lines = {"G": {"p": {"pass_yds": {"line": 255.5, "book": "DraftKings"}}}}
    EL.merge_manual(lines, rows, {"G": [{"pid": "p", "name": "Josh Allen"}]})
    assert lines["G"]["p"]["pass_yds"]["line"] == 240.5
    assert OF.best_and_consensus(rows) == []
