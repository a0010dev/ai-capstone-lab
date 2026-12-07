"""Streamlit chat for the quality investigator and its four read-only tools."""

import asyncio
import json
import os
import sqlite3
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

from est_prog.capstone_reporting.quality_agent import run_quality_agent
from est_prog.capstone_reporting import feedback
from est_prog.capstone_reporting.monitoring import monitoring_session, trace_id


def suggested_questions(result):
    """Build explicit follow-ups from one successful, non-comparison query."""
    queries = []
    for call in result.get("tool_calls", []):
        payload = call.get("result")
        if call.get("name") != "analyze_quality" or not isinstance(payload, dict) or "error" in payload:
            continue
        query = payload.get("query")
        if query and query not in queries:
            queries.append(query)
    # Do not silently choose one side of a comparison or an unrestricted period.
    if len(queries) != 1 or queries[0].get("comparison_period") or not queries[0].get("period"):
        return []
    query = queries[0]
    period = query["period"]
    context = f"entre {period['date_from']} i {period['date_to']}, ambdós inclosos, segons la data de primera TE de les OF"
    filters = query.get("filters") or {}
    for key, label in (("fitxes", "OF"), ("codes", "codis de defecte"),
                       ("families", "famílies"), ("sections", "seccions")):
        values = filters.get(key)
        if values is not None:
            if not values:
                return []
            context += f"; {label}: " + ", ".join("sense secció assignada" if value is None else str(value) for value in values)
    if filters.get("article"):
        article = filters["article"]
        context += f"; article del client {article['fit_cli']}, placa {article['fit_pla']}, versió {article['fit_ver']}"
    return [
        ("Resum de qualitat", f"Mostra el resum de defectuositat i rebuig {context}."),
        ("Evidències de rebuig", f"Mostra el total i els registres que expliquen les plaques retirades {context}."),
        ("Pareto de retirades", f"Fes un Pareto de plaques retirades per codi de defecte {context}."),
    ]


def render_trace(calls):
    if not calls:
        st.caption("L’agent no ha cridat cap eina en aquesta resposta.")
    for call in calls:
        st.markdown(f"**{call['name']}**")
        try:
            arguments = json.loads(call["arguments"])
        except (ValueError, TypeError):
            arguments = call["arguments"]
        st.json(arguments, expanded=False)
        if call.get("result") is None:
            st.caption("Execució interrompuda abans d’obtenir el resultat.")
            continue
        if "error" in call["result"]:
            st.error("L’eina ha retornat un error; consulta el resultat.")
        st.json(call["result"], expanded=False)


def render_metadata(result):
    payloads = [call["result"] for call in result["tool_calls"]
                if isinstance(call.get("result"), dict) and "error" not in call["result"]]
    source_ids = sorted({
        payload[key] for payload in payloads for key in ("dataset_id", "catalog_id")
        if payload.get(key)
    })
    cols = st.columns(3)
    cols[0].caption(f"Model: {result['model']}")
    cols[1].caption(f"Data de referència: {result['reference_date']}")
    cols[2].caption("Origen: " + (", ".join(source_ids) or "Sense dades consultades"))
    snapshots = sorted({payload["snapshot_date"] for payload in payloads if payload.get("snapshot_date")})
    if snapshots:
        st.caption("Data de les dades: " + ", ".join(snapshots))
    usage = result.get("usage")
    if usage is not None:
        cost = usage["estimated_cost_usd"]
        estimate = f"${cost:.8f} USD" if cost is not None else "desconegut"
        st.caption(
            f"Tokens: {usage['input_tokens']} entrada · {usage['output_tokens']} sortida"
            f" · Cost estimat de la consulta: {estimate}"
        )
    if result.get("trace_id"):
        st.caption(f"Traça: {result['trace_id']}")
    if result.get("error_type"):
        st.caption(f"Tipus d’error: {result['error_type']}")
    if result.get("monitoring"):
        st.caption(f"Temps de resposta: {result['monitoring']['duration_ms'] / 1000:.2f} s")


def queue_prompt(prompt):
    st.session_state.pending_prompt = prompt


def clear_conversation():
    st.session_state.messages = []
    st.session_state.pending_prompt = None
    st.session_state.agent_history = []
    st.session_state.conversation_id = uuid4().hex


def render_feedback(message, context):
    """Persist explicit votes only, without changing the agent's conversation."""
    response_id = message.setdefault('response_id', uuid4().hex)
    result = message['result']
    payload = {
        'query': next((m['content'] for m in reversed(context) if m['role'] == 'user'), ''),
        'answer': message['content'], 'context': context,
        'backend': 'quality-v1', 'model': result['model'],
        'reference_date': result['reference_date'], 'trace_id': result.get('trace_id'),
        'dataset_ids': sorted({call['result'][key]
                               for call in result['tool_calls']
                               if isinstance(call.get('result'), dict)
                               and 'error' not in call['result']
                               for key in ('dataset_id', 'catalog_id')
                               if call['result'].get(key)}),
        'tool_calls': result['tool_calls'],
    }

    def persist(rating, comment=''):
        try:
            if rating is None:
                feedback.delete_feedback(response_id)
                message.pop('saved_feedback', None)
            else:
                feedback.save_feedback(response_id=response_id,
                                       conversation_id=st.session_state.conversation_id,
                                       rating=rating, comment=comment, payload=payload)
                message['saved_feedback'] = {'rating': rating, 'comment': comment.strip() if rating == 0 else ''}
            message.pop('pending_feedback', None)
        except (OSError, sqlite3.Error):
            message['pending_feedback'] = {'rating': rating, 'comment': comment}
            st.error('No s’ha pogut desar la valoració. Torna-ho a provar.')
            if st.button('Torna a desar', key=f'feedback_retry_{response_id}'):
                st.rerun()
            return False
        return True

    st.caption('T’ha estat útil aquesta resposta?')
    rating = st.feedback('thumbs', key=f'feedback_{response_id}')
    saved = message.get('saved_feedback', {})
    pending = message.get('pending_feedback')
    if pending and pending['rating'] == rating:
        if not persist(**pending):
            return
    elif rating != saved.get('rating'):
        # Save a negative vote immediately; its explanation is optional.
        if not persist(rating):
            return
    else:
        message.pop('pending_feedback', None)
    if rating == 0:
        with st.form(f'feedback_form_{response_id}'):
            comment = st.text_area(
                'Què hi falta o què és incorrecte? (opcional)',
                value=message.get('saved_feedback', {}).get('comment', ''),
                max_chars=feedback.MAX_COMMENT_LENGTH,
                key=f'feedback_comment_{response_id}',
                placeholder='Explica les mancances o la correcció que esperaves.',
            )
            submitted = st.form_submit_button('Desa el comentari')
        if submitted and not persist(rating, comment):
            return
    if rating is not None:
        st.caption('Gràcies! Valoració desada.' if not message['saved_feedback']['comment']
                   else 'Gràcies! Valoració i comentari desats.')


class LiveResponse:
    """Render async events on Streamlit's script thread, without rerunning calls."""

    def __init__(self, status, answer):
        self.status = status
        self.answer = answer
        self.text = ""
        self.calls = {}
        self.placeholders = {}

    async def on_event(self, event):
        kind = event["type"]
        if kind == "round_start":
            self.text = ""
            self.answer.empty()
            self.status.update(label="Consultant l’agent…", expanded=True)
        elif kind == "text_delta":
            self.text += event["delta"]
            self.answer.markdown(self.text + " ▌")
        elif kind == "tool_start":
            call_id = event["call_id"]
            self.calls[call_id] = {"name": event["name"], "arguments": event["arguments"]}
            self.status.update(label=f"Executant {event['name']}…", expanded=True)
            with self.status:
                placeholder = st.empty()
                self.placeholders[call_id] = placeholder
                with placeholder.container():
                    st.markdown(f"**{event['name']}**")
                    st.json(event["arguments"], expanded=False)
                    st.caption("En execució…")
        elif kind == "tool_end":
            call_id = event["call_id"]
            self.calls[call_id] = event["call"]
            with self.placeholders[call_id].container():
                render_trace([event["call"]])
            self.status.update(label="Preparant la resposta…", expanded=True)
        elif kind == "completed":
            # Replace provisional text with the authoritative assembled answer.
            self.answer.markdown(event["result"]["answer"])


def main():
    st.set_page_config(page_title="Qualitat industrial", page_icon="📊", layout="wide")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    # Reset native history when changing the active policy/tool schema.
    revision = "quality-baseline-01"
    changed = (st.session_state.get("agent_contract") != "quality-v1"
               or st.session_state.get("agent_revision") != revision)
    migrated = bool(st.session_state.get("messages")) and changed
    if changed:
        clear_conversation()
        st.session_state.agent_contract = "quality-v1"
        st.session_state.agent_revision = revision
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("pending_prompt", None)
    st.session_state.setdefault("conversation_id", uuid4().hex)
    # Recover the visible conversation for sessions opened before history support.
    # New turns retain native PydanticAI messages, including tool evidence.
    if "agent_history" not in st.session_state:
        st.session_state.agent_history = [
            {"role": message["role"], "content": message["content"]}
            for message in st.session_state.messages
        ]
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    has_key = bool(os.getenv("OPENAI_API_KEY"))

    with st.sidebar:
        st.title("Qualitat industrial")
        st.caption("Casos i documents sintètics · extracte del catàleg ERP de desenvolupament · només lectura")
        st.caption("Dades disponibles fins al 02/04/2026")
        st.caption(f"Model: {model}")
        if st.button("Esborra la conversa", key="clear_conversation", use_container_width=True):
            clear_conversation()
            st.rerun()

    st.title("Assistent de qualitat industrial")
    if migrated:
        st.info("S’ha iniciat una conversa nova en activar la versió d’entrega de l’agent.")
    st.info("Casos de demostració de gener a abril de 2026, amb dades disponibles fins al 02/04/2026. Indica el període o l’OF que vols investigar.")
    st.caption(
        "Pots consultar el catàleg, comparar defectuositat i rebuig, obtenir evidències "
        "i cercar precedents documentals. L’agent conserva el context "
        "de la conversa durant aquesta sessió. Esborra-la per començar de nou."
    )
    if not has_key:
        st.warning("Configura OPENAI_API_KEY al fitxer .env per poder consultar l’agent.")

    for index, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            if message["role"] == "assistant" and "result" in message:
                with st.status("Consulta completada", state="complete", expanded=True):
                    render_trace(message["result"]["tool_calls"])
                st.markdown(message["content"])
                render_metadata(message["result"])
                render_feedback(message, [
                    {"role": m["role"], "content": m["content"]}
                    for m in st.session_state.messages[:index]
                ])
            elif message.get("error"):
                with st.status("Consulta fallida", state="error", expanded=True):
                    render_trace(message.get("tool_calls", []))
                st.error(message["content"])
                if message.get("monitoring"):
                    render_metadata(message["monitoring"])
            else:
                st.markdown(message["content"])

    typed_prompt = st.chat_input(
        "Ex.: Compara febrer i març de 2026: com han canviat la defectuositat i el rebuig?",
        disabled=not has_key,
    )
    prompt = typed_prompt or st.session_state.pending_prompt
    st.session_state.pending_prompt = None

    if prompt and has_key:
        previous_history = deepcopy(st.session_state.agent_history)
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            status = st.status("Consultant l’agent…", expanded=True)
            answer = st.empty()
            live = LiveResponse(status, answer)
            reference_date = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
            attempt = {"model": model, "reference_date": reference_date}
            session_costs = None
            try:
                # Each turn has its own trace; conversation_id joins follow-ups.
                with monitoring_session(model.split(":", 1)[-1], conversation_id=st.session_state.conversation_id,
                                        entrypoint="streamlit") as session_costs:
                    attempt["trace_id"] = trace_id()
                    result = asyncio.run(
                        run_quality_agent(
                            prompt, model=model, today=reference_date,
                            on_event=live.on_event, message_history=previous_history,
                        )
                    )
            except Exception as exc:
                # Keep provider details and credentials out of the chat and logs.
                status.update(label="Consulta fallida", state="error", expanded=True)
                answer.empty()
                message = "No s’ha pogut completar la consulta. Consulta el tipus d’error i l’identificador de traça per revisar què ha passat."
                st.error(message)
                attempt.update(tool_calls=list(live.calls.values()), error_type=type(exc).__name__)
                if session_costs is not None:
                    attempt["usage"] = session_costs.as_dict()
                st.session_state.messages.append({
                    "role": "assistant", "content": message, "error": True,
                    "tool_calls": list(live.calls.values()),
                    "monitoring": attempt,
                })
                # Keep the question's context, never replay unfinished tool calls.
                st.session_state.agent_history = previous_history + [
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": message},
                ]
            else:
                if not live.calls:
                    with status:
                        render_trace(result["tool_calls"])
                status.update(label="Consulta completada", state="complete", expanded=True)
                answer.markdown(result["answer"])
                render_metadata(result)
                st.session_state.messages.append({
                    "role": "assistant", "content": result["answer"],
                    "result": {key: value for key, value in result.items()
                               if key != "message_history"},
                })
                st.session_state.agent_history = deepcopy(result.get("message_history", [
                    *previous_history, {"role": "user", "content": prompt},
                    {"role": "assistant", "content": result["answer"]},
                ]))
        # Rebuild from persisted state, removing the previous suggestion buttons.
        st.rerun()

    messages = st.session_state.messages
    if messages and "result" in messages[-1]:
        questions = suggested_questions(messages[-1]["result"])
        if questions:
            st.caption("Consultes relacionades amb els mateixos filtres i període")
            for index, (column, (label, question)) in enumerate(zip(st.columns(len(questions)), questions)):
                column.button(
                    label, key=f"followup_{len(messages)}_{index}",
                    on_click=queue_prompt, args=(question,), disabled=not has_key,
                    use_container_width=True,
                )


if __name__ == "__main__":
    main()
