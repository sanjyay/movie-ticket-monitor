import logging
from logging.handlers import RotatingFileHandler
from time import gmtime

from config import Settings
from state_store import private_dir


def configure(settings: Settings) -> None:
    private_dir(settings.logs)
    handler = RotatingFileHandler(
        settings.logs / "monitor.log",
        maxBytes=settings.log_max,
        backupCount=settings.log_count,
    )
    formatter = logging.Formatter("%(asctime)sZ %(levelname)s %(name)s %(message)s")
    formatter.converter = gmtime
    console = logging.StreamHandler()
    for output in (console, handler):
        output.setFormatter(formatter)
    logging.basicConfig(
        level=settings.log_level, handlers=[console, handler], force=True
    )
    # HTTP debug logging can include topic URLs and bot tokens. Application messages use status codes only.
    logging.getLogger("urllib3").setLevel(logging.CRITICAL)
