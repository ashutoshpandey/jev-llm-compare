from fastapi import FastAPI
from app.api.v1 import webhooks, bench

app = FastAPI(title="Jev Triage Engine")
app.include_router(webhooks.router, prefix="/api/v1")
app.include_router(bench.router, prefix="/api/v1")


@app.get("/health")
def health():
    return {"status": "ok"}
