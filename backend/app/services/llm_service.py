import json
import time
import httpx
from app.config import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
from app.prompts import (ROOT_CAUSES, ROOT_CAUSE_QUESTION, ROOT_CAUSE_CRITERIA,
                         RESTART_PROPOSITION, RESTART_INSTRUCTIONS)


def _system_prompt() -> str:
    causes = "\n".join(f"- {name}: {meaning}" for name, meaning in ROOT_CAUSE_CRITERIA.items())
    return (
        "You triage production incidents for a service called emitter-app.\n\n"
        f"Question 1: {ROOT_CAUSE_QUESTION}\nPossible root causes:\n{causes}\n\n"
        f"Question 2: How likely is this statement to be true? \"{RESTART_PROPOSITION}\"\n"
        f"{RESTART_INSTRUCTIONS}\n\n"
        "Answer by calling the record_triage function. "
        "Give a probability for every root cause; they must add up to 1."
    )


TRIAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "record_triage",
        "description": "Record the triage answer for this incident.",
        "parameters": {
            "type": "object",
            "properties": {
                "root_cause": {"type": "string", "enum": ROOT_CAUSES},
                "cause_probabilities": {
                    "type": "object",
                    "properties": {c: {"type": "number"} for c in ROOT_CAUSES},
                    "required": ROOT_CAUSES,
                },
                "restart_probability": {
                    "type": "number",
                    "description": "Probability from 0 to 1 that the restart statement is true.",
                },
            },
            "required": ["root_cause", "cause_probabilities", "restart_probability"],
        },
    },
}


class LLMService:
    def __init__(self):
        self.url = f"{LLM_BASE_URL.rstrip('/')}/chat/completions"
        self.headers = {
            "Authorization": f"Bearer {LLM_API_KEY}",
            "Content-Type": "application/json",
        }

    async def triage_clean(self, state: str) -> dict:
        payload = {
            "model": LLM_MODEL,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": state},
            ],
            "tools": [TRIAGE_TOOL],
            "tool_choice": "required",
        }

        start = time.perf_counter()
        async with httpx.AsyncClient() as client:
            response = await client.post(self.url, headers=self.headers, json=payload, timeout=60.0)
            if response.status_code >= 400:
                print(f"LLM error {response.status_code}: {response.text}")
            response.raise_for_status()
            raw = response.json()
        seconds = round(time.perf_counter() - start, 2)

        message = raw["choices"][0]["message"]
        if message.get("tool_calls"):
            answer = json.loads(message["tool_calls"][0]["function"]["arguments"])
        else:
            answer = json.loads(message["content"])  # fallback if the model replied with plain JSON

        probs = answer["cause_probabilities"]
        usage = raw.get("usage", {})

        return {
            "model": raw.get("model", LLM_MODEL),
            "root_cause": answer["root_cause"],
            "confidence": probs.get(answer["root_cause"], 0.0),
            "probabilities": probs,
            "restart_score": answer["restart_probability"],
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
            "seconds": seconds,
        }