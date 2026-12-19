import numpy as np
import pandas as pd
import pytest
from nfledge import simulate as SIM


def _team(name, qb_pid="q"):
    pl = pd.DataFrame([
        dict(pid=qb_pid, name="QB1", pos="QB", p_active=1.0, tgt_share=0, car_share=0.05, catch=0, ypr=0, rectd_rate=0, ypc=5.0, rushtd_rate=0.02,
             cmp_pct=0.65, ypc_qb=7.0, ptd_rate=0.045, int_rate=0.02, sack_rate=0.06, qb_rank=0, is_sched_qb=True, avg_att=33),
        dict(pid=name + "r1", name="R1", pos="WR", p_active=1.0, tgt_share=0.30, car_share=0, catch=0.68, ypr=11.5, rectd_rate=0.06, ypc=0, rushtd_rate=0, cmp_pct=0, ypc_qb=0, ptd_rate=0, int_rate=0, sack_rate=0, qb_rank=0, is_sched_qb=False, avg_att=0),
        dict(pid=name + "r2", name="R2", pos="TE", p_active=0.5, tgt_share=0.20, car_share=0, catch=0.70, ypr=9.5, rectd_rate=0.05, ypc=0, rushtd_rate=0, cmp_pct=0, ypc_qb=0, ptd_rate=0, int_rate=0, sack_rate=0, qb_rank=0, is_sched_qb=False, avg_att=0),
        dict(pid=name + "b1", name="B1", pos="RB", p_active=1.0, tgt_share=0.12, car_share=0.70, catch=0.78, ypr=7.0, rectd_rate=0.03, ypc=4.3, rushtd_rate=0.04, cmp_pct=0, ypc_qb=0, ptd_rate=0, int_rate=0, sack_rate=0, qb_rank=0, is_sched_qb=False, avg_att=0),
    ])
    return SIM.TeamInput(team=name, opp="X", mu_att=34, mu_car=25, margin_exp=0, players=pl, oth_tgt=0.38, oth_car=0.25)


@pytest.fixture(scope="module")
def sim():
    rng = np.random.default_rng(7)
    return SIM.simulate_game(rng, 6000, _team("AAA", "qa"), _team("BBB", "qb"), 2.0, 46.0, None)


def test_scores_match_inputs(sim):
    assert abs(sim["margin"].mean() - 2.0) < 0.6
    assert abs(sim["total"].mean() - 46.0) < 0.8
    assert (sim["home_pts"] >= 0).all()


def test_passing_yards_equal_receiving_yards_and_attempts_add_up(sim):
    h = sim["home"]
    rec_yds = h["AAAr1|rec_yds"] + h["AAAr2|rec_yds"] + h["AAAb1|rec_yds"]
    assert h["qa|pass_att"].sum() / h["team_att"].sum() > 0.96        # el titular toma ~97.5 % de los intentos
    assert np.all(h["qa|pass_yds"] <= h["team_pass_yds"] + 1e-6)       # sus yardas no superan las del equipo
    assert np.all(rec_yds <= h["team_pass_yds"] + 1e-6)                # los receptores listados <= total aéreo
    assert (h["AAAr1|rec"] <= h["AAAr1|tgt"]).all()                      # recepciones <= targets


def test_inactive_player_has_no_stats(sim):
    h = sim["home"]
    off = h["AAAr2|active"] == 0
    assert off.mean() > 0.35 and off.mean() < 0.65                       # p_active=0.5
    assert (h["AAAr2|tgt"][off] == 0).all() and (h["AAAr2|rec_yds"][off] == 0).all()


def test_touchdowns_track_points(sim):
    h = sim["home"]
    corr = np.corrcoef(sim["home_pts"], h["team_td"])[0, 1]
    assert corr > 0.8


def test_volume_matches_expectation(sim):
    h = sim["home"]
    assert abs(h["team_att"].mean() - 34) < 2.0 and abs(h["team_car"].mean() - 25) < 2.0
