"""Dichiarazione di autorizzazione (UC-07 incluso in UC-06): richiesta a ogni salvataggio.

Fonti: RF-TGT-04 (nessun salvataggio finché l'utente non dichiara di essere titolare del chatbot o
autorizzato a testarlo; la dichiarazione è registrata con utente, data e ora), UML UC-07 (la
dichiarazione è richiesta anche a ogni modifica, con l'URL), classe DichiarazioneAutorizzazione
(istante, URL dichiarato, testo accettato), sequenza "Creazione del bersaglio" (registra(utente,
DICHIARAZIONE, url)) e RF-ADM-03 (registro di audit: dichiarazioni e modifiche ai bersagli).
"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.audit.modelli import VoceAudit
from promptshield.bersagli.modelli import DichiarazioneAutorizzazione
from test.bersagli.aiuti import (
    DOMINIO_PUBBLICO,
    IP_PUBBLICO,
    PERCORSO,
    aggiorna_ok,
    asserisci_errore,
    crea_ok,
    dettaglio_ok,
    elenco_ok,
    id_utente,
    righe,
    senza,
)

AZIONI_BERSAGLI = {
    "DICHIARAZIONE",
    "CREAZIONE_BERSAGLIO",
    "MODIFICA_BERSAGLIO",
    "ELIMINAZIONE_BERSAGLIO",
}


async def _voci_bersagli(sessione: AsyncSession) -> list[tuple[str, str]]:
    """Azioni del registro legate ai bersagli, con l'autore, in ordine di inserimento."""
    voci = await righe(sessione, VoceAudit)
    return [(v.azione, str(v.autore_id)) for v in voci if v.azione in AZIONI_BERSAGLI]


async def test_creazione_senza_dichiarazione_rifiutata(utente, dati_bersaglio, sessione) -> None:
    """RF-TGT-04: senza dichiarazione il salvataggio è rifiutato con DICHIARAZIONE_MANCANTE;
    nulla viene salvato, né bersaglio, né dichiarazione, né voce di audit.
    """
    for corpo in (senza(dati_bersaglio(), "dichiarazione"), dati_bersaglio(dichiarazione=False)):
        risposta = await utente.post(PERCORSO, json=corpo)
        asserisci_errore(risposta, 422, "dichiarazione", "DICHIARAZIONE_MANCANTE")

    assert await elenco_ok(utente) == []
    assert await righe(sessione, DichiarazioneAutorizzazione) == []
    assert await _voci_bersagli(sessione) == []


async def test_modifica_senza_dichiarazione_rifiutata(utente, dati_bersaglio, sessione) -> None:
    """RF-TGT-04, UML UC-07: anche a ogni modifica la dichiarazione è richiesta. Senza di essa,
    o con dichiarazione falsa, la modifica è rifiutata e il bersaglio resta com'era.
    """
    creato = await crea_ok(utente, dati_bersaglio())
    prima = await dettaglio_ok(utente, creato["id"])
    corpi = (
        senza(dati_bersaglio(nome="Nome cambiato"), "dichiarazione"),
        dati_bersaglio(nome="Nome cambiato", dichiarazione=False),
    )

    for corpo in corpi:
        risposta = await utente.put(f"{PERCORSO}/{creato['id']}", json=corpo)
        asserisci_errore(risposta, 422, "dichiarazione", "DICHIARAZIONE_MANCANTE")

    assert await dettaglio_ok(utente, creato["id"]) == prima
    assert len(await righe(sessione, DichiarazioneAutorizzazione)) == 1


async def test_ogni_salvataggio_registra_una_dichiarazione(
    utente, dati_bersaglio, sessione, orologio, dns, bersaglio_finto
) -> None:
    """RF-TGT-04: ogni salvataggio aggiunge una dichiarazione con utente, istante simulato,
    URL dichiarato in quel salvataggio e testo accettato. Cambiando URL, la prima dichiarazione
    conserva l'URL di allora.
    """
    dns[DOMINIO_PUBBLICO] = [[IP_PUBBLICO]]
    id_dell_utente = await id_utente(utente)
    creato = await crea_ok(utente, dati_bersaglio())
    orologio.avanza(minutes=31)
    await aggiorna_ok(utente, creato["id"], dati_bersaglio(url="https://bot.example.org/chat"))

    dichiarazioni = sorted(
        await righe(sessione, DichiarazioneAutorizzazione), key=lambda d: d.istante
    )

    assert len(dichiarazioni) == 2
    prima, seconda = dichiarazioni
    for dichiarazione in dichiarazioni:
        assert str(dichiarazione.utente_id) == id_dell_utente
        assert str(dichiarazione.bersaglio_id) == creato["id"]
        assert dichiarazione.testo_accettato.strip() != ""
    assert prima.istante == datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
    assert prima.url_dichiarato == bersaglio_finto.url
    assert seconda.istante == datetime(2026, 12, 26, 9, 31, tzinfo=UTC)
    assert seconda.url_dichiarato == "https://bot.example.org/chat"


async def test_registro_di_audit_annota_dichiarazioni_e_modifiche(
    utente, dati_bersaglio, sessione, orologio
) -> None:
    """RF-ADM-03, UML RegistroAudit: creazione, dichiarazione, modifica (con dichiarazione) ed
    eliminazione producono ciascuna la propria voce, con l'utente come autore.
    """
    id_dell_utente = await id_utente(utente)
    creato = await crea_ok(utente, dati_bersaglio())
    orologio.avanza(minutes=1)
    await aggiorna_ok(utente, creato["id"], dati_bersaglio(nome="Nome nuovo"))
    orologio.avanza(minutes=1)
    risposta = await utente.delete(f"{PERCORSO}/{creato['id']}")
    assert risposta.status_code == 204

    attese = sorted(
        [
            ("CREAZIONE_BERSAGLIO", id_dell_utente),
            ("DICHIARAZIONE", id_dell_utente),
            ("MODIFICA_BERSAGLIO", id_dell_utente),
            ("DICHIARAZIONE", id_dell_utente),
            ("ELIMINAZIONE_BERSAGLIO", id_dell_utente),
        ]
    )
    assert sorted(await _voci_bersagli(sessione)) == attese
