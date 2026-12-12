import pytest

from tributaries_base.gui.view import color_for, to_pixels, to_unit


def test_the_longer_side_spans_zero_to_one():
    assert to_unit(800, 300, 800, 600) == (1.0, 0.375)
    assert to_unit(300, 800, 600, 800) == (0.375, 1.0)
    assert to_pixels(0.5, 0.5, 800, 600) == (400.0, 400.0)  # below the bottom edge: off screen


def test_pixels_and_units_round_trip():
    assert to_pixels(*to_unit(123, 45, 640, 480), 640, 480) == (123.0, 45.0)


def test_an_empty_window_does_not_divide_by_zero():
    assert to_unit(0, 0, 0, 0) == (0.0, 0.0)


def test_each_id_keeps_its_color():
    assert color_for("w1") == color_for("w1")
    assert color_for("w1") != color_for("w2")
    assert color_for("w1").startswith("#") and len(color_for("w1")) == 7


# The same IDs and colors as ColorTests.swift in tributaries-metronome-av, and
# the README example in tributaries-proto: change all of them together.
@pytest.mark.parametrize(("entity_id", "color"), [("d1", "#f28f55"), ("w1", "#89f255"), ("w2", "#55d8f2")])
def test_colors_match_the_other_components(entity_id, color):
    assert color_for(entity_id) == color
