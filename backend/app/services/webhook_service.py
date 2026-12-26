import asyncio
from datetime import datetime, timezone
from app import state
from app.services.log_collector import get_logs
from app.services.jev_service import JevService
from app.services.llm_service import LLMService
from app.services import results_store

jev = JevService()
llm = LLMService()


def build_state(alert: dict, logs: str) -> str:
    labels = alert.get("labels", {})
    description = alert.get("annotations", {}).get("description", "")
    return (
        f"Alert: {labels.get('alertname')} on {labels.get('service_name')}. {description}\n"
        f"Alert started at: {alert.get('startsAt')}\n\n"
        f"Last log lines from the service:\n{logs}"
    )


async def _safe(coro):
    """Run one model; if it fails, record the error instead of crashing."""
    try:
        return await coro
    except Exception as e:
        return {"error": str(e)}


async def handle_alert(alert: dict) -> None:
    if alert.get("status") != "firing":
        return  # ignore "resolved" messages

    incident_id = state.current_incident_id
    if incident_id:
        if incident_id in state.handled_incidents:
            print(f"Skipping extra alert for incident {incident_id}")
            return
        state.handled_incidents.add(incident_id)
    else:
        incident_id = "manual-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")

    logs = get_logs()
    incident_state = build_state(alert, logs)

    jev_result, llm_result = await asyncio.gather(
        _safe(jev.triage_clean(incident_state)),
        _safe(llm.triage_clean(incident_state)),
    )

    results_store.save({
        "incident_id": incident_id,
        "alertname": alert.get("labels", {}).get("alertname"),
        "received_at": datetime.now(timezone.utc).isoformat(),
        "state": incident_state,
        "jev": jev_result,
        "llm": llm_result,
    })
    print(f"[{incident_id}] Jev: {jev_result.get('root_cause')} | LLM: {llm_result.get('root_cause')}")
    