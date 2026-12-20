import numpy as np
import pandas as pd

from nfledge import recalibrate as RC


def test_fit_and_remap_remove_a_known_bias_and_keep_order():
    rng = np.random.default_rng(0)
    # realidad = Normal(12, 3); el modelo cree que es Normal(10, 3): proyecta por debajo
    y = rng.normal(12, 3, 6000)
    x_model = rng.normal(10, 3, 200_000)
    pit = np.array([(x_model < v).mean() for v in y])
    cal = RC.fit(pd.DataFrame({"stat": "rec", "mean": 10 + rng.normal(0, 0.1, len(y)), "pit": pit}))
    sims = rng.normal(10, 3, 20_000)
    new = RC.remap(sims, RC.pit_map(cal, "rec", 10.0), rng)
    assert abs(np.median(new) - 12) < 0.25
    assert np.all(np.diff(new[np.argsort(sims)]) >= 0)          # mismo orden → mismas correlaciones


def test_unbiased_stat_and_missing_file(tmp_path):
    assert RC.pit_map({}, "pass_yds", 200.0) is None
    assert RC.load(tmp_path / "no_existe.json") == {}
