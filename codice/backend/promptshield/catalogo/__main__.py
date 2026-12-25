"""Carica nella base dati gli attacchi nuovi di `CARTELLA_CATALOGO`. Eseguito a ogni avvio."""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.basedati import crea_motore
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.configurazione import leggi_configurazione


async def principale() -> None:
    configurazione = leggi_configurazione()
    motore = crea_motore(configurazione.database_url)
    async with AsyncSession(motore) as sessione:
        servizio = ServizioCatalogo(sessione)
        for errore in await servizio.carica_cartella(configurazione.cartella_catalogo):
            print(f"Voce non caricata: {errore.file}, {errore.voce}. {errore.motivo}")
        versione = await servizio.versione_corrente()
        print(f"Catalogo degli attacchi: versione {versione.numero}")
    await motore.dispose()


if __name__ == "__main__":
    asyncio.run(principale())
