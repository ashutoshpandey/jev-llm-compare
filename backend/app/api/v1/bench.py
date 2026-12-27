from fastapi import APIRouter
from pydantic import BaseModel
from app import state

router = APIRouter()


class IncidentStart(BaseModel):
    incident_id: str


@router.post("/bench/incident")
def start_incident(body: IncidentStart):
    state.current_incident_id = body.incident_id
    state.handled_incidents.discard(body.incident_id)
    return {"current_incident": body.incident_id}

@router.get("/bench/status")
def status():
    return {
        "current_incident": state.current_incident_id,
        "handled": sorted(state.handled_incidents),
    }
