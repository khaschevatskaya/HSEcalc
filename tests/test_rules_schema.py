from fractions import Fraction as F

import pytest
from pydantic import ValidationError

from rules_schema import Component, Rules, Scale


def test_exact_weights():
    rules = Rules(
        rounding="floor",
        components=[Component(name=n, weight="100/3", max_score=10) for n in "АБВ"],
    )
    assert rules.components[0].weight == F(100, 3)


@pytest.mark.parametrize(
    "fields",
    [
        {"weight": -1},
        {"current_score": 11},
        {"min_required": 3},
        {"is_blocking": True},
        {"is_blocking": True, "min_required": 12},
        {"current_score": 0.1},
        {"max_score": 0},
        {"name": "  "},
    ],
)
def test_bad_component(fields):
    with pytest.raises(ValidationError):
        Component(**({"name": "ДЗ", "weight": 100, "max_score": 10} | fields))


@pytest.mark.parametrize(
    "changes",
    [
        {"ambiguities": ["Как округлять?"]},
        {"rounding": None},
        {"scale": Scale(step="0.3")},
        {"scale": Scale(step=1)},
    ],
)
def test_incomplete_or_wrong_step(changes):
    fields = {
        "components": [Component(name="А", weight=100, max_score=10, current_score="7,5")],
        "rounding": "floor",
        "scale": Scale(step="0.5"),
    }
    with pytest.raises(ValidationError):
        Rules(**(fields | changes))


def test_unique_names():
    c = Component(name="ДЗ", weight=50, max_score=10)
    with pytest.raises(ValidationError):
        Rules(components=[c, c], rounding="floor")
