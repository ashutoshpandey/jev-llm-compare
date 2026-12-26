import os
from dotenv import load_dotenv

load_dotenv()

JEV_API_KEY = os.getenv("JEV_API_KEY", "")
JEV_API_URL = os.getenv("JEV_API_URL", "https://api.typesafe.ai/v1/systemone")
MODE = os.getenv("MODE", "dry_run")            # dry_run = only record, live = really restart
EMITTER_CONTAINER = os.getenv("EMITTER_CONTAINER", "jev-test-emitter-1")

LLM_MODEL = os.getenv("LLM_MODEL")
LLM_API_KEY = os.getenv("LLM_API_KEY")
LLM_BASE_URL = os.getenv("LLM_BASE_URL")