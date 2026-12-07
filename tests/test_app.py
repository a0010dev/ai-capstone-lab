"""UI regression checks with fake model calls; no network or API costs."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from streamlit.testing.v1 import AppTest

from est_prog.capstone_reporting.quality import QualityBackend


APP = str(Path(__file__).resolve().parents[1] / "app.py")
FILTERS = dict(date_from="2026-03-01", date_to="2026-03-31")
QUESTION = "Quantes plaques hem retirat durant març de 2026?"


def result():
    return {
        "answer": "Dades sintètiques: 8 plaques retirades.",
        "tool_calls": [{"name": "analyze_quality", "arguments": json.dumps({"period": FILTERS}),
                        "result": QualityBackend().analyze_quality(period=FILTERS)}],
        "model": "test-model", "reference_date": "2026-11-02",
    }


def test_chat_followup_history_and_clear(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", return_value=result()) as run:
        app = AppTest.from_file(APP).run()
        assert not app.exception
        app.chat_input[0].set_value(QUESTION).run()
        assert not app.exception
        assert run.await_count == 1
        assert len(app.chat_message) == 2
        assert app.status[0].label == "Consulta completada"
        assert any(result()["tool_calls"][0]["result"]["dataset_id"] in item.value for item in app.caption)
        assert any("2026-04-02" in item.value for item in app.caption)
        assert len(app.button) == 4  # clear + three shortcuts
        app.button(key="followup_2_1").click().run()
        assert not app.exception
        assert run.call_count == 2
        assert run.await_count == 2
        question = run.call_args.args[0]
        assert "registres" in question
        assert all(value in question for value in FILTERS.values())
        assert len(app.chat_message) == 4
        assert len(app.status) == 2
        app.run()
        assert run.call_count == 2  # a rerun must never repeat a model request
        app.button(key="clear_conversation").click().run()
        assert not app.chat_message
        assert len(app.button) == 1


def test_manual_question_removes_previous_suggestions(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    clarification = dict(result(), answer="De quina secció i període?", tool_calls=[])
    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=[result(), clarification]):
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value(QUESTION).run()
        app.chat_input[0].set_value("Vull un resum").run()
        assert not app.exception
        assert len(app.chat_message) == 4
        assert len(app.button) == 1


def test_error_persists_without_repeating_request_or_exposing_details(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=RuntimeError("secret-provider-detail")) as run:
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value(QUESTION).run()
        assert not app.exception
        assert len(app.error) == 1
        assert "secret-provider-detail" not in app.error[0].value
        assert any("Tipus d’error: RuntimeError" in caption.value for caption in app.caption)
        app.run()
        assert len(app.error) == 1
        assert run.call_count == 1


def test_missing_key_disables_requests(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with patch("dotenv.load_dotenv"), patch("est_prog.capstone_reporting.quality_agent.run_quality_agent") as run:
        app = AppTest.from_file(APP).run()
        assert not app.exception
        assert app.chat_input[0].disabled
        assert app.warning
        run.assert_not_called()


def test_streamed_answer_and_live_tools_persist_without_duplicate_run(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    final = result()
    recorded = final["tool_calls"][0]

    async def stream_question(prompt, *, on_event, **kwargs):
        await on_event({"type": "round_start", "round": 1})
        await on_event({"type": "text_delta", "delta": "Consulto les dades…", "round": 1})
        await on_event(dict(type="tool_start", call_id="call_1", name=recorded["name"],
                            arguments=recorded["arguments"]))
        await on_event({"type": "tool_end", "call_id": "call_1", "call": recorded})
        await on_event({"type": "round_start", "round": 2})
        for fragment in ["Dades sintètiques: ", "8 plaques retirades."]:
            await on_event({"type": "text_delta", "delta": fragment, "round": 2})
        await on_event({"type": "completed", "result": final})
        return final

    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=stream_question) as run:
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value(QUESTION).run()
        assert not app.exception
        assert app.status[0].label == "Consulta completada"
        assert sum(item.value == final["answer"] for item in app.markdown) == 1
        assert all("Consulto les dades" not in item.value for item in app.markdown)
        assert len(app.chat_message) == 2
        app.run()
        run.assert_awaited_once()
        assert len(app.status) == 1
        assert any("analyze_quality" in item.value for item in app.markdown)


def test_interrupted_stream_discards_partial_answer_and_keeps_tool_trace(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    recorded = result()["tool_calls"][0]

    async def interrupted(prompt, *, on_event, **kwargs):
        await on_event({"type": "round_start", "round": 1})
        await on_event(dict(type="tool_start", call_id="call_1", name=recorded["name"],
                            arguments=recorded["arguments"]))
        await on_event({"type": "tool_end", "call_id": "call_1", "call": recorded})
        await on_event({"type": "text_delta", "delta": "Unfinished answer", "round": 1})
        raise ConnectionError("private-provider-detail")

    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=interrupted) as run:
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value(QUESTION).run()
        assert not app.exception
        assert app.status[0].label == "Consulta fallida"
        assert len(app.error) == 1
        assert all("Unfinished answer" not in item.value for item in app.markdown)
        assert "private-provider-detail" not in app.error[0].value
        assert any("analyze_quality" in item.value for item in app.markdown)
        app.run()
        run.assert_awaited_once()


def test_ui_passes_context_for_short_replies_and_clear_starts_new_conversation(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    histories = []

    async def answer(prompt, *, message_history, **kwargs):
        histories.append(message_history)
        text = "Quina secció?" if len(histories) == 1 else "Comparació de TE."
        return dict(result(), answer=text, tool_calls=[], message_history=[
            *message_history, {"role": "user", "content": prompt},
            {"role": "assistant", "content": text},
        ])

    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=answer):
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value("Compara setembre i octubre de 2026").run()
        app.chat_input[0].set_value("te").run()
        assert not app.exception
        assert histories[0] == []
        assert histories[1] == [
            {"role": "user", "content": "Compara setembre i octubre de 2026"},
            {"role": "assistant", "content": "Quina secció?"},
        ]
        app.button(key="clear_conversation").click().run()
        app.chat_input[0].set_value("Nou resum").run()
        assert histories[2] == []


def test_failed_ui_turn_keeps_question_context_without_partial_tool_calls(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    histories = []

    async def answer(prompt, *, message_history, on_event, **kwargs):
        histories.append(message_history)
        if len(histories) == 1:
            await on_event({"type": "tool_start", "call_id": "unfinished",
                            "name": "analyze_quality", "arguments": json.dumps({"period": FILTERS})})
            raise ConnectionError("private-error")
        return dict(result(), tool_calls=[])

    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", side_effect=answer):
        app = AppTest.from_file(APP).run()
        app.chat_input[0].set_value(QUESTION).run()
        assert not app.exception
        app.chat_input[0].set_value("Torna-ho a provar").run()
        assert not app.exception
        assert histories[1][0] == {"role": "user", "content": QUESTION}
        assert histories[1][1]["role"] == "assistant"
        assert "private-error" not in histories[1][1]["content"]
        assert not any(item.get("type") == "function_call" for item in histories[1])


@pytest.mark.parametrize("prior_contract", [None, "quality-v1"])
def test_existing_session_starts_new_baseline_conversation(monkeypatch, prior_contract):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with patch("est_prog.capstone_reporting.quality_agent.run_quality_agent", return_value=result()) as run:
        app = AppTest.from_file(APP)
        app.session_state["messages"] = [{"role": "user", "content": "Consulta antiga"}]
        app.session_state["agent_history"] = [{"role": "user", "content": "Consulta antiga"}]
        app.session_state["pending_prompt"] = "Seguiment antic"
        if prior_contract:
            app.session_state["agent_contract"] = prior_contract
            app.session_state["agent_revision"] = "experimental-overview"
        app.run()
        assert not app.exception
        assert not app.chat_message
        assert app.session_state["agent_contract"] == "quality-v1"
        assert app.info
        run.assert_not_called()
        app.chat_input[0].set_value(QUESTION).run()
        assert run.call_args.kwargs["message_history"] == []


def test_quality_followups_preserve_all_filters_and_skip_comparisons():
    from app import suggested_questions

    output = result()
    query = output["tool_calls"][0]["result"]["query"]
    query["filters"] = {
        "fitxes": [900009], "codes": [4131], "families": [41],
        "sections": ["TV-O02", None],
        "article": {"fit_cli": "001", "fit_pla": "002", "fit_ver": "B"},
    }
    suggestions = suggested_questions(output)
    assert len(suggestions) == 3
    for _, question in suggestions:
        assert all(value in question for value in FILTERS.values())
        for text in ("900009", "4131", "41", "TV-O02", "sense secció assignada",
                     "client 001", "placa 002", "versió B", "primera TE"):
            assert text in question
    query["comparison_period"] = {"date_from": "2026-02-01", "date_to": "2026-02-28"}
    assert suggested_questions(output) == []
    query["comparison_period"] = None
    query["period"] = None
    assert suggested_questions(output) == []
