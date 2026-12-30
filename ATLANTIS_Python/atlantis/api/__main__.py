"""Run a single ATLANTIS service worker without importing the desktop GUI."""
import logging
import os

import uvicorn


def main():
    level = os.getenv("ATLANTIS_LOG_LEVEL", "info")
    logging.basicConfig(level=level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run(
        "atlantis.api.app:create_app", factory=True, workers=1,
        host=os.getenv("ATLANTIS_HOST", "127.0.0.1"),
        port=int(os.getenv("ATLANTIS_PORT", "8000")),
        log_level=level,
        limit_concurrency=int(os.getenv("ATLANTIS_HTTP_CONCURRENCY", "32")),
    )


if __name__ == "__main__":
    main()
