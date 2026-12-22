"""Расчёты только по проверенной схеме. Ни сети, ни состояния интерфейса."""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

from rules_schema import Component, Rounding, Rules, number


@dataclass(frozen=True)
class Scenario:
    score: Fraction
    raw: Fraction
    grade: Fraction | None  # При блокировке численный итог неизвестен.


def apply_rounding(score: Fraction, rounding: Rounding) -> Fraction:
    score = number(score)
    match rounding:
        case "arithmetic":
            return Fraction(floor(score + Fraction(1, 2)))
        case "floor":
            return Fraction(floor(score))
        case "ceil":
            return Fraction(ceil(score))
        case "none":
            return score
        case _:
            raise ValueError("Уточните способ округления.")


def check_blocking(rules: Rules) -> list[str]:
    return [
        c.name
        for c in rules.components
        if c.is_blocking and c.current_score is not None and c.current_score < c.min_required
    ]


def _check_known(rules: Rules) -> None:
    failed = check_blocking(rules)
    if failed:
        names = ", ".join(failed)
        raise ValueError(f"Не пройден порог по работам «{names}». Возможна ли пересдача?")


def _rate(rules: Rules, c: Component) -> Fraction:
    return rules.scale.max_grade * c.weight / (100 * c.max_score)


def _known_sum(rules: Rules) -> Fraction:
    return sum(
        (
            _rate(rules, c) * c.current_score
            for c in rules.components
            if c.current_score is not None
        ),
        Fraction(),
    )


def calculate_final_grade(rules: Rules) -> Fraction:
    _check_known(rules)
    if any(c.current_score is None for c in rules.components):
        raise ValueError("Какие баллы получены за оставшиеся работы?")
    return apply_rounding(_known_sum(rules), rules.rounding)


def calculate_max_grade(rules: Rules) -> Fraction:
    _check_known(rules)
    raw = _known_sum(rules) + sum(
        _rate(rules, c) * c.max_score for c in rules.components if c.current_score is None
    )
    return apply_rounding(raw, rules.rounding)


def _target(rules: Rules, target: Fraction | str | int) -> Fraction:
    value = number(target)
    if not 0 <= value <= rules.scale.max_grade:
        raise ValueError("Цель должна быть в пределах итоговой шкалы.")
    return value


def is_target_reachable(rules: Rules, target: Fraction | str | int) -> bool:
    return calculate_max_grade(rules) >= _target(rules, target)


def _remaining(rules: Rules) -> Component:
    _check_known(rules)
    pending = [c for c in rules.components if c.current_score is None]
    if len(pending) != 1:
        raise ValueError("Оставьте ровно одну работу без балла.")
    return pending[0]


def calculate_min_score(rules: Rules, target: Fraction | str | int) -> Fraction | None:
    c = _remaining(rules)
    goal = _target(rules, target)
    if calculate_max_grade(rules) < goal:
        return None

    base, rate, step = _known_sum(rules), _rate(rules, c), rules.scale.step
    # Ищем первый подходящий шаг. Так учитываются и строгая граница ceil,
    # и нулевой вес работы, и порог между двумя допустимыми баллами.
    low = ceil((c.min_required or Fraction()) / step)
    high = int(c.max_score / step)
    while low < high:
        mid = (low + high) // 2
        if apply_rounding(base + rate * step * mid, rules.rounding) >= goal:
            high = mid
        else:
            low = mid + 1
    return low * step


def generate_scenarios(
    rules: Rules, *, stride: int = 1, include: tuple[Fraction, ...] = ()
) -> list[Scenario]:
    c = _remaining(rules)
    base, rate, step = _known_sum(rules), _rate(rules, c), rules.scale.step
    last = int(c.max_score / step)
    if stride < 1:
        raise ValueError("Интервал таблицы должен быть положительным.")
    ticks = set(range(0, last + 1, stride)) | {last}
    if c.is_blocking:
        ticks.add(ceil(c.min_required / step))
    ticks.update(int(x / step) for x in include if 0 <= x <= c.max_score and x % step == 0)
    rows = []
    for i in sorted(ticks):
        score = i * step
        raw = base + rate * score
        blocked = c.is_blocking and score < c.min_required
        grade = None if blocked else apply_rounding(raw, rules.rounding)
        rows.append(Scenario(score, raw, grade))
    return rows
