import logging

from backend.config import get_settings

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configure_logging() -> None:
    """Send application logs to stderr at ``ASTM_LOG_LEVEL``.

    Does nothing if the host process has already configured the root logger.
    """
    logging.basicConfig(level=get_settings().log_level, format=LOG_FORMAT)
