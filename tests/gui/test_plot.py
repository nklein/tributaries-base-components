from tributaries_base.gui.plot import Plot, Trails, factories
from tributaries_base.plumbing import Snapshot


def test_trails_keep_recent_points_and_forget_ids_that_leave():
    trails = Trails()
    trails.add(0.0, {"a": (0.1, 0.1), "b": (0.5, 0.5)})
    trails.add(1.0, {"a": (0.2, 0.2), "b": (0.6, 0.6)})
    trails.add(2.0, {"a": (0.3, 0.3)})
    assert trails.path("a") == [(0.1, 0.1), (0.2, 0.2), (0.3, 0.3)]
    assert trails.path("b") == []

    trails.prune(now=2.0, keep_s=1.0)
    assert trails.path("a") == [(0.2, 0.2), (0.3, 0.3)]


def test_pruning_keeps_the_latest_point():
    trails = Trails()
    trails.add(0.0, {"a": (0.1, 0.1)})
    trails.prune(now=100.0, keep_s=0.0)
    assert trails.path("a") == [(0.1, 0.1)]


def test_the_factory_takes_positions():
    (spec,) = factories()
    assert spec.name == "plot"
    assert spec.input is not None and (spec.input.key_kind, spec.input.dimension) == ("single", 2)
    assert spec.output is None


def test_the_window_draws_each_frame(pump):
    plot = Plot()
    plot.instance_id = "plot#1"
    plot.configure({"radius_px": 6, "trail_s": 1, "labels": True})
    assert pump(lambda: plot._window is not None)
    window = plot._window
    assert window is not None and window.top.title() == "plot#1"

    plot.consume(Snapshot(seq=1, time=0, entries={"w1": (0.1, 0.2), "w2": (0.5, 0.5)}))
    assert pump(lambda: window._positions == {"w1": (0.1, 0.2), "w2": (0.5, 0.5)})
    # Two dots and two labels.
    assert pump(lambda: len(window.canvas.find_all()) == 4)

    plot.consume(Snapshot(seq=2, time=0, entries={"w1": (0.2, 0.2)}))
    assert pump(lambda: window.trails.path("w1") == [(0.1, 0.2), (0.2, 0.2)])
    assert pump(lambda: len(window.canvas.find_all()) == 3)  # a trail, a dot, and a label

    plot.consume(Snapshot(seq=3, time=0, entries={}))
    assert pump(lambda: window.canvas.find_all() == ())  # nobody: an empty plot

    plot.close()
    assert pump(lambda: not window.top.winfo_exists())
