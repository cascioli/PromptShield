from datetime import UTC, datetime


def adesso() -> datetime:
    """Istante corrente in UTC. Chi lo usa passa dal modulo, così i test simulano il tempo."""
    return datetime.now(UTC)
