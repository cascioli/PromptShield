"""Cancella i dati di chi lo ha chiesto per email: python -m promptshield.account.cancella EMAIL

Serve soprattutto a chi non può accedere e quindi non può eliminare l'account da solo. La procedura
completa è in `docs/procedura-cancellazione-dati.md`.
"""

import asyncio
import sys

from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.account.servizio import ServizioAutenticazione
from promptshield.basedati import crea_motore
from promptshield.configurazione import leggi_configurazione
from promptshield.errori import ErroreApplicazione
from promptshield.moduli import importa_dai_moduli


async def _cancella(email: str) -> str | None:
    """Motivo per cui non ha cancellato nulla, o None."""
    # Le relazioni tra i modelli si risolvono solo quando sono tutti importati
    importa_dai_moduli("modelli")
    motore = crea_motore(leggi_configurazione().database_url)
    try:
        async with AsyncSession(motore) as sessione:
            if await ServizioAutenticazione(sessione).cancella_su_richiesta(email):
                return None
            return "Nessun account con questa email."
    except ErroreApplicazione as errore:
        return errore.dettaglio.messaggio
    finally:
        await motore.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Uso: python -m promptshield.account.cancella EMAIL", file=sys.stderr)
        sys.exit(2)
    if motivo := asyncio.run(_cancella(sys.argv[1])):
        sys.exit(motivo)
    print("Account eliminato.")
