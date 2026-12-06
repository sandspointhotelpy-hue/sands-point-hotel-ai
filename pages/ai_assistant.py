"""Conversational query interface and result exports."""

import streamlit as st

from backend.agents.management_agent import respond
from backend.exports.report_generator import query_csv
from backend.llm.ollama_client import Ollama, OllamaError
from backend.utils.ui import show_bar, sources_list, table

EXAMPLES = (
    "What was our total room revenue?",
    "Which room type generated the most revenue?",
    "Show daily sales by category.",
    "What is the occupancy status breakdown?",
    "Which reservations have the highest charges?",
    "Summarize the reports for September 1, 2026.",
    "What data inconsistencies exist?",
    "Compare room revenue and daily sales.",
)


@st.cache_data(ttl=30, show_spinner=False)
def selected_model(client):
    try:
        return client.available_model(), ""
    except OllamaError as exc:
        return None, str(exc)


def render_answer(answer, note, index):
    st.subheader(answer.title)
    for sentence in answer.evidence:
        st.text(sentence)
    if note:
        st.caption(note)
    if answer.chart and answer.sources:
        category, measure = answer.chart
        show_bar("", answer.data, category, measure, answer.sources[0].key,
                 widget_key=f"chat_chart_{index}")
    table(answer.data)
    if answer.sources:
        sources_list(answer.sources, expanded=True)
        st.download_button("Download this answer as CSV", query_csv(answer),
                           file_name="hotel-query.csv", mime="text/csv", key=f"chat_export_{index}")


def ai_assistant(catalog, default_day, project, *, hosted=False):
    st.title("AI Management Assistant")
    st.caption(f"Default business date · {default_day}. Include a date in your question to query another day."
               if default_day else "Add a dated workbook to begin querying hotel reports.")
    client = None
    model = None
    if hosted:
        status = "Hosted mode uses Python question matching. Ollama is available in the local Windows app."
    else:
        try:
            client = Ollama.from_env(project)
            model, reason = selected_model(client)
            status = f"Ollama · {model}" if model else reason + " Using Python question matching."
        except OllamaError as exc:
            status = str(exc) + " Using Python question matching."
    st.caption(status)
    with st.expander("Example questions"):
        for example in EXAMPLES:
            st.text(example)
    messages = st.session_state.setdefault("hotel_chat", [])
    if messages and st.button("Clear conversation"):
        st.session_state.pop("hotel_chat", None)
        st.session_state.pop("hotel_plan", None)
        st.rerun()
    for index, (question, answer, note) in enumerate(messages):
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"):
            render_answer(answer, note, index)
    if question := st.chat_input("Ask about hotel reports", max_chars=800):
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"):
            with st.spinner("Checking the selected report data…"):
                answer, plan, note = respond(
                    catalog, question, default_day, st.session_state.get("hotel_plan"), client, model
                )
                if plan is not None:
                    st.session_state["hotel_plan"] = plan
            render_answer(answer, note, len(messages))
        messages.append((question, answer, note))
