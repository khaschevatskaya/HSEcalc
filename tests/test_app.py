from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from parser import demo_rules

APP = Path(__file__).parents[1] / "app.py"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_MODEL", "")
    return AppTest.from_file(str(APP), default_timeout=15).run()


def card(app):
    assert not app.exception
    return "".join(h.proto.body for h in app.get("html") if '<div class="summary">' in h.proto.body)


def test_confirm_then_change_target(app):
    assert not card(app)
    app.button(key="confirm").click().run()
    assert "не менее 3 из 10" in card(app)
    app.select_slider[0].set_value("9").run()
    assert "не менее 7 из 10" in card(app)
    app.select_slider[0].set_value("10").run()
    assert "Цель недостижима" in card(app)
    assert app.dataframe[-1].value.iloc[-1]["Итог"] == "9"


def test_blocked_exam(app):
    app.selectbox[0].select_index(1).run()
    app.button(key="confirm").click().run()
    assert "не менее 4 из 10" in card(app)
    app.select_slider[-1].set_value("2").run()
    assert "порог не пройден" in app.warning[0].value
    app.text_input[1].set_value("3").run()
    assert "пересдача" in app.warning[0].value
    assert not card(app) and not app.metric


def test_missing_rounding(app):
    app.selectbox[0].select_index(2).run()
    app.button(key="confirm").click().run()
    assert app.warning and not card(app)
    app.selectbox[-1].select("arithmetic")
    app.checkbox[0].check().run()
    app.button(key="confirm").click().run()
    assert "не менее 6,5" in card(app)


def test_unknown_scores_and_known_zero(app):
    app.button(key="confirm").click().run()
    app.text_input[0].set_value("").run()
    assert len(app.select_slider) == 3
    app.selectbox[-1].select("Проект").run()
    app.select_slider[1].set_value("9").run()
    assert "не менее 3 из 10" in card(app)
    app.text_input[0].set_value("9").run()
    app.text_input[-1].set_value("0").run()
    assert not card(app) and app.metric[0].value == "7"


def test_manual_and_invalid_input(app):
    app.segmented_control[0].set_value("Вручную").run()
    app.button(key="confirm").click().run()
    assert app.warning and not card(app)
    app.segmented_control[0].set_value("Демо").run()
    app.button(key="confirm").click().run()
    app.text_input[0].set_value("11").run()
    assert app.error and not card(app)
    app.text_input[0].set_value("7").run()
    app.button(key="edit").click().run()
    assert not card(app)
    app.button(key="confirm").click().run()
    assert app.text_input[0].value == "7"


def test_unconfigured_ai(app):
    app.segmented_control[0].set_value("Текст с ИИ").run()
    app.text_area[0].set_value("Все баллы за экзамен").run()
    app.button[0].click().run()
    assert "ключ" in app.error[0].value
    assert not card(app)


def test_ai_is_called_once_then_draft_is_invalidated(app, monkeypatch):
    calls = []

    def parse(text):
        calls.append(text)
        return demo_rules(1)

    monkeypatch.setattr("parser.parse_rules", parse)
    app.segmented_control[0].set_value("Текст с ИИ").run()
    app.text_area[0].set_value("Исходный текст").run()
    app.button[0].click().run()
    assert not card(app)
    app.button(key="confirm").click().run()
    app.text_input[0].set_value("10").run()
    assert "не менее 4" in card(app)
    app.button(key="edit").click().run()
    assert app.text_area[0].value == "Исходный текст"
    app.text_area[0].set_value("Другой текст").run()
    assert not app.dataframe and not card(app)
    assert calls == ["Исходный текст"]
