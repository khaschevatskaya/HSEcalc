from fractions import Fraction as F

import pytest
from pydantic import ValidationError

from calculator import (
    apply_rounding,
    calculate_final_grade,
    calculate_max_grade,
    calculate_min_score,
    check_blocking,
    generate_scenarios,
    is_target_reachable,
)
from rules_schema import Component, Rules, Scale


def homework(rounding="arithmetic", step=1):
    tasks = [
        Component(name=f"ДЗ {i}", weight=15, max_score=10, current_score=score)
        for i, score in enumerate([9, 9, 8, 10, 9], 1)
    ]
    tasks.append(Component(name="Проект", weight=25, max_score=10))
    return Rules(components=tasks, rounding=rounding, scale=Scale(step=step))


def exam(threshold=None, score=None, step=1):
    return Rules(
        rounding="arithmetic",
        scale=Scale(step=step),
        components=[
            Component(name="Проект", weight=70, max_score=10, current_score=10),
            Component(
                name="Экзамен",
                weight=30,
                max_score=10,
                current_score=score,
                is_blocking=threshold is not None,
                min_required=threshold,
            ),
        ],
    )


@pytest.mark.parametrize("target, needed", [(8, 3), (9, 7), (10, None), (7, 0), (0, 0)])
def test_project(target, needed):
    assert calculate_min_score(homework(), target) == needed


def test_maximum_and_unreachable():
    assert calculate_max_grade(homework()) == 9
    assert not is_target_reachable(homework(), 10)
    assert is_target_reachable(homework(), 9)


@pytest.mark.parametrize("threshold, wanted", [(None, 2), (4, 4), (0, 2)])
def test_exam(threshold, wanted):
    assert calculate_min_score(exam(threshold), 8) == wanted


def test_blocking_even_if_grade_is_already_enough():
    assert calculate_min_score(exam(4), 6) == 4


def test_fractional_threshold_rounds_to_next_step():
    assert calculate_min_score(exam("4,1", step="0,5"), 8) == F(9, 2)


@pytest.mark.parametrize(
    "mode, step, needed",
    [
        ("floor", 1, 5),
        ("ceil", 1, 2),
        ("ceil", "0.5", F(3, 2)),
        ("none", "0.1", 5),
        ("arithmetic", "0.1", 3),
    ],
)
def test_modes(mode, step, needed):
    assert calculate_min_score(homework(mode, step), 8) == needed


def test_fractional_minimum():
    assert calculate_min_score(exam(step="0.1"), 8) == F(17, 10)
    assert calculate_min_score(homework("none", "0.1"), "7.125") == F(3, 2)


def test_half_up_even_and_odd():
    assert apply_rounding(F(13, 2), "arithmetic") == 7
    assert apply_rounding(F(15, 2), "arithmetic") == 8
    assert apply_rounding(F(15, 2), "none") == F(15, 2)


def test_weight_sum_must_be_100():
    with pytest.raises(ValidationError, match="100%"):
        Rules(rounding="floor", components=[Component(name="ДЗ", weight=99, max_score=10)])


def test_scenarios():
    rows = generate_scenarios(homework())
    assert len(rows) == 11
    assert rows[0].raw == F(27, 4)
    assert [r.grade for r in rows] == [7, 7, 7, 8, 8, 8, 8, 9, 9, 9, 9]
    assert rows[-1].raw == F(37, 4)
    assert generate_scenarios(exam(4))[3].grade is None


def test_failed_block():
    rules = exam(4, score=3)
    assert check_blocking(rules) == ["Экзамен"]
    with pytest.raises(ValueError, match="Экзамен"):
        calculate_final_grade(rules)
    with pytest.raises(ValueError, match="Экзамен"):
        calculate_max_grade(rules)


def test_zero_is_a_known_score():
    assert calculate_final_grade(exam(score=0)) == 7
    with pytest.raises(ValueError):
        calculate_min_score(exam(score=0), 8)


def test_mixed_scales():
    rules = Rules(
        rounding="none",
        components=[
            Component(name="ДЗ", weight=50, max_score=20, current_score=16),
            Component(name="Экзамен", weight=50, max_score=100),
        ],
    )
    assert calculate_min_score(rules, 8) == 80
    assert calculate_max_grade(rules) == 9


def test_zero_weight_block():
    rules = Rules(
        rounding="floor",
        components=[
            Component(name="Тест", weight=100, max_score=10, current_score=7),
            Component(name="Допуск", weight=0, max_score=10, is_blocking=True, min_required=4),
        ],
    )
    assert calculate_min_score(rules, 7) == 4
    assert calculate_min_score(rules, 8) is None


def test_several_open_scores():
    rules = Rules(
        rounding="floor",
        components=[Component(name=name, weight=50, max_score=10) for name in ("А", "Б")],
    )
    assert calculate_max_grade(rules) == 10
    with pytest.raises(ValueError):
        calculate_min_score(rules, 9)
    with pytest.raises(ValueError):
        calculate_final_grade(rules)
