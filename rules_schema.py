"""Общий контракт для парсера, редактора и расчётов."""

import re
from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

Rounding = Literal["arithmetic", "floor", "ceil", "none"]


def number(value: object) -> Fraction:
    if isinstance(value, Fraction) or type(value) is int:
        return Fraction(value)
    if isinstance(value, str):
        s = value.strip().replace(",", ".")
        if len(s) <= 48 and re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\d+/[1-9]\d*)", s):
            return Fraction(s)
    raise ValueError("Введите целое число, десятичную дробь или дробь вида 1/3.")


Amount = Annotated[Fraction, BeforeValidator(number, json_schema_input_type=str)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ComponentDraft(Model):
    name: str
    weight: Amount | None
    max_score: Amount | None
    current_score: Amount | None
    min_required: Amount | None
    is_blocking: bool | None


class ScaleDraft(Model):
    max_grade: Amount | None
    step: Amount | None


class RulesDraft(Model):
    components: list[ComponentDraft]
    scale: ScaleDraft
    rounding: Rounding | None
    ambiguities: list[str]


class Component(Model):
    name: str = Field(min_length=1)
    weight: Amount
    max_score: Amount
    current_score: Amount | None = None
    min_required: Amount | None = None
    is_blocking: bool = False

    @model_validator(mode="after")
    def check_component(self) -> Self:
        if not 0 <= self.weight <= 100:
            raise ValueError("Вес должен быть от 0 до 100%.")
        if self.max_score <= 0:
            raise ValueError("Максимум за работу должен быть больше нуля.")
        if self.current_score is not None and not 0 <= self.current_score <= self.max_score:
            raise ValueError(f"Балл за работу «{self.name}» вне шкалы.")
        if self.is_blocking and self.min_required is None:
            raise ValueError(f"Какой порог у работы «{self.name}»?")
        if not self.is_blocking and self.min_required is not None:
            raise ValueError("Для работы с порогом включите блокировку или уберите порог.")
        if self.min_required is not None and not 0 <= self.min_required <= self.max_score:
            raise ValueError("Порог должен лежать в пределах шкалы работы.")
        return self


class Scale(Model):
    max_grade: Amount = Fraction(10)
    step: Amount = Fraction(1)

    @model_validator(mode="after")
    def check_scale(self) -> Self:
        if self.max_grade <= 0 or self.step <= 0:
            raise ValueError("Итоговый максимум и шаг должны быть положительными.")
        return self


class Rules(Model):
    components: list[Component] = Field(min_length=1)
    scale: Scale = Field(default_factory=Scale)
    rounding: Rounding
    ambiguities: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_rules(self) -> Self:
        if self.ambiguities:
            raise ValueError(self.ambiguities[0])
        if sum(c.weight for c in self.components) != 100:
            raise ValueError("Сумма весов должна быть равна 100%. Проверьте доли работ.")
        if len({c.name.casefold() for c in self.components}) != len(self.components):
            raise ValueError("У каждой работы должно быть своё название.")
        for c in self.components:
            if c.max_score % self.scale.step:
                raise ValueError(f"Максимум за «{c.name}» должен быть кратен шагу.")
            if c.current_score is not None and c.current_score % self.scale.step:
                raise ValueError(f"Балл за «{c.name}» должен быть кратен шагу.")
        return self
