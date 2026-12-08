"""A short record of who changed the power plan.

Windows has no documented way to ask who set the active power scheme,
so the honest answer is the one this program can observe: every tick it
reads the plan, and when the plan changed to something it did not ask
for, that is an external change.  The record is what the "外部活动"
page shows.

The file is small, capped, and written atomically - the daemon is the
only writer, and a reader (the window) must never see half a file.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

__all__ = ["AuditStore"]

log = logging.getLogger("winsleep.audit")

#: How many entries are kept.  Enough to answer "what happened while I
#: was away yesterday" without the file growing for ever.
MAX_ENTRIES = 300


class AuditStore:
    """The power plan changes, newest last."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def entries(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._read()
        return rows[-limit:]

    def record(self, before: str, after: str, by: str, at: float | None = None) -> None:
        """Append one change.  A no-op when nothing changed."""
        if before == after:
            return
        with self._lock:
            rows = self._read()
            rows.append(
                {
                    "at": time.time() if at is None else at,
                    "from": before,
                    "to": after,
                    "by": by,
                }
            )
            self._write(rows[-MAX_ENTRIES:])

    def clear(self) -> None:
        with self._lock:
            self._write([])

    def _read(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        return [row for row in raw if isinstance(row, dict)]

    def _write(self, rows: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(rows, indent=2, ensure_ascii=False)
        handle, temp_name = tempfile.mkstemp(
            prefix=self.path.name + ".", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.path)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
