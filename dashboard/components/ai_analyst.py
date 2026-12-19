"""Optional Gemini-powered analyst panel."""

from datetime import datetime, time, timedelta, timezone
from typing import Any

from dashboard.api_client import DashboardAPIError, DroneGuardAPIClient
from dashboard.gemini_analyst import (
    GeminiAnalyst,
    GeminiResult,
    retrieve_question_records,
)
from dashboard.components.time_format import parse_utc_timestamp


def _show_result(st: Any, result: GeminiResult) -> None:
    """Show an AI result with explicit disabled, empty, and error states."""
    if result.status == "ok" or result.status == "no_data":
        if result.status == "ok":
            st.caption("AI interpretation — not a new or verified security finding.")
        st.markdown(result.text)
        if result.evidence:
            with st.expander("API records used as evidence"):
                st.json(list(result.evidence))
    elif result.status == "disabled":
        st.info(result.message)
    else:
        st.error(result.message)


def _find_supporting_observations(
    api_client: DroneGuardAPIClient,
    alert: dict[str, Any],
    events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fetch and retain observations whose frame IDs support the selected alert."""
    event = next(
        (
            item
            for item in events
            if item.get("event_id") == alert.get("security_event_id")
        ),
        {},
    )
    source_ids = set(alert.get("source_frame_ids", event.get("source_frame_ids", [])))
    if not source_ids:
        return []

    alert_time = parse_utc_timestamp(alert.get("timestamp"))
    filters: dict[str, Any] = {
        "object_type": (event.get("object_types") or [None])[0],
        "location": (event.get("locations") or [None])[0],
    }
    if alert_time is not None:
        filters["start_time"] = (alert_time - timedelta(minutes=5)).isoformat()
        filters["end_time"] = (alert_time + timedelta(minutes=5)).isoformat()
    response = api_client.search_history(**filters)
    return [
        observation
        for observation in response.get("results", [])
        if observation.get("frame_id") in source_ids
    ]


def render_ai_analyst(
    st: Any,
    api_client: DroneGuardAPIClient,
    analyst: GeminiAnalyst,
    events: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
) -> None:
    """Render incident summary, Q&A, alert explanation, and daily report tools."""
    st.caption(
        f"Gemini status: {analyst.service_status} · Model ID: `{analyst.model}`"
    )
    if st.button("Test Gemini connection", key="gemini-connection-test"):
        with st.spinner("Sending a minimal stateless connection check..."):
            result = analyst.test_connection()
        if result.status == "ok":
            st.success(f"Connected to `{analyst.model}`. Minimal response: {result.text}")
        else:
            _show_result(st, result)

    st.subheader("Incident summary")
    if st.button("Summarize recent incidents", key="gemini-summary"):
        with st.spinner("Preparing a summary from persisted records..."):
            _show_result(st, analyst.summarize_incidents(events, alerts))

    st.subheader("Ask Security Analyst")
    st.caption(
        "Answers use matching observations, events and alerts returned by the API. "
        "No record means the available data cannot answer the question."
    )
    suggestions = (
        "What vehicles were observed today?",
        "Was there any restricted-zone activity?",
        "Summarize today's security incidents.",
        "How many times was the blue truck observed?",
        "Explain the highest-severity alert.",
    )
    suggestion_columns = st.columns(3)
    for index, suggested_question in enumerate(suggestions):
        if suggestion_columns[index % 3].button(
            suggested_question, key=f"ai-suggestion-{index}"
        ):
            st.session_state["ai_question"] = suggested_question

    with st.form("security-question"):
        question = st.text_input(
            "Question",
            placeholder="What vehicles were observed today?",
            key="ai_question",
        )
        ask_submitted = st.form_submit_button("Ask")
    if ask_submitted:
        try:
            records = retrieve_question_records(api_client, question)
            with st.spinner("Reviewing matching records..."):
                _show_result(st, analyst.answer_question(question, records))
        except DashboardAPIError as error:
            st.error(str(error))

    st.subheader("Explain an existing alert")
    if alerts:
        alert_labels = {
            f"{item.get('severity', 'unknown').upper()} · "
            f"{item.get('alert_type', 'alert')} · {item.get('timestamp', 'time')}": item
            for item in alerts
        }
        selected_label = st.selectbox(
            "Select alert", list(alert_labels), key="gemini-alert-choice"
        )
        if st.button("Explain selected alert", key="gemini-alert-explain"):
            selected_alert = alert_labels[selected_label]
            try:
                supporting = _find_supporting_observations(
                    api_client, selected_alert, events
                )
                with st.spinner("Checking the alert and its source records..."):
                    _show_result(
                        st,
                        analyst.explain_alert(selected_alert, supporting),
                    )
            except DashboardAPIError as error:
                st.error(str(error))
    else:
        st.info("There are no persisted alerts to explain.")

    st.subheader("Daily security report")
    with st.form("daily-security-report"):
        report_day = st.date_input(
            "Report date (UTC)", value=datetime.now(timezone.utc).date()
        )
        report_submitted = st.form_submit_button("Generate daily report")
    if report_submitted:
        start_time = datetime.combine(
            report_day, time.min, tzinfo=timezone.utc
        ).isoformat()
        end_time = datetime.combine(
            report_day, time.max, tzinfo=timezone.utc
        ).isoformat()
        try:
            daily_events = api_client.get_events(
                start_time=start_time, end_time=end_time
            )
            daily_alerts = api_client.get_alerts(
                start_time=start_time, end_time=end_time
            )
        except DashboardAPIError as error:
            st.error(str(error))
        else:
            with st.spinner("Preparing a report from that day's persisted records..."):
                _show_result(
                    st, analyst.generate_daily_report(daily_events, daily_alerts)
                )

    st.caption(
        "Gemini provides an interpretation of retrieved records only. It cannot "
        "create, suppress, or change deterministic security alerts."
    )
