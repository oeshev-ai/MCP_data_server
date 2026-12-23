"""Логирование сервера не должно писать в stdout."""

import logging
import sys

from app.logging_conf import setup_logging


def test_setup_logging_uses_stderr() -> None:
    setup_logging("INFO")
    root = logging.getLogger()
    assert root.handlers
    stream_handlers = [
        handler for handler in root.handlers if isinstance(handler, logging.StreamHandler)
    ]
    assert stream_handlers
    assert all(handler.stream is sys.stderr for handler in stream_handlers)
