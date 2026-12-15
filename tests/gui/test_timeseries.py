import pytest

from tributaries_base.gui.timeseries import AxisFit, History, Timeseries, factories, nice_ticks, spread, y_range
from tributaries_base.plumbing import Snapshot


def of_type(canvas, kind: str) -> list[int]:
    return [i for i in canvas.find_all() if canvas.type(i) == kind]

CONFIG = {"window_s": 10, "y_min": None, "y_max": None, "line_px": 2, "labels": True}


def test_history_splits_a_line_where_an_id_was_missing():
    h = History()
    h.add(0.0, {"a": 1.0, "b": 5.0})
    h.add(1.0, {"a": 2.0})
    h.add(2.0, {"a": 3.0, "b": 6.0})
    assert h.segments("a") == [[(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)]]
    assert h.segments("b") == [[(0.0, 5.0)], [(2.0, 6.0)]]
    assert h.is_open("b")


def test_history_prunes_to_the_window_keeping_one_point_before_it():
    h = History()
    for t in range(10):
        h.add(float(t), {"a": float(t)})
    h.prune(now=9.0, keep_s=3.0)
    assert h.segments("a") == [[(5.0, 5.0), (6.0, 6.0), (7.0, 7.0), (8.0, 8.0), (9.0, 9.0)]]


def test_history_forgets_an_id_once_its_line_scrolls_off():
    h = History()
    h.add(0.0, {"a": 1.0})
    h.add(1.0, {})
    h.prune(now=100.0, keep_s=10.0)
    assert h.ids() == []
    assert h.value_range() is None


def test_axis_grows_at_once_and_shrinks_slowly():
    fit = AxisFit()
    assert fit.update((0.0, 10.0), 0.0) == (0.0, 10.0)
    assert fit.update((0.0, 20.0), 0.1) == (0.0, 20.0)
    lo, hi = fit.update((0.0, 10.0), 0.1)
    assert 19.0 < hi < 20.0
    for _ in range(1000):
        lo, hi = fit.update((0.0, 10.0), 0.1)
    assert hi == pytest.approx(10.0, abs=1e-6)


def test_y_range_pads_fits_and_respects_configured_ends():
    assert y_range(0.0, 100.0, None, None) == (-5.0, 105.0)
    assert y_range(0.0, 100.0, 0.0, None) == (0.0, 105.0)
    assert y_range(0.0, 100.0, None, 50.0) == (-5.0, 50.0)
    lo, hi = y_range(7.0, 7.0, None, None)
    assert lo < 7.0 < hi
    lo, hi = y_range(-3.0, -1.0, 0.0, None)
    assert (lo, hi) == (0.0, 1.0)


def test_spread_moves_overlapping_labels_apart():
    out = spread([(100.0, 0.0, "b"), (100.0, 0.0, "a"), (300.0, 0.0, "c")], 14)
    ys = {text: y for y, _, text in out}
    assert ys["b"] - ys["a"] == 14
    assert ys["a"] < 100 < ys["b"]
    assert spread([], 14) == []


def test_nice_ticks():
    assert nice_ticks(0.0, 100.0) == [0.0, 20.0, 40.0, 60.0, 80.0, 100.0]
    assert nice_ticks(-0.3, 0.3)[0] >= -0.3


def test_the_factory_takes_one_number():
    (spec,) = factories()
    assert spec.name == "timeseries/single/1"
    assert spec.input is not None and spec.input.dimension == 1
    assert spec.output is None


def test_crossed_y_ends_are_rejected():
    ts = Timeseries.__new__(Timeseries)  # no window needed to check configuration
    ts.config = {}
    with pytest.raises(ValueError):
        Timeseries.configure(ts, {**CONFIG, "y_min": 5, "y_max": 1})


def test_the_window_draws_lines(pump):
    ts = Timeseries()
    ts.instance_id = "timeseries#1"
    ts.configure(CONFIG)
    assert pump(lambda: ts._window is not None)
    window = ts._window
    assert window is not None and window.top.title() == "timeseries#1"

    ts.consume(Snapshot(1, 0, {"w1": (1.0,), "w2": (2.0,)}))
    assert pump(lambda: window.history.ids() == ["w1", "w2"])
    ts.consume(Snapshot(2, 0, {"w1": (3.0,), "w2": (1.0,)}))
    assert pump(lambda: len(window.history.segments("w1")[0]) == 2)
    assert pump(lambda: len(of_type(window.canvas, "line")) > 2)

    ts.reset()
    assert pump(lambda: window.history.ids() == [])
    ts.close()
    assert pump(lambda: not window.top.winfo_exists())
