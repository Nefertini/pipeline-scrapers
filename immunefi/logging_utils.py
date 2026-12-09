"""Logging setup that behaves well in terminals, Colab and Kaggle notebooks."""

from __future__ import annotations

import logging
import sys

_PACKAGE_LOGGER = "immunefi"
_HANDLER_FLAG = "_immunefi_handler"


def setup_logging(level: str | int = "INFO", *, quiet: bool = False) -> logging.Logger:
    """Attach a stderr handler to the package logger (idempotent).

    Notebooks already capture stderr, so progress lines show up under the cell
    without any extra configuration.
    """
    logger = logging.getLogger(_PACKAGE_LOGGER)
    logger.setLevel(logging.WARNING if quiet else level)
    logger.propagate = False
    if not any(getattr(handler, _HANDLER_FLAG, False) for handler in logger.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        setattr(handler, _HANDLER_FLAG, True)
        logger.addHandler(handler)
    return logger
