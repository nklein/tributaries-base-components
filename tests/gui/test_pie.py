import pytest

from tributaries_base.gui.pie import Pie, Slices, factories
from tributaries_base.plumbing import Snapshot


def of_type(canvas, kind: str) -> list[int]:
    return [i for i in canvas.find_all() if canvas.type(i) == kind]


def test_slices_are_shares_in_id_order():
    s = Slices()
    s.set({"b": 3.0, "a": 1.0})
    s.ease(1.0, 0.0)
    assert s.angles() == [("a", 0.0, 90.0), ("b", 90.0, 270.0)]
    assert s.total == 4.0


def test_negative_values_count_as_zero():
    s = Slices()
    s.set({"a": -5.0, "b": 2.0})
    s.ease(1.0, 0.0)
    assert [(i, e) for i, _, e in s.angles()] == [("a", 0.0), ("b", 360.0)]


def test_slices_ease_and_gone_ids_shrink_away():
    s = Slices()
    s.set({"a": 1.0, "b": 1.0})
    s.ease(10.0, 0.3)
    s.set({"a": 1.0})
    s.ease(0.1, 0.3)
    assert "b" in s.shown and 0 < s.shown["b"] < 0.5
    s.ease(10.0, 0.3)
    assert "b" not in s.shown
    assert s.angles() == [("a", 0.0, pytest.approx(360.0))]


def test_all_zeros_shows_nothing():
    s = Slices()
    s.set({"a": 0.0})
    s.ease(10.0, 0.0)
    assert s.angles() == []


def test_the_factory_takes_one_number():
    (spec,) = factories()
    assert spec.name == "pie/single/1"
    assert spec.input is not None and spec.input.dimension == 1


def test_the_window_draws_slices(pump):
    pie = Pie()
    pie.instance_id = "pie#1"
    pie.configure({"smooth_s": 0, "labels": True, "total": True})
    assert pump(lambda: pie._window is not None)
    window = pie._window
    assert window is not None

    pie.consume(Snapshot(1, 0, {"w1": (1.0,), "w2": (3.0,)}))
    assert pump(lambda: len(of_type(window.canvas, "arc")) == 2)
    pie.consume(Snapshot(2, 0, {"w1": (1.0,)}))
    assert pump(lambda: len(of_type(window.canvas, "oval")) == 1)
    pie.consume(Snapshot(3, 0, {}))
    assert pump(lambda: not of_type(window.canvas, "oval") and not of_type(window.canvas, "arc"))

    pie.close()
    assert pump(lambda: not window.top.winfo_exists())
