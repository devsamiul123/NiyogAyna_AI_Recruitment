import json
import logging
import math
import re
from uuid import UUID
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from app.core.config import get_settings

FIELDS = {"request_id", "job_id", "provider", "stage", "status", "attempt", "error_code", "error_type", "duration_ms", "method", "route", "role", "count", "http_status"}
logger = logging.getLogger("niyogayna")


def safe_value(key, value):
    if isinstance(value, float) and not math.isfinite(value):
        return "redacted"
    if isinstance(value, (int, float, bool)):
        return value
    value = str(value)
    if key in {"job_id", "request_id"}:
        try:
            return str(UUID(value))
        except ValueError:
            return "redacted"
    pattern = r"[A-Za-z0-9_/{.}:-]{1,200}" if key == "route" else r"[A-Za-z0-9_.:-]{1,100}"
    if not re.fullmatch(pattern, value) or re.search(r"sk-|gsk_|AIza|bearer|password|secret", value, re.I):
        return "redacted"
    return value

class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {"timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(), "level": record.levelname,
                "tag": safe_value("tag", getattr(record, "tag", "SYSTEM")), "event": safe_value("event", record.getMessage())}
        data.update(getattr(record, "context", {}))
        return json.dumps(data, ensure_ascii=True)

def setup_logging(component="api"):
    directory = Path(get_settings().log_dir)
    directory.mkdir(parents=True, exist_ok=True)
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()
    handler = RotatingFileHandler(directory / f"{component}.jsonl", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for name in ["httpx", "httpcore", "langsmith", "uvicorn.access", "websockets"]:
        logging.getLogger(name).setLevel(logging.CRITICAL)

def log_event(tag, event, level=logging.INFO, **context):
    safe = {key: safe_value(key, value)
            for key, value in context.items() if key in FIELDS and value is not None}
    logger.log(level, event, extra={"tag": tag, "context": safe})
