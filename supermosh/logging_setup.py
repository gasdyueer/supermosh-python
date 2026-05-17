"""Centralized logging configuration for Supermosh Python.

Usage:
    from supermosh.logging_setup import get_logger
    log = get_logger(__name__)
    log.info("...")

Logs go to:
  - stderr (human-readable, INFO+)
  - %TEMP%/supermosh/supermosh.log (machine-readable, DEBUG+)

Set SUPERMOSH_LOG_LEVEL to override (DEBUG, INFO, WARNING, ERROR).
"""

import logging
import os
import sys
import tempfile
from pathlib import Path

_LOG_DIR = os.path.join(tempfile.gettempdir(), "supermosh")
_FILE_PATH = os.path.join(_LOG_DIR, "supermosh.log")

_initialized = False


def setup_logging() -> None:
    """Configure root logger once. Idempotent."""
    global _initialized
    if _initialized:
        return
    _initialized = True

    level_name = os.environ.get("SUPERMOSH_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    root = logging.getLogger("supermosh")
    root.setLevel(logging.DEBUG)  # Capture everything; handlers filter.

    fmt_detailed = logging.Formatter(
        "%(asctime)s [%(levelname)-7s] %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )

    # ── stderr handler (human-readable) ──
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(level)
    console.setFormatter(fmt_detailed)
    root.addHandler(console)

    # ── file handler (full debug trace) ──
    try:
        os.makedirs(_LOG_DIR, exist_ok=True)
        fh = logging.FileHandler(_FILE_PATH, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(fmt_detailed)
        root.addHandler(fh)
    except OSError:
        pass  # File logging is best-effort.


def get_logger(name: str) -> logging.Logger:
    """Return a logger under the 'supermosh' hierarchy."""
    setup_logging()
    return logging.getLogger(f"supermosh.{name}")
