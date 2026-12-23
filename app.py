"""Одностраничный интерфейс HSE Score."""

from fractions import Fraction
from html import escape
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from pydantic import ValidationError

from calculator import (
    calculate_final_grade,
    calculate_max_grade,
    calculate_min_score,
    check_blocking,
    generate_scenarios,
)
from parser import EXAMPLES, ParserError, demo_rules, example_text, parse_rules
from rules_schema import ComponentDraft, Rules, RulesDraft, ScaleDraft, number

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
ROUNDING = {
    "arithmetic": "Арифметическое",
    "floor": "Вниз",
    "ceil": "Вверх",
    "none": "Без округления",
}
DEMO_SCORES = [
    dict(zip(("ДЗ 1", "ДЗ 2", "ДЗ 3", "ДЗ 4", "ДЗ 5"), ("9", "9", "8", "10", "9"))),
    {"Проект": "10"},
    {"Работа 1": "8", "Работа 2": "9"},
]
state = st.session_state


def fmt(value: Fraction | int | None) -> str:
    """Конечные дроби пишем с запятой, периодические сохраняем как p/q."""
    if value is None:
        return ""
    value = Fraction(value)
    d, places = value.denominator, 0
    while d > 1 and (d % 2 == 0 or d % 5 == 0):
        d //= 10 if d % 10 == 0 else (2 if d % 2 == 0 else 5)
        places += 1
    if d != 1 or not places:
        return str(value)
    digits = str(int(abs(value) * 10**places)).zfill(places + 1)
    return ("-" if value < 0 else "") + digits[:-places] + "," + digits[-places:]


def show_error(exc: ValidationError) -> None:
    for error in exc.errors():
        loc = error["loc"]
        prefix = f"Строка {loc[1] + 1}. " if len(loc) > 1 and isinstance(loc[1], int) else ""
        msg = error.get("ctx", {}).get("error")
        st.error(prefix + str(msg or "Проверьте заполнение всех обязательных полей."))


def reset(draft: RulesDraft | None) -> None:
    state.draft = draft
    state.confirmed = None
    state.rev = state.get("rev", 0) + 1


def blank_rules() -> RulesDraft:
    return RulesDraft(
        components=[
            ComponentDraft(
                name="",
                weight=None,
                max_score=10,
                current_score=None,
                is_blocking=False,
                min_required=None,
            )
            for _ in range(2)
        ],
        scale=ScaleDraft(max_grade=10, step=1),
        rounding=None,
        ambiguities=[],
    )


def source() -> None:
    mode = st.segmented_control(
        "Источник правил",
        ["Демо", "Текст с ИИ", "Вручную"],
        default="Демо",
        key="mode",
        label_visibility="collapsed",
    )
    if mode is None:
        st.info("Выберите способ ввода правил.")
        st.stop()
    index = None
    if mode == "Демо":
        index = EXAMPLES.index(
            st.selectbox("Пример дисциплины", EXAMPLES, key="example", label_visibility="collapsed")
        )
    if state.get("source_id") != (mode, index):
        state.source_id = (mode, index)
        state.scores = DEMO_SCORES[index].copy() if index is not None else {}
        reset(
            demo_rules(index) if index is not None else blank_rules() if mode == "Вручную" else None
        )
    if mode == "Демо" and state.confirmed is None:
        with st.expander("Текст примера · правила заполнены без ИИ"):
            st.write(example_text(index))
    if mode == "Текст с ИИ" and state.confirmed is None:
        text = st.text_area(
            "Правила оценивания из программы дисциплины",
            key="course_text",
            value=state.get("last_text", ""),
            height="content",
            max_chars=20000,
            placeholder="Например, экзамен даёт половину оценки…",
        )
        if state.get("last_text") != text:
            state.last_text = text
            state.scores = {}
            reset(None)
        st.caption(
            "В Anthropic отправляется только этот текст. Уберите из него персональные данные."
        )
        if st.button("Извлечь правила", type="primary"):
            reset(None)
            try:
                with st.spinner("Извлекаем правила…"):
                    state.draft = parse_rules(text)
            except ParserError as exc:
                st.error(str(exc))


def table_rows(draft: RulesDraft) -> list[dict]:
    return [
        {
            "name": c.name,
            "weight": fmt(c.weight),
            "max_score": fmt(c.max_score),
            "blocking": {True: "Да", False: "Нет", None: "Уточнить"}[c.is_blocking],
            "minimum": fmt(c.min_required),
        }
        for c in (draft.components or blank_rules().components)
    ]


def read_rows(rows: list[dict]) -> list[dict]:
    result = []
    for i, row in enumerate(rows, 1):
        name = (row.get("name") or "").strip()
        if not name:
            raise ValueError(f"Как называется работа в строке {i}?")
        if not row.get("weight") or not row.get("max_score"):
            raise ValueError(f"Уточните вес и максимум за «{name}».")
        if row.get("blocking") not in ("Да", "Нет"):
            raise ValueError(f"Является ли работа «{name}» блокирующей?")
        result.append(
            {
                "name": name,
                "weight": row["weight"],
                "max_score": row["max_score"],
                "is_blocking": row["blocking"] == "Да",
                "min_required": row.get("minimum") or None,
            }
        )
    if not result:
        raise ValueError("Добавьте хотя бы одну работу.")
    return result


def edit_rules(draft: RulesDraft) -> None:
    st.subheader("1. Проверьте правила")
    for question in draft.ambiguities:
        st.warning(escape(question))
    if any("не поддерживается" in q.casefold() for q in draft.ambiguities):
        st.info("Эта формула выходит за рамки взвешенной суммы. Уточните её у преподавателя.")
        return
    st.caption(
        "Отредактируйте ячейки двойным щелчком. Новую работу можно добавить в нижней строке."
    )
    config = st.column_config
    rows = st.data_editor(
        table_rows(draft),
        hide_index=True,
        num_rows="dynamic",
        width="stretch",
        height="content",
        key=f"rules_{state.rev}",
        column_config={
           "name": config.TextColumn("Работа", width="medium"),
           "weight": config.TextColumn("Вес, %", width="small"),
           "max_score": config.TextColumn("Макс.", width="small"),
           "blocking": config.SelectboxColumn(
               "Блок.", width="small", options=["Нет", "Да", "Уточнить"], default="Нет",
               help="Да, если без этой работы нельзя получить зачёт.",
           ),
           "minimum": config.TextColumn(
               "Порог", width="small", help="Только для блокирующих работ."
           ),
        },
    )
    try:
        total = sum(number(r["weight"]) for r in rows if r.get("weight"))
        st.caption(f"Сумма весов — {fmt(total)}% из 100%")
    except ValueError:
        st.warning("Укажите веса числами, например 15 или 100/3.")
    a, b, c = st.columns([1, 1, 2])
    maximum = a.text_input(
        "Итоговый максимум", fmt(draft.scale.max_grade) or "10", key=f"max_{state.rev}"
    )
    step = b.text_input("Шаг работ", fmt(draft.scale.step) or "1", key=f"step_{state.rev}")
    mode = c.selectbox(
        "Округление итога",
        list(ROUNDING),
        index=list(ROUNDING).index(draft.rounding) if draft.rounding else None,
        format_func=ROUNDING.get,
        placeholder="Выберите способ",
        key=f"round_{state.rev}",
    )
    if draft.ambiguities:
        answered = st.checkbox(
            "Я уточнил вопросы выше и проверил значения в таблице.", key=f"answered_{state.rev}"
        )
    else:
        answered = True
    if st.button("Подтвердить правила", type="primary", key="confirm"):
        try:
            components = read_rows(rows)
            if mode is None:
                raise ValueError("Как округляется итоговая оценка?")
            if not answered:
                raise ValueError("Проверьте уточнения и отметьте, что вопросы решены.")
            state.confirmed = Rules(
                components=components, rounding=mode, scale={"max_grade": maximum, "step": step}
            )
        except ValidationError as exc:
            show_error(exc)
        except ValueError as exc:
            st.warning(str(exc))
        else:
            st.rerun()


def set_scores(rules: Rules, values: dict) -> Rules:
    data = rules.model_dump()
    for c in data["components"]:
        if c["name"] in values:
            value = values[c["name"]]
            c["current_score"] = None if value == "" else value
    return Rules.model_validate(data)


def inputs(rules: Rules) -> Rules:
    a, b = st.columns([3, 1])
    a.subheader("2. Введите текущие баллы")
    a.caption(
        f"Вес работ — 100%  ·  Шаг — {fmt(rules.scale.step)}  ·  "
        f"Округление — {ROUNDING[rules.rounding].lower()}"
    )
    if b.button("Изменить правила", key="edit"):
        reset(RulesDraft.model_validate(rules.model_dump()))
        st.rerun()
    st.caption(
        "Пустое поле означает, что работа ещё не оценена. Ноль считается полученной оценкой."
    )
    for i, c in enumerate(rules.components):
        if i % 3 == 0:
            columns = st.columns(3)
        label = f"{c.name} · из {fmt(c.max_score)}"
        if c.is_blocking:
            label += f" · порог {fmt(c.min_required)}"
        state.scores[c.name] = (
            columns[i % 3]
            .text_input(
                label,
                value=state.scores.get(c.name, ""),
                key=f"score_{state.rev}_{i}",
                placeholder="Ещё нет",
                max_chars=48,
            )
            .strip()
        )
    return set_scores(rules, state.scores)


def slider(label: str, high: Fraction, step: Fraction, start: Fraction, key: str) -> Fraction:
    # Строки в интерфейсе позволяют обойти преобразование дробных баллов во float.
    ticks = int(high / step)
    if ticks > 1000 or high % step:
        value = number(st.text_input(label, value=fmt(start), key=key))
        if not 0 <= value <= high or value % step:
            raise ValueError(f"Допустимы значения от 0 до {fmt(high)} с шагом {fmt(step)}.")
        return value
    options = [fmt(i * step) for i in range(ticks + 1)]
    return number(st.select_slider(label, options, value=fmt(start), key=key))


def choose_target(rules: Rules) -> Fraction:
    maximum = rules.scale.max_grade
    start = min(Fraction(8), maximum)
    if rules.rounding == "none" or maximum.denominator != 1:
        target = number(
            st.text_input("Цель · итоговая оценка не ниже", fmt(start), key=f"goal_{state.rev}")
        )
        if not 0 <= target <= maximum:
            raise ValueError(f"Цель должна быть от 0 до {fmt(maximum)}.")
        return target
    return slider(
        "Цель · итоговая оценка не ниже", maximum, Fraction(1), start, f"goal_{state.rev}"
    )


def result_card(
    name: str, needed: Fraction | None, goal: Fraction, maximum: Fraction, note: str
) -> None:
    minimum = "—" if needed is None else fmt(needed)
    status = "Цель недостижима" if needed is None else "Цель достижима"
    css = "no" if needed is None else "yes"
    st.html(f"""
        <div class="summary"><div class="stats">
          <div><small>Минимум · {escape(name)}</small><b>{minimum}</b></div>
          <div><small>Цель</small><b>{fmt(goal)}</b></div>
          <div><small>Максимальный итог</small><b>{fmt(maximum)}</b></div>
        </div><div class="note"><strong class="{css}">{status}.</strong> {escape(note)}</div></div>
    """)


def results(rules: Rules) -> None:
    failed = check_blocking(rules)
    if failed:
        st.warning(
            "Не пройден обязательный порог. Возможна ли пересдача по работам "
            + ", ".join(failed)
            + "? Уточните условия у преподавателя."
        )
        return
    pending = [c for c in rules.components if c.current_score is None]
    maximum = calculate_max_grade(rules)
    target = choose_target(rules)
    if not pending:
        grade = calculate_final_grade(rules)
        st.metric("Итоговая оценка", fmt(grade))
        if grade >= target:
            st.success("Все оценки внесены. Цель достигнута.")
        else:
            st.warning("Все оценки внесены. Достичь цели с этими баллами нельзя.")
        return

    work = pending[0]
    if len(pending) > 1:
        st.caption(f"Если сдать все оставшиеся работы на максимум, итог составит {fmt(maximum)}.")
        names = [c.name for c in pending]
        chosen = st.selectbox("Для какой работы найти минимум?", names, key=f"chosen_{state.rev}")
        work = pending[names.index(chosen)]
        st.write("Предполагаемые баллы за остальные работы")
        guesses = {}
        for other in pending:
            if other.name != chosen:
                guesses[other.name] = slider(
                    other.name,
                    other.max_score,
                    rules.scale.step,
                    other.max_score,
                    f"guess_{state.rev}_{other.name}",
                )
        rules = set_scores(rules, guesses)
        if check_blocking(rules):
            st.warning(
                "В этом сценарии не пройден порог по работам «"
                + ", ".join(check_blocking(rules))
                + "». Повысьте предполагаемый балл."
            )
            return
        maximum = calculate_max_grade(rules)
        st.caption("Дальнейшие расчёты учитывают выбранные предполагаемые баллы.")

    needed = calculate_min_score(rules, target)
    if needed is None:
        note = (
            f"Даже за {fmt(work.max_score)} из {fmt(work.max_score)} итог составит {fmt(maximum)}."
        )
    elif needed == 0:
        note = "Для этой цели достаточно даже нуля за оставшуюся работу."
    else:
        note = f"Нужно набрать не менее {fmt(needed)} из {fmt(work.max_score)}."
    if work.is_blocking:
        note += f" Обязательный порог — {fmt(work.min_required)}."
    result_card(work.name, needed, target, maximum, note)

    st.subheader("3. Сценарии")
    preview = slider(
        f"Балл за работу «{work.name}»",
        work.max_score,
        rules.scale.step,
        needed if needed is not None else work.max_score,
        f"preview_{state.rev}_{work.name}_{fmt(target)}_{fmt(needed)}",
    )
    steps = int(work.max_score / rules.scale.step)
    stride = max(1, (steps + 199) // 200)
    include = (preview,) if needed is None else (preview, needed)
    rows = generate_scenarios(rules, stride=stride, include=include)
    selected = next(row for row in rows if row.score == preview)
    if selected.grade is None:
        st.warning("При таком балле обязательный порог не пройден.")
    else:
        st.write(
            f"При балле **{fmt(preview)}** итог составит **{fmt(selected.grade)}**. "
            f"До округления — {fmt(selected.raw)}."
        )
    if stride > 1:
        st.caption("Показана часть вариантов, включая выбранный балл и границу цели.")

    def status(row):
        if row.grade is None:
            return "Порог не пройден"
        if row.score == needed:
            return "Минимум для цели"
        return "Цель достигнута" if row.grade >= target else "Ниже цели"

    st.dataframe(
        [
            {
                "Балл за работу": fmt(r.score),
                "До округления": fmt(r.raw),
                "Итог": fmt(r.grade) if r.grade is not None else "—",
                "Результат": status(r),
            }
            for r in rows
        ],
        hide_index=True,
        width="stretch",
        height="content",
    )


def main() -> None:
    st.set_page_config(page_title="HSE Score · Калькулятор оценок", page_icon="🎓")
    st.html(ROOT / "style.css")
    st.html("""
        <div class="brand"><div class="symbol"><i></i><i></i><i></i></div>
        <div><b>HSE <span>Score</span></b>
        <small>Узнайте, сколько баллов нужно для желаемой оценки</small></div></div>
    """)
    source()
    if state.confirmed is None:
        if state.draft is not None:
            with st.container(border=True):
                edit_rules(state.draft)
    else:
        try:
            with st.container(border=True):
                rules = inputs(state.confirmed)
            results(rules)
        except ValidationError as exc:
            show_error(exc)
        except ValueError as exc:
            st.warning(str(exc))
    left, right = st.columns([3, 2])
    left.caption(
        "В Демо используются готовые правила.  \nВсе оценки рассчитывает Python-калькулятор."
        if state.mode == "Демо"
        else "Python-калькулятор рассчитывает оценки   \nтолько после подтверждения правил."
    )
    right.caption(
        "<div style='text-align:right'>Студенческий проект.<br>"
        "Не является официальным ресурсом НИУ ВШЭ.</div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
