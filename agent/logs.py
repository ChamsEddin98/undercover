"""The agent's log: full errors kept on this computer, with secrets hidden.

Claims and the queue agent only see a short note with a ref that points here.
Until UnderCover has monitoring, this file is where the details live.
"""

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "agent.log"
LOG = logging.getLogger("undercover.agent")
# API keys and bearer tokens, which must never reach the file.
SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+")


class Redacting(logging.Formatter):
    """Formats a record, then hides anything that looks like a secret."""

    def format(self, record: logging.LogRecord) -> str:
        return SECRET.sub("[redacted]", super().format(record))


def log_to_file(path: Path = LOG_FILE) -> RotatingFileHandler:
    """Send the agent's log to path, keeping three old files of about 1 MB each."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(Redacting("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    return handler
