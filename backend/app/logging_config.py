import logging


def setup_logging(level: str = "INFO") -> None:
    """Configure root logging once. API keys are never logged (T28): settings hides them in repr."""
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        force=True,
    )
