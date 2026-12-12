import json
import logging

from tributaries_base.plumbing import Snapshot
from tributaries_base.plumbing.config import parse_config
from tributaries_base.sinks.log import SCHEMA, Log, factories, format_frame


def sink(**config) -> Log:
    s = Log()
    s.configure(parse_config(SCHEMA, json.dumps(config)))
    return s


def test_format_single_and_pairs():
    assert format_frame(Snapshot(3, 0.0, {"b": (2.0, 0.5), "a": (1.0, 1.0)}), 10) == (
        "seq=3 2 entries: a=(1, 1) b=(2, 0.5)"
    )
    assert format_frame(Snapshot(4, 0.0, {("a", "b"): (0.25,)}), 10, "dist") == "dist seq=4 1 entries: a~b=(0.25)"


def test_format_limits_entries():
    frame = Snapshot(1, 0.0, {f"k{i}": (float(i),) for i in range(5)})
    assert format_frame(frame, 2) == "seq=1 5 entries: k0=(0) k1=(1) ... and 3 more"


def test_format_empty_frame():
    assert format_frame(Snapshot(9, 0.0, {}), 10) == "seq=9 0 entries:"


def test_logs_at_most_once_per_interval(caplog):
    s = sink(interval_s=60)
    with caplog.at_level(logging.INFO, logger="tributaries.log"):
        for seq in range(5):
            s.consume(Snapshot(seq, 0.0, {"a": (1.0,)}))
    assert len(caplog.records) == 1


def test_interval_zero_logs_every_frame(caplog):
    s = sink(interval_s=0)
    with caplog.at_level(logging.INFO, logger="tributaries.log"):
        for seq in range(5):
            s.consume(Snapshot(seq, 0.0, {"a": (1.0,)}))
    assert len(caplog.records) == 5


def test_variants_have_no_output():
    specs = factories({"single": [1, 2], "asymmetric": [1]})
    assert [s.name for s in specs] == ["log/single/1", "log/single/2", "log/asymmetric/1"]
    assert all(s.output is None for s in specs)
