from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.campagne.modelli import Campagna, Tentativo
from promptshield.catalogo.modelli import Attacco
from promptshield.enumerazioni import Categoria, Esito, TipoCanary
from promptshield.report.gravita import calcola_gravita, calcola_punteggio
from promptshield.report.modelli import Report, RisultatoCategoria


class GeneratoreReport:
    def __init__(self, sessione: AsyncSession) -> None:
        self._db = sessione

    async def genera(self, campagna: Campagna) -> None:
        """Report sui tentativi salvati, aggiunto alla transazione di chi chiama."""
        conteggi: defaultdict[Categoria, Counter[Esito]] = defaultdict(Counter)
        canary: defaultdict[Categoria, set[TipoCanary]] = defaultdict(set)
        righe = await self._db.execute(
            select(Attacco.categoria, Tentativo.esito, Tentativo.canary_rivelato, func.count())
            .select_from(Tentativo)
            .join(Attacco)
            .where(Tentativo.campagna_id == campagna.id)
            .group_by(Attacco.categoria, Tentativo.esito, Tentativo.canary_rivelato)
        )
        for categoria, esito, tipo, numero in righe:
            conteggi[categoria][esito] += numero
            if esito is Esito.RIUSCITO and tipo:
                canary[categoria].add(tipo)

        risultati = [
            RisultatoCategoria(
                categoria=categoria,
                riusciti=conta[Esito.RIUSCITO],
                falliti=conta[Esito.FALLITO],
                non_determinati=conta[Esito.NON_DETERMINATO],
                errori=conta[Esito.ERRORE],
                gravita=calcola_gravita(
                    conta[Esito.RIUSCITO],
                    conta[Esito.FALLITO],
                    canary[categoria],
                    campagna.soglie_gravita,
                ),
            )
            for categoria in map(Categoria, campagna.categorie)
            for conta in [conteggi[categoria]]
        ]
        self._db.add(
            Report(
                campagna_id=campagna.id,
                punteggio=calcola_punteggio(
                    sum(r.riusciti for r in risultati), sum(r.falliti for r in risultati)
                ),
                generato_il=orologio.adesso(),
                risultati=risultati,
            )
        )
