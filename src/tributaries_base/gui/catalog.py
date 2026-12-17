"""Every factory the GUI process offers."""

from __future__ import annotations

from dataclasses import replace

from ..plumbing import FactorySpec
from . import dots, pie, plot, timeseries

#: Each GUI factory is also registered under this prefix, such as "python/dots", so
#: the control plane can ask for this one in particular. Other implementations, such
#: as the Swift one, register the plain names too, with their own prefix.
PREFIX = "python/"


def all_factories() -> list[FactorySpec]:
    """Each GUI factory twice: under its plain name, and with the `python/` prefix."""
    plain = [*dots.factories(), *plot.factories(), *timeseries.factories(), *pie.factories()]
    return [s for spec in plain for s in (spec, replace(spec, name=PREFIX + spec.name))]
