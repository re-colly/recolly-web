from __future__ import annotations

import logging

from redis import Redis
from rq import Queue, Worker

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def main() -> None:
    configure_logging()
    settings = get_settings()
    connection = Redis.from_url(settings.redis_url)
    queue = Queue("default", connection=connection)
    logger.info("starting worker queue=%s", queue.name)
    Worker([queue], connection=connection).work(with_scheduler=False)


if __name__ == "__main__":
    main()
