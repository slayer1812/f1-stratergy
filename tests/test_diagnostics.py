import numpy as np

from f1strat.diagnostics import divergence_report, ess_bulk, split_rhat, summary_table


def test_iid_draws_look_healthy():
    x = np.random.default_rng(0).normal(size=(4, 1000))
    assert 0.99 < split_rhat(x) < 1.02
    assert ess_bulk(x) > 2500


def test_autocorrelated_chain_has_low_ess():
    rng = np.random.default_rng(1)
    x = np.zeros((4, 1000))
    for t in range(1, 1000):
        x[:, t] = 0.9 * x[:, t - 1] + rng.normal(size=4)
    assert ess_bulk(x) < 800     # theory: about 4000 * (1 - 0.9) / (1 + 0.9) = 210


def test_chains_that_disagree_give_large_rhat():
    x = np.random.default_rng(2).normal(size=(4, 500)) + np.array([[0], [0], [3], [3]])
    assert split_rhat(x) > 1.1


class FakeIdata(dict):
    """Minimal stand-in for an InferenceData / DataTree container."""


def test_summary_table_handles_scalars_and_vectors():
    rng = np.random.default_rng(3)
    idata = FakeIdata(posterior={"a": rng.normal(size=(2, 200)), "b": rng.normal(size=(2, 200, 3))})
    t = summary_table(idata, ["a", "b"])
    assert list(t.index) == ["a", "b[0]", "b[1]", "b[2]"]
    assert {"mean", "sd", "q3%", "q97%", "r_hat", "ess"} <= set(t.columns)


def test_divergence_report_points_at_the_funnel_parameter(capsys):
    rng = np.random.default_rng(4)
    sd = np.exp(rng.normal(size=(2, 500)))
    diverging = sd < np.quantile(sd, 0.05)            # divergences only when sd is tiny
    idata = FakeIdata(posterior={"sd_x": sd, "other": rng.normal(size=(2, 500))},
                      sample_stats={"diverging": diverging})
    divergence_report(idata, ["sd_x", "other"])
    lines = capsys.readouterr().out.splitlines()
    first = [ln for ln in lines if ln.startswith("  ")][0]
    assert first.split()[0] == "sd_x" and float(first.split()[1]) < -1


def test_divergence_report_with_no_divergences(capsys):
    idata = FakeIdata(posterior={"a": np.ones((2, 10))}, sample_stats={"diverging": np.zeros((2, 10), bool)})
    divergence_report(idata, ["a"])
    assert "No divergent" in capsys.readouterr().out
