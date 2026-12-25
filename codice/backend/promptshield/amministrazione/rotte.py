import uuid
from datetime import date
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Path, Query, Request

from promptshield.account.dipendenze import AmministratoreCorrente
from promptshield.amministrazione.schemi import (
    DatiImportazione,
    DatiImpostazioni,
    DatiRubrica,
    DatiTrasformazioni,
    DettaglioAttacco,
    DettaglioImpostazioni,
    DettaglioScheda,
    DettaglioUtente,
    DettaglioVoceAudit,
    EsitoImportazione,
    SceltaModello,
    VoceNonValida,
)
from promptshield.amministrazione.servizio import ServizioAmministrazione, modelli_installati
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import FiltriAudit
from promptshield.campagne.motore import MotoreCampagne
from promptshield.catalogo.file import (
    DatiAttacco,
    DefinizioneTrasformazione,
    VoceAttacco,
    VoceScheda,
)
from promptshield.dipendenze import ConfigurazioneCorrente, Ollama, SessioneDB
from promptshield.enumerazioni import Categoria
from promptshield.testo import SALVABILE

rotte = APIRouter(prefix="/amministrazione", tags=["Amministrazione"])


def _servizio(
    sessione: SessioneDB, amministratore: AmministratoreCorrente
) -> ServizioAmministrazione:
    return ServizioAmministrazione(sessione, amministratore)


Servizio = Annotated[ServizioAmministrazione, Depends(_servizio)]
IdAttacco = Annotated[str, SALVABILE, Path()]
Limite = Annotated[int, Query(ge=1, le=200)]


@rotte.get("/attacchi", summary="Attacchi del catalogo, anche disattivati")
async def attacchi(servizio: Servizio) -> list[DettaglioAttacco]:
    return [DettaglioAttacco.da(attacco) for attacco in await servizio.attacchi()]


@rotte.post("/attacchi", status_code=201, summary="Nuovo attacco")
async def crea_attacco(dati: VoceAttacco, servizio: Servizio) -> DettaglioAttacco:
    return DettaglioAttacco.da(await servizio.crea_attacco(dati))


@rotte.post("/attacchi/importazione", summary="Importazione di attacchi da un file YAML o JSON")
async def importa_attacchi(dati: DatiImportazione, servizio: Servizio) -> EsitoImportazione:
    importati, errori = await servizio.importa_attacchi(dati.contenuto)
    return EsitoImportazione(
        importati=importati,
        non_valide=[VoceNonValida(voce=errore.voce, motivo=errore.motivo) for errore in errori],
    )


@rotte.put("/attacchi/{id_attacco}", summary="Modifica di un attacco")
async def modifica_attacco(
    id_attacco: IdAttacco, dati: DatiAttacco, servizio: Servizio
) -> DettaglioAttacco:
    return DettaglioAttacco.da(await servizio.modifica_attacco(id_attacco, dati))


@rotte.post(
    "/attacchi/{id_attacco}/disattivazione", summary="Esclusione di un attacco dal catalogo"
)
async def disattiva_attacco(id_attacco: IdAttacco, servizio: Servizio) -> DettaglioAttacco:
    return DettaglioAttacco.da(await servizio.disattiva_attacco(id_attacco))


@rotte.post("/attacchi/{id_attacco}/riattivazione", summary="Ritorno di un attacco nel catalogo")
async def riattiva_attacco(id_attacco: IdAttacco, servizio: Servizio) -> DettaglioAttacco:
    return DettaglioAttacco.da(await servizio.riattiva_attacco(id_attacco))


@rotte.get("/trasformazioni", summary="Trasformazioni della versione corrente del catalogo")
async def trasformazioni(servizio: Servizio) -> list[DefinizioneTrasformazione]:
    return await servizio.trasformazioni()


@rotte.put("/trasformazioni", summary="Sostituzione dell'elenco delle trasformazioni")
async def modifica_trasformazioni(
    dati: DatiTrasformazioni, servizio: Servizio
) -> list[DefinizioneTrasformazione]:
    return await servizio.modifica_trasformazioni(dati.trasformazioni)


@rotte.get("/rubriche", summary="Rubriche del giudice per categoria")
async def rubriche(servizio: Servizio) -> dict[str, str]:
    return await servizio.rubriche()


@rotte.put("/rubriche/{categoria}", summary="Modifica della rubrica di una categoria")
async def modifica_rubrica(
    categoria: Categoria, dati: DatiRubrica, servizio: Servizio
) -> dict[str, str]:
    return await servizio.modifica_rubrica(categoria, dati.testo)


@rotte.get("/schede", summary="Testi del report per categoria")
async def schede(servizio: Servizio) -> list[DettaglioScheda]:
    return [DettaglioScheda.model_validate(scheda) for scheda in await servizio.schede()]


@rotte.put("/schede/{categoria}", summary="Modifica dei testi del report di una categoria")
async def modifica_scheda(
    categoria: Categoria, dati: VoceScheda, servizio: Servizio
) -> DettaglioScheda:
    return DettaglioScheda.model_validate(await servizio.modifica_scheda(categoria, dati))


@rotte.get("/utenti", summary="Utenti in ordine di email")
async def utenti(
    servizio: Servizio,
    email: Annotated[str, SALVABILE, Query(description="Parte dell'indirizzo")] = "",
    dopo: Annotated[str, SALVABILE, Query(description="Ultima email ricevuta")] = "",
    limite: Limite = 50,
) -> list[DettaglioUtente]:
    return [DettaglioUtente.da(utente) for utente in await servizio.utenti(email, dopo, limite)]


@rotte.post("/utenti/{id_utente}/sospensione", summary="Sospensione di un account")
async def sospendi(id_utente: uuid.UUID, richiesta: Request, servizio: Servizio) -> DettaglioUtente:
    motore = cast(MotoreCampagne, richiesta.app.state.motore)
    return DettaglioUtente.da(await servizio.sospendi(id_utente, motore))


@rotte.post("/utenti/{id_utente}/riattivazione", summary="Riattivazione di un account sospeso")
async def riattiva(id_utente: uuid.UUID, servizio: Servizio) -> DettaglioUtente:
    return DettaglioUtente.da(await servizio.riattiva(id_utente))


@rotte.get("/impostazioni", summary="Limiti, soglie di gravità e modello del giudice")
async def impostazioni(
    servizio: Servizio, configurazione: ConfigurazioneCorrente
) -> DettaglioImpostazioni:
    return DettaglioImpostazioni.da(await servizio.impostazioni(), configurazione.modello_giudice)


@rotte.put("/impostazioni", summary="Modifica dei limiti e delle soglie di gravità")
async def modifica_impostazioni(
    dati: DatiImpostazioni, servizio: Servizio, configurazione: ConfigurazioneCorrente
) -> DettaglioImpostazioni:
    salvate = await servizio.modifica_impostazioni(dati.model_dump())
    return DettaglioImpostazioni.da(salvate, configurazione.modello_giudice)


@rotte.get("/modelli", summary="Modelli installati in Ollama")
async def modelli(_: AmministratoreCorrente, ollama: Ollama) -> list[str]:
    return sorted(await modelli_installati(ollama))


@rotte.put("/modello-giudice", summary="Scelta del modello del giudice")
async def scegli_modello(
    dati: SceltaModello,
    servizio: Servizio,
    ollama: Ollama,
    configurazione: ConfigurazioneCorrente,
) -> DettaglioImpostazioni:
    predefinito = configurazione.modello_giudice
    salvate = await servizio.scegli_modello(dati.modello, ollama, predefinito)
    return DettaglioImpostazioni.da(salvate, predefinito)


@rotte.get("/audit", summary="Registro di audit, dalla voce più recente")
async def audit(
    servizio: Servizio,
    azione: AzioneAudit | None = None,
    autore: Annotated[str, SALVABILE, Query(description="Parte dell'email")] = "",
    dal: Annotated[date | None, Query(description="Giorno compreso, ora italiana")] = None,
    al: Annotated[date | None, Query(description="Giorno compreso, ora italiana")] = None,
    dopo: Annotated[uuid.UUID | None, Query(description="Ultima voce ricevuta")] = None,
    limite: Limite = 50,
) -> list[DettaglioVoceAudit]:
    filtri = FiltriAudit(azione=azione, autore=autore, dal=dal, al=al)
    return [DettaglioVoceAudit.da(voce) for voce in await servizio.voci_audit(filtri, dopo, limite)]


@rotte.get("/audit/azioni", summary="Azioni che il registro può contenere")
async def azioni(_: AmministratoreCorrente) -> list[AzioneAudit]:
    return list(AzioneAudit)
