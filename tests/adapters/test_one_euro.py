import json
import math

import pytest

from tributaries_base.adapters.one_euro import SCHEMA, OneEuro
from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import ConfigError, parse_config


def euro(dimension: int = 1, **config) -> OneEuro:
    f = OneEuro(dimension)
    f.configure(parse_config(SCHEMA, json.dumps(config)))
    return f


class Reference:
    """The authors' Python reference, transcribed for one scalar."""

    def __init__(self, freq, mincutoff=1.0, beta=0.0, dcutoff=1.0):
        self.freq, self.mincutoff, self.beta, self.dcutoff = freq, mincutoff, beta, dcutoff
        self.x = self.dx = None
        self.lasttime = None

    def alpha(self, cutoff):
        te = 1.0 / self.freq
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / te)

    @staticmethod
    def low_pass(prev, value, alpha):
        return value if prev is None else alpha * value + (1.0 - alpha) * prev

    def filter(self, x, timestamp):
        if self.lasttime is not None and timestamp > self.lasttime:
            self.freq = 1.0 / (timestamp - self.lasttime)
        self.lasttime = timestamp
        dx = 0.0 if self.x is None else (x - self.x) * self.freq
        self.dx = self.low_pass(self.dx, dx, self.alpha(self.dcutoff))
        cutoff = self.mincutoff + self.beta * abs(self.dx)
        self.x = self.low_pass(self.x, x, self.alpha(cutoff))
        return self.x


def feed(f: OneEuro, samples, key="a"):
    return [f.transform(Snapshot(i, t, {key: v}))[key] for i, (t, v) in enumerate(samples)]


SAMPLES = [(0.1 * i + (0.01 if i % 3 == 0 else 0), (math.sin(i / 3) + (0.2 if i % 2 else -0.2),)) for i in range(40)]


@pytest.mark.parametrize("beta", [0.0, 0.007, 0.5])
def test_matches_the_reference_implementation(beta):
    ref = Reference(30.0, mincutoff=1.5, beta=beta, dcutoff=0.8)
    expected = [ref.filter(v[0], t) for t, v in SAMPLES]
    got = feed(euro(min_cutoff=1.5, beta=beta, d_cutoff=0.8), SAMPLES)
    assert [g[0] for g in got] == pytest.approx(expected, rel=1e-12)


def test_first_value_passes_through():
    assert feed(euro(2), [(0.0, (3.0, -4.0))]) == [(3.0, -4.0)]


def test_jitter_is_smoothed_and_a_constant_is_kept():
    out = feed(euro(), [(i / 60, (1.0 if i % 2 else -1.0,)) for i in range(120)])
    assert max(abs(v[0]) for v in out[60:]) < 0.2
    assert feed(euro(), [(i / 60, (5.0,)) for i in range(10)])[-1] == (5.0,)


def test_beta_reduces_lag_in_a_fast_move():
    ramp = [(i / 60, (10.0 * i / 60,)) for i in range(60)]
    slow = feed(euro(), ramp)[-1][0]
    fast = feed(euro(beta=1.0), ramp)[-1][0]
    target = ramp[-1][1][0]
    assert target - fast < (target - slow) / 4


def test_components_are_filtered_separately():
    f = euro(3, beta=0.1)
    samples = [(i / 30, (float(i), 0.0, -2.0 * i)) for i in range(10)]
    out = feed(f, samples)
    for axis in range(3):
        ref = Reference(30.0, beta=0.1)
        assert [v[axis] for v in out] == pytest.approx([ref.filter(v[axis], t) for t, v in samples])


def test_new_ids_start_fresh_and_missing_ids_are_forgotten():
    f = euro()
    f.transform(Snapshot(0, 0.0, {"a": (0.0,), "b": (0.0,)}))
    out = f.transform(Snapshot(1, 0.1, {"a": (10.0,), "c": (7.0,)}))
    assert out["c"] == (7.0,)
    assert 0.0 < out["a"][0] < 10.0
    assert f.transform(Snapshot(2, 0.2, {})) == {}
    assert f.transform(Snapshot(3, 0.3, {"a": (4.0,), "b": (2.0,)})) == {"a": (4.0,), "b": (2.0,)}


def test_pair_keys_each_get_their_own_filter():
    f = euro()
    f.transform(Snapshot(0, 0.0, {("a", "b"): (0.0,), ("b", "a"): (100.0,)}))
    out = f.transform(Snapshot(1, 0.1, {("a", "b"): (1.0,), ("b", "a"): (100.0,)}))
    assert 0.0 < out[("a", "b")][0] < 1.0
    assert out[("b", "a")] == (100.0,)


def test_reset_clears_state():
    f = euro()
    feed(f, [(0.0, (0.0,)), (0.1, (0.0,))])
    f.reset()
    assert f.transform(Snapshot(2, 0.2, {"a": (9.0,)})) == {"a": (9.0,)}


def test_configured_frequency_is_used_until_two_times_arrive():
    f = euro(frequency=10.0)
    feed(f, [(5.0, (0.0,))])
    ref = Reference(10.0)
    ref.filter(0.0, 5.0)
    # Same time again: no time step yet, so the configured frequency is used.
    assert f.transform(Snapshot(1, 5.0, {"a": (1.0,)}))["a"][0] == pytest.approx(ref.filter(1.0, 5.0))


def test_non_finite_inputs_pass_through_and_restart_that_component():
    f = euro(2)
    feed(f, [(0.0, (0.0, 0.0))])
    out = f.transform(Snapshot(1, 0.1, {"a": (math.inf, 1.0)}))
    assert out["a"][0] == math.inf and 0.0 < out["a"][1] < 1.0
    out = f.transform(Snapshot(2, 0.2, {"a": (3.0, 1.0)}))
    assert out["a"][0] == 3.0


def test_reconfiguring_keeps_state():
    f = euro()
    feed(f, [(0.0, (0.0,))])
    f.configure(parse_config(SCHEMA, json.dumps({"min_cutoff": 0.5})))
    assert 0.0 < f.transform(Snapshot(1, 0.1, {"a": (1.0,)}))["a"][0] < 1.0


@pytest.mark.parametrize(
    "text",
    ['{"min_cutoff": 0}', '{"d_cutoff": -1}', '{"frequency": 0}', '{"beta": -0.1}', '{"cutoff": 1}'],
)
def test_out_of_range_settings_are_rejected(text):
    with pytest.raises(ConfigError):
        parse_config(SCHEMA, text)


@pytest.mark.parametrize("text", ['{"beta": NaN}', '{"min_cutoff": Infinity}', '{"frequency": 1e400}'])
def test_non_finite_settings_are_rejected_and_old_config_kept(text):
    f = euro(beta=0.5)
    with pytest.raises(ValueError):
        f.configure(parse_config(SCHEMA, text))
    assert f.config["beta"] == 0.5
