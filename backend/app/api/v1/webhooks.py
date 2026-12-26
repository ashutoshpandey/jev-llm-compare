from fastapi import APIRouter, Request

router = APIRouter()


@router.post("/webhooks/prometheus")
async def prometheus_webhook(request: Request):
    payload = await request.json()

    for alert in payload.get("alerts", []):
        status = alert.get("status")
        name = alert.get("labels", {}).get("alertname")
        service = alert.get("labels", {}).get("service_name")
        print(f"ALERT {status}: {name} on {service}")

    return {"received": len(payload.get("alerts", []))}
