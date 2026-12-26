import docker
from app.config import EMITTER_CONTAINER

_client = docker.from_env()


def get_logs(tail: int = 200) -> str:
    """Return the last log lines of the emitter container, even if it has crashed."""
    try:
        container = _client.containers.get(EMITTER_CONTAINER)
        return container.logs(tail=tail).decode("utf-8", errors="replace")
    except Exception as e:
        return f"(could not read logs: {e})"
    