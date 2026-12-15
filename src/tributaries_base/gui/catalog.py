"""Every factory the GUI process offers."""

from __future__ import annotations

from ..plumbing import FactorySpec
from . import dots, pie, plot, timeseries


def all_factories() -> list[FactorySpec]:
    return [*dots.factories(), *plot.factories(), *timeseries.factories(), *pie.factories()]
