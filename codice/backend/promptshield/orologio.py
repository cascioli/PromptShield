from datetime import UTC, datetime
from zoneinfo import ZoneInfo

# Gli orari e le date nei messaggi, e il giorno del limite giornaliero, sono quelli italiani
FUSO_ORARIO = ZoneInfo("Europe/Rome")


def adesso() -> datetime:
    """Istante corrente in UTC. Chi lo usa passa dal modulo, così i test simulano il tempo."""
    return datetime.now(UTC)
