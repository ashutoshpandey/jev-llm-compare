import time
import httpx
from app.config import JEV_API_KEY, JEV_API_URL
from app.prompts import (ROOT_CAUSES, ROOT_CAUSE_CRITERIA,
                         RESTART_PROPOSITION, RESTART_INSTRUCTIONS)


class JevService:
    def __init__(self):
        self.url = JEV_API_URL
        self.headers = {
            "Authorization": f"Bearer {JEV_API_KEY}",
            "Content-Type": "application/json",
        }

    async def evaluate(self, state: str, questions: dict) -> dict:
        payload = {"state": state, "model": "jev-latest", "questions": questions}
        async with httpx.AsyncClient() as client:
            response = await client.post(self.url, headers=self.headers, json=payload, timeout=30.0)
            if response.status_code >= 400:
                print(f"Jev error {response.status_code}: {response.text}")
            response.raise_for_status()
            return response.json()

    async def triage(self, state: str) -> dict:
        questions = {
            "root_cause": {
                "type": "choice",
                "options": ROOT_CAUSES,
                "criteria": ROOT_CAUSE_CRITERIA,
            },
            "restart_fixes_it": {
                "type": "noul",
                "proposition": RESTART_PROPOSITION,
                "instructions": RESTART_INSTRUCTIONS,
            },
        }
        return await self.evaluate(state, questions)

    async def triage_clean(self, state: str) -> dict:
        start = time.perf_counter()
        raw = await self.triage(state)
        seconds = round(time.perf_counter() - start, 2)

        cause = raw["answers"]["root_cause"]
        return {
            "model": raw.get("model"),
            "root_cause": cause["choice"],
            "confidence": cause["confidence"],
            "probabilities": cause["probabilities"],
            "restart_score": raw["answers"]["restart_fixes_it"]["noul"],
            "input_tokens": raw["usage"]["input_tokens"],
            "output_tokens": raw["usage"]["output_tokens"],
            "seconds": seconds,
        }
    