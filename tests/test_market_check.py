import pandas as pd

from nfledge import market_check as MC


def test_feed_stamps_are_three_hours_ahead():
    ko = pd.Timestamp("2026-12-20T01:20:00Z")
    assert MC.is_pregame({"lastUpdated": "2026-12-20T04:20Z"}, ko)        # es el kickoff en hora real
    assert not MC.is_pregame({"lastUpdated": "2026-12-20T05:30Z"}, ko)    # movimiento ya en juego
    assert not MC.is_pregame({}, ko)
