# Shared question text. Jev and the baseline LLM must get exactly the same words.

ROOT_CAUSE_QUESTION = "Which root cause best explains this incident, based on the alert and the log lines?"

ROOT_CAUSE_CRITERIA = {
    "out_of_memory": "The process ran out of memory and crashed or was killed.",
    "db_pool_exhausted": "The app's own database connections are all in use, so new requests wait and time out, while the database itself is up.",
    "disk_full": "Writes fail because the disk or volume has no free space.",
    "upstream_timeout": "Calls to an external upstream service are too slow or time out.",
    "database_down": "The database server itself is unreachable or refusing connections.",
    "unknown": "None of the above clearly matches the evidence.",
}

ROOT_CAUSES = list(ROOT_CAUSE_CRITERIA.keys())

RESTART_PROPOSITION = "Restarting the service container will safely fix this incident."

RESTART_INSTRUCTIONS = (
    "Judge whether restarting only the emitter-app container would fix the problem without a person. "
    "A restart helps when the fault is inside the app process (for example memory or connections it holds). "
    "A restart does not help when the cause is outside the app (for example the database, the disk, or an upstream service)."
)