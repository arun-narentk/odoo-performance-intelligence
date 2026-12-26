"""Logging set-up. Never log SQL values or record data."""

import logging

logger = logging.getLogger("opit")
logger.addHandler(logging.NullHandler())

_HANDLER_NAME = "opit-stderr"


def configure_logging(level: str) -> None:
    """Send package messages to standard error. Safe to call more than once."""
    for handler in list(logger.handlers):
        if handler.name == _HANDLER_NAME:
            logger.removeHandler(handler)
    handler = logging.StreamHandler()
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(level)
