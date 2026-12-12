from tributaries_base.gui.dots import Dots, DotsModel, factories


def test_ids_count_up_and_are_never_reused():
    model = DotsModel()
    a = model.add(0.1, 0.1)
    b = model.add(0.2, 0.2)
    model.remove(a)
    model.clear()
    c = model.add(0.3, 0.3)
    assert (a, b, c) == ("d1", "d2", "d3")
    assert model.positions() == {"d3": (0.3, 0.3)}


def test_moving_and_removing():
    model = DotsModel()
    dot = model.add(0.1, 0.1)
    model.move(dot, 0.5, 0.6)
    model.move("nobody", 0.9, 0.9)  # ignored
    assert model.positions() == {dot: (0.5, 0.6)}
    model.remove(dot)
    model.remove(dot)  # ignored
    assert model.positions() == {}


def test_hit_finds_the_newest_dot_within_the_radius():
    model = DotsModel()
    model.add(0.5, 0.5)
    newer = model.add(0.51, 0.5)
    assert model.hit(0.505, 0.5, 0.02) == newer
    assert model.hit(0.9, 0.9, 0.02) is None


def test_positions_is_a_copy():
    model = DotsModel()
    model.add(0.1, 0.1)
    model.positions().clear()
    assert len(model.positions()) == 1


def test_the_factory_outputs_positions():
    (spec,) = factories()
    assert spec.name == "dots"
    assert spec.output is not None and (spec.output.key_kind, spec.output.dimension) == ("single", 2)
    assert spec.input is None


def make_dots(pump) -> Dots:
    dots = Dots()
    dots.instance_id = "dots#1"
    dots.configure({"rate_hz": 30, "radius_px": 10})
    assert pump(lambda: dots._window is not None)
    window = dots._window
    assert window is not None
    window.top.geometry("400x400")
    assert pump(lambda: window.size == (400, 400))
    return dots


def click(window, x, y, gesture="<ButtonPress-1>"):
    window.canvas.event_generate(gesture, x=x, y=y)
    window.canvas.event_generate("<ButtonRelease-1>", x=x, y=y)


def test_the_window_adds_moves_and_deletes_dots(pump):
    dots = make_dots(pump)
    window = dots._window
    assert window is not None and window.top.title() == "dots#1"
    assert dots.produce(0) == {}

    click(window, 100, 200)
    assert pump(lambda: dots.produce(0) == {"d1": (0.25, 0.5)})

    # Drag it.
    window.canvas.event_generate("<ButtonPress-1>", x=102, y=198)
    window.canvas.event_generate("<B1-Motion>", x=300, y=100)
    window.canvas.event_generate("<ButtonRelease-1>", x=300, y=100)
    assert pump(lambda: dots.produce(0) == {"d1": (0.75, 0.25)})

    click(window, 40, 40)
    assert pump(lambda: set(dots.produce(0)) == {"d1", "d2"})

    window.canvas.event_generate("<Button-2>", x=300, y=100)  # right-click on macOS
    assert pump(lambda: set(dots.produce(0)) == {"d2"})

    dots.reset()
    assert dots.produce(0) == {}
    dots.close()
    assert pump(lambda: not window.top.winfo_exists())
