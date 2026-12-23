"""Логирование только в stderr: stdout занят JSON-RPC протоколом MCP."""

import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    """Настраивает корневой логгер на stderr с единым форматом."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Сторонние библиотеки не должны писать в stdout.
    logging.captureWarnings(True)
