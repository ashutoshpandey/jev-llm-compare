from fastapi import APIRouter, Request, BackgroundTasks
from app.services.webhook_service import handle_alert

router = APIRouter()


@router.post("/webhooks/prometheus")
async def prometheus_webhook(request: Request, background: BackgroundTasks):
    payload = await request.json()
    for alert in payload.get("alerts", []):
        print(f"ALERT {alert.get('status')}: {alert.get('labels', {}).get('alertname')}")
        background.add_task(handle_alert, alert)
    return {"received": len(payload.get("alerts", []))}
