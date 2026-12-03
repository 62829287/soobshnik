
from __future__ import annotations

import logging
import os
import threading
import time

logger = logging.getLogger(__name__)

_started = False
_thread: threading.Thread | None = None


def start_scheduler(check_every_seconds: int = 300) -> None:
    global _started, _thread
    if _started:
        return

    if os.environ.get("RUN_MAIN") == "false":
        return
    _started = True

    def _loop():

        time.sleep(15)
        while True:
            try:
                from django.db import connection

                connection.ensure_connection()
                from .maintenance import maybe_run_scheduled_tasks

                result = maybe_run_scheduled_tasks()
                if result.get("backup") or result.get("archive"):
                    logger.info("Maintenance ran: %s", result)
            except Exception:
                logger.exception("Maintenance scheduler tick failed")
            time.sleep(max(60, check_every_seconds))

    _thread = threading.Thread(target=_loop, name="soobshchnik-maintenance", daemon=True)
    _thread.start()
    logger.info("Maintenance scheduler started (every %ss)", check_every_seconds)
