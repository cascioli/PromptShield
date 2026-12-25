from datetime import UTC, datetime, timedelta

import pytest

from promptshield import orologio as orologio_reale


class OrologioFinto:
    def __init__(self) -> None:
        self.istante = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)

    def adesso(self) -> datetime:
        return self.istante

    def avanza(self, **durata: float) -> None:
        self.istante += timedelta(**durata)


@pytest.fixture
def orologio(monkeypatch: pytest.MonkeyPatch) -> OrologioFinto:
    """Tempo simulato: parte dal 26/12/2026 alle 9 UTC e avanza solo su richiesta."""
    finto = OrologioFinto()
    monkeypatch.setattr(orologio_reale, "adesso", finto.adesso)
    return finto
