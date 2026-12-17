from tributaries_base.catalog import select
from tributaries_base.gui.catalog import all_factories
from tributaries_base.plumbing import Host

PLAIN = ["dots", "plot", "timeseries/single/1", "pie/single/1"]


def test_every_gui_factory_has_a_plain_and_a_python_name():
    assert [s.name for s in all_factories()] == [n for name in PLAIN for n in (name, "python/" + name)]


def test_the_two_names_describe_the_same_factory():
    by_name = {s.name: s for s in all_factories()}
    for name in PLAIN:
        plain, python = by_name[name], by_name["python/" + name]
        assert (python.description, python.input, python.output, python.config_schema) == (
            plain.description,
            plain.input,
            plain.output,
            plain.config_schema,
        )


def test_one_host_serves_both_names():
    Host(all_factories())  # checks names are unique, schemas, and each FactoryInfo


def test_only_python_selects_every_python_name():
    assert [s.name for s in select(all_factories(), ["python"])] == ["python/" + n for n in PLAIN]
