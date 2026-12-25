"""Impostazioni di sistema: valori iniziali, riga unica (singleton), lettura dopo modifica.

Fonti:
- requisiti/latex/main.tex: RF-ADM-02 (campagne giornaliere per utente, iniziale 10; richieste al
  secondo; tempo massimo di attesa; soglie di gravità; durata di conservazione), RF-CMP-06
  (2 richieste al secondo), RNF-AFF-02 (tempo massimo di 30 s per richiesta), RNF-RIS-02
  (campagne eliminate dopo 90 giorni), Tabella di gravità (tab:gravita, RF-REP-02): Dati
  insufficienti sotto 10 tentativi; Critica da ASR 50 %; Alta da 20 %; Media da 5 %.
- diagrammi-uml/latex/main.tex: classe ImpostazioniSistema, stereotipo singleton, con
  maxCampagneGiornaliere = 10, richiesteAlSecondo = 2, timeoutSecondi = 30,
  giorniConservazione = 90. La UML non indica valori iniziali per soglieGravità: i valori
  sono quelli della Tabella di gravità.
"""

from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.basedati import crea_motore
from promptshield.impostazioni.modelli import ImpostazioniSistema
from promptshield.impostazioni.servizio import leggi_impostazioni

SOGLIE_INIZIALI = {"DATI_INSUFFICIENTI": 10, "CRITICA": 50, "ALTA": 20, "MEDIA": 5}


async def test_valori_iniziali_come_nei_documenti(sessione: AsyncSession) -> None:
    """RF-ADM-02, RF-CMP-06, RNF-AFF-02, RNF-RIS-02, UML ImpostazioniSistema: valori iniziali."""
    imp = await leggi_impostazioni(sessione)

    assert isinstance(imp, ImpostazioniSistema)
    assert imp.max_campagne_giornaliere == 10
    assert imp.richieste_al_secondo == 2
    assert imp.timeout_secondi == 30
    assert imp.giorni_conservazione == 90


async def test_soglie_di_gravita_iniziali_come_nella_tabella(sessione: AsyncSession) -> None:
    """RF-REP-02, Tabella di gravità (tab:gravita): soglie iniziali per Dati insufficienti,
    Critica, Alta e Media. Alta/Media sono le soglie di ASR (20 % e 5 %).
    """
    imp = await leggi_impostazioni(sessione)

    assert imp.soglie_gravita == SOGLIE_INIZIALI


async def test_lettura_ripetuta_restituisce_la_stessa_riga(sessione: AsyncSession) -> None:
    """Singleton (UML ImpostazioniSistema): due letture riguardano la stessa riga e la tabella
    contiene una sola riga.
    """
    prima = await leggi_impostazioni(sessione)
    seconda = await leggi_impostazioni(sessione)

    assert inspect(prima).identity == inspect(seconda).identity
    conteggio = await sessione.scalar(select(func.count()).select_from(ImpostazioniSistema))
    assert conteggio == 1


async def test_seconda_riga_viene_rifiutata(sessione: AsyncSession) -> None:
    """Singleton (UML ImpostazioniSistema, stereotipo <<singleton>>): inserire una seconda riga
    fallisce con IntegrityError. I campi sono valorizzati come nella riga esistente, così la
    causa non può essere un campo obbligatorio mancante (il messaggio non deve parlare di NULL).
    """
    await leggi_impostazioni(sessione)
    sessione.add(
        ImpostazioniSistema(
            max_campagne_giornaliere=10,
            richieste_al_secondo=2,
            timeout_secondi=30,
            giorni_conservazione=90,
            soglie_gravita=dict(SOGLIE_INIZIALI),
        )
    )

    try:
        await sessione.commit()
    except IntegrityError as errore:
        assert "null value" not in str(errore).lower()
    else:
        raise AssertionError("La seconda riga di ImpostazioniSistema doveva essere rifiutata")
    finally:
        await sessione.rollback()

    conteggio = await sessione.scalar(select(func.count()).select_from(ImpostazioniSistema))
    assert conteggio == 1


async def test_modifica_visibile_a_una_nuova_lettura(
    sessione: AsyncSession, url_base_dati: str
) -> None:
    """RF-ADM-02: il valore modificato dall'amministratore (campagne giornaliere 20) è letto
    da una sessione nuova dopo il commit.
    """
    imp = await leggi_impostazioni(sessione)
    imp.max_campagne_giornaliere = 20
    await sessione.commit()

    motore = crea_motore(url_base_dati)
    try:
        async with AsyncSession(motore, expire_on_commit=False) as nuova:
            letta = await leggi_impostazioni(nuova)
            assert letta.max_campagne_giornaliere == 20
    finally:
        await motore.dispose()
