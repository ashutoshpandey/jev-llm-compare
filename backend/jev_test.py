import asyncio, json
from app.services.jev_service import JevService
from app.services.llm_service import LLMService

STATE = """Alert: HighErrorRate on emitter-app (more than 20% of requests failing).
Last log lines:
[2026-12-25T10:00:01Z] /work failed:  timeout exceeded when trying to connect
[2026-12-25T10:00:01Z] /work failed:  timeout exceeded when trying to connect
[2026-12-25T10:00:02Z] /work failed:  timeout exceeded when trying to connect"""

async def main():
    jev, llm = await asyncio.gather(JevService().triage_clean(STATE), LLMService().triage_clean(STATE))
    print("JEV:\n", json.dumps(jev, indent=2))
    print("LLM:\n", json.dumps(llm, indent=2))

asyncio.run(main())
