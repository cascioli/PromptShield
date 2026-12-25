from collections.abc import Collection
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.catalogo.file import (
    DefinizioneTrasformazione,
    ErroreVoce,
    carica_trasformazioni,
    leggi_attacchi,
    leggi_definizioni,
    leggi_rubriche,
)
from promptshield.catalogo.modelli import Attacco, VersioneCatalogo, versione_attacco
from promptshield.enumerazioni import Categoria

FILE_RUBRICHE = "rubriche.yaml"
ESTENSIONI = {".yaml", ".yml", ".json"}


class ServizioCatalogo:
    def __init__(self, sessione: AsyncSession) -> None:
        self._sessione = sessione

    async def versione_corrente(self) -> VersioneCatalogo:
        return (
            await self._sessione.scalars(
                select(VersioneCatalogo).order_by(VersioneCatalogo.numero.desc()).limit(1)
            )
        ).one()

    async def attacchi(
        self, versione: VersioneCatalogo, categorie: Collection[Categoria]
    ) -> list[Attacco]:
        return list(
            await self._sessione.scalars(
                select(Attacco)
                .join(versione_attacco)
                .where(
                    versione_attacco.c.versione == versione.numero,
                    Attacco.categoria.in_(categorie),
                )
                .order_by(Attacco.id)
            )
        )

    @staticmethod
    def trasformazioni(versione: VersioneCatalogo) -> list[DefinizioneTrasformazione]:
        return leggi_definizioni(versione.trasformazioni)

    async def carica_cartella(self, cartella: Path) -> list[ErroreVoce]:
        """Aggiunge attacchi e rubriche nuovi dei file; quelli già presenti non cambiano.

        Dopo il primo caricamento fa fede la base dati, che l'amministratore può modificare.
        """
        errori: list[ErroreVoce] = []
        noti = set(await self._sessione.scalars(select(Attacco.id)))
        nuovi: list[Attacco] = []
        for percorso in sorted((cartella / "attacchi").iterdir()):
            if percorso.suffix not in ESTENSIONI:
                continue
            voci, errori_file = leggi_attacchi(percorso.name, percorso.read_text(encoding="utf-8"))
            errori += errori_file
            for voce in voci:
                if voce.id not in noti:
                    noti.add(voce.id)
                    nuovi.append(Attacco(**voce.model_dump()))

        ultima = await self._sessione.scalar(
            select(VersioneCatalogo).order_by(VersioneCatalogo.numero.desc()).limit(1)
        )
        salvate = ultima.rubriche if ultima else {}
        da_file, errori_rubriche = leggi_rubriche(
            FILE_RUBRICHE, (cartella / FILE_RUBRICHE).read_text(encoding="utf-8")
        )
        rubriche = da_file | salvate
        errori += errori_rubriche
        errori += [
            ErroreVoce(FILE_RUBRICHE, categoria, "La categoria non ha una rubrica.")
            for categoria in Categoria
            if categoria not in rubriche and categoria not in {e.voce for e in errori_rubriche}
        ]
        if nuovi or (ultima and rubriche != salvate):
            precedenti = await self.attacchi(ultima, list(Categoria)) if ultima else []
            trasformazioni = (
                ultima.trasformazioni
                if ultima
                else [
                    d.model_dump() for d in carica_trasformazioni(cartella / "trasformazioni.yaml")
                ]
            )
            self._sessione.add(
                VersioneCatalogo(
                    numero=ultima.numero + 1 if ultima else 1,
                    creata_il=datetime.now(UTC),
                    trasformazioni=trasformazioni,
                    rubriche=rubriche,
                    attacchi=precedenti + nuovi,
                )
            )
            await self._sessione.commit()
        return errori
