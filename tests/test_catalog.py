import pytest

from tributaries_base.catalog import all_factories, select
from tributaries_base.plumbing import Host


def test_all_factories_are_valid_and_uniquely_named():
    specs = all_factories()
    Host(specs)  # checks names, schemas, and that each FactoryInfo passes protovalidate
    assert "random-walk" in {s.name for s in specs}


def test_select_by_exact_name_or_base_name():
    specs = all_factories()
    names = [s.name for s in select(specs, ["random-walk", "log", " "])]
    assert names[0] == "random-walk"
    assert set(names[1:]) == {s.name for s in specs if s.name.startswith("log/")}


def test_select_rejects_unknown_names():
    with pytest.raises(ValueError, match="Unknown factories: nope.*Available: .*random-walk"):
        select(all_factories(), ["nope"])


def test_base_name_does_not_match_a_longer_name():
    specs = all_factories()
    with pytest.raises(ValueError):
        select(specs, ["random"])  # not "random-walk"
