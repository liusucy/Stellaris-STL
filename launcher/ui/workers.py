"""Background task plumbing for the launcher UI."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from ..services.http import HttpError

logger = logging.getLogger("stellaris_launcher")


class TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str, str)  # message, detail
    progress = Signal(int, str)  # percent (0-100) or -1 for indeterminate, text


class Task(QRunnable):
    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = TaskSignals()
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:  # pragma: no cover - exercised through the UI
        try:
            result = self.fn(*self.args, **self.kwargs)
            try:
                self.signals.finished.emit(result)
            except RuntimeError:
                # The window was closed while this task was still running.
                pass
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            detail = traceback.format_exc()
            if isinstance(exc, HttpError):
                # Offline / proxy / timeout are expected on the home page and
                # must not dump a full traceback into the user's console.
                logger.warning("background request failed: %s", exc)
            else:
                logger.error("background task failed: %s\n%s", exc, detail)
            message = str(exc) or exc.__class__.__name__
            try:
                self.signals.failed.emit(message, detail)
            except RuntimeError:
                pass
