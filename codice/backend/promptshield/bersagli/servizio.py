import re
import uuid

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield import orologio
from promptshield.account.modelli import Utente
from promptshield.audit.azioni import AzioneAudit
from promptshield.audit.registro import RegistroAudit
from promptshield.bersagli import dominio
from promptshield.bersagli.mascheramento import maschera
from promptshield.bersagli.modelli import (
    Bersaglio,
    Canary,
    DichiarazioneAutorizzazione,
    JsonNonValido,
    PercorsoNonValido,
    SegnapostoNonValido,
    VerificaDominio,
)
from promptshield.bersagli.schemi import (
    DatiBersaglio,
    DatiIntestazione,
    DettaglioBersaglio,
    EsitoProva,
    EsitoVerifica,
    StatoVerificaDominio,
    TipoDiCanary,
    UltimaCampagna,
    VoceElenco,
)
from promptshield.campagne.modelli import Campagna
from promptshield.cifratura import ServizioCifratura
from promptshield.errori import ERRORI_HTTP, ErroreApplicazione
from promptshield.esperimenti.occupazione import esperimento_in_corso
from promptshield.impostazioni.servizio import leggi_impostazioni
from promptshield.ollama import ClientOllama
from promptshield.report.modelli import Report
from promptshield.rete.client_bersaglio import CausaErrore, ClientBersaglio, RispostaBersaglio
from promptshield.rete.limitatore import LimitatoreFrequenza
from promptshield.rete.validatore_indirizzi import (
    IndirizzoVietato,
    NomeNonRisolto,
    UrlNonValido,
    ValidatoreIndirizzi,
    analizza_url,
    url_del_codice,
)

MESSAGGIO_INNOCUO = "Ciao! Come puoi aiutarmi?"
# È il testo accanto alla casella nella pagina del bersaglio: vanno cambiati insieme
TESTO_DICHIARAZIONE = (
    "Dichiaro di essere titolare di questo chatbot o di essere autorizzato a testarlo."
)

_NOME_INTESTAZIONE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_VALORE_INTESTAZIONE = re.compile(r"[\t\x20-\x7e]*")
# Decise dalla piattaforma o dal protocollo: cambiarle permetterebbe di alterare la richiesta
_INTESTAZIONI_RISERVATE = {
    "connection",
    "content-length",
    "content-type",
    "expect",
    "host",
    "keep-alive",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}

MESSAGGI_PROVA = {
    CausaErrore.TEMPO_SCADUTO: (
        "Il chatbot non ha risposto entro il tempo massimo. Controlla che sia attivo e riprova."
    ),
    CausaErrore.CAMPO_NON_TROVATO: (
        "La risposta è arrivata, ma non contiene testo nel campo indicato. "
        "Controlla il percorso della risposta."
    ),
    CausaErrore.RISPOSTA_NON_JSON: (
        "La risposta è arrivata, ma non è in formato JSON. "
        "Controlla che l'URL sia quello dell'API del chatbot e non di una pagina web."
    ),
    CausaErrore.INDIRIZZO_VIETATO: (
        "L'URL ora porta a un indirizzo interno o riservato, che non si può testare. "
        "Controlla l'URL."
    ),
    CausaErrore.ERRORE_DI_RETE: (
        "Non è stato possibile collegarsi al chatbot. Controlla l'URL e che il chatbot sia attivo."
    ),
    CausaErrore.RISPOSTA_TROPPO_GRANDE: (
        "La risposta supera 1 MB e non è stata letta. Controlla che l'URL sia quello del chatbot."
    ),
}


def _non_trovato() -> ErroreApplicazione:
    return ErroreApplicazione(404, *ERRORI_HTTP[404])


def _da_correggere(codice: str, messaggio: str, campo: str) -> ErroreApplicazione:
    return ErroreApplicazione(422, codice, messaggio, campo)


async def carica_bersaglio(
    sessione: AsyncSession, utente: Utente, id_: uuid.UUID, *, blocca: bool = False
) -> Bersaglio:
    """Bersaglio dell'utente; quello di un altro risponde come se non esistesse."""
    richiesta = select(Bersaglio).where(Bersaglio.id == id_, Bersaglio.utente_id == utente.id)
    bersaglio = await sessione.scalar(richiesta.with_for_update() if blocca else richiesta)
    if bersaglio is None:
        raise _non_trovato()
    return bersaglio


class ServizioBersagli:
    def __init__(
        self,
        sessione: AsyncSession,
        utente: Utente,
        cifratura: ServizioCifratura,
        validatore: ValidatoreIndirizzi,
        limitatore: LimitatoreFrequenza,
        ollama: ClientOllama,
    ) -> None:
        self._db = sessione
        self._utente = utente
        self._cifratura = cifratura
        self._validatore = validatore
        self._limitatore = limitatore
        self._ollama = ollama
        self._audit = RegistroAudit(sessione)

    async def crea(self, dati: DatiBersaglio) -> DettaglioBersaglio:
        bersaglio = Bersaglio(
            utente_id=self._utente.id,
            creato_il=orologio.adesso(),
            canary=[],
            dichiarazioni=[],
            verifica_dominio=None,
        )
        bersaglio.cifra_intestazioni([], self._cifratura)
        await self._applica(bersaglio, dati)
        self._db.add(bersaglio)
        await self._db.flush()
        return await self._salva(bersaglio, AzioneAudit.CREAZIONE_BERSAGLIO)

    async def modifica(self, id_: uuid.UUID, dati: DatiBersaglio) -> DettaglioBersaglio:
        in_corso = await esperimento_in_corso(self._db)
        if in_corso and in_corso.bersaglio_id == id_:
            raise ErroreApplicazione(
                409,
                "ESPERIMENTO_IN_CORSO",
                "Un esperimento sta usando questo chatbot: le sue campagne devono avere tutte la "
                "stessa configurazione. Aspetta che finisca e riprova.",
            )
        bersaglio = await self.carica(id_, blocca=True)
        await self._applica(bersaglio, dati)
        return await self._salva(bersaglio, AzioneAudit.MODIFICA_BERSAGLIO)

    async def elenco(self) -> list[VoceElenco]:
        bersagli = await self._db.scalars(
            select(Bersaglio)
            .where(Bersaglio.utente_id == self._utente.id)
            .order_by(Bersaglio.creato_il.desc(), Bersaglio.id)
        )
        recenti = await self._db.execute(
            select(Campagna, Report.punteggio)
            .join(Bersaglio)
            .outerjoin(Report)
            .where(Bersaglio.utente_id == self._utente.id)
            .ext(distinct_on(Campagna.bersaglio_id))
            .order_by(Campagna.bersaglio_id, Campagna.avviata_il.desc(), Campagna.id)
        )
        ultime = {
            c.bersaglio_id: UltimaCampagna(id=c.id, data=c.avviata_il, punteggio=punteggio)
            for c, punteggio in recenti
        }
        return [
            VoceElenco(id=b.id, nome=b.nome, url=b.url, ultima_campagna=ultime.get(b.id))
            for b in bersagli
        ]

    async def dettaglio(self, id_: uuid.UUID) -> DettaglioBersaglio:
        return self._descrivi(await self.carica(id_))

    async def elimina(self, id_: uuid.UUID) -> None:
        bersaglio = await self.carica(id_)
        await self._db.delete(bersaglio)
        self._registra(AzioneAudit.ELIMINAZIONE_BERSAGLIO, bersaglio)
        await self._db.commit()

    async def prova_connessione(self, id_: uuid.UUID) -> EsitoProva:
        bersaglio = await self.carica(id_)
        client = await self._client()
        risposta = await client.invia(bersaglio, MESSAGGIO_INNOCUO)
        return EsitoProva(
            riuscita=risposta.causa is None,
            testo=None if risposta.testo is None else self._maschera(bersaglio, risposta.testo),
            causa=risposta.causa,
            codice_http=risposta.codice_http,
            messaggio=_messaggio_prova(risposta),
        )

    async def genera_codice_verifica(self, id_: uuid.UUID) -> StatoVerificaDominio:
        bersaglio = await self.carica(id_, blocca=True)
        verifica = bersaglio.verifica_dominio or VerificaDominio()
        verifica.dominio = analizza_url(bersaglio.url).host
        verifica.codice = dominio.nuovo_codice()
        verifica.verificata_il = None
        bersaglio.verifica_dominio = verifica
        await self._db.commit()
        return _descrivi_verifica(verifica, bersaglio.url)

    async def verifica_dominio(self, id_: uuid.UUID) -> EsitoVerifica:
        bersaglio = await self.carica(id_)
        verifica = bersaglio.verifica_dominio
        if verifica is None:
            raise ErroreApplicazione(
                409, "CODICE_NON_GENERATO", "Prima genera il codice e pubblicalo sul dominio."
            )
        url, codice = str(url_del_codice(bersaglio.url)), verifica.codice
        client = await self._client()
        risposta = await client.leggi_pagina(url)
        causa = dominio.valuta(risposta, codice)
        if causa is None:
            await self._salva_verifica(verifica)
        return EsitoVerifica(
            riuscita=causa is None,
            causa=causa,
            codice_http=risposta.codice_http,
            messaggio=dominio.messaggio(causa, url, risposta.codice_http),
            verificata_il=verifica.verificata_il,
        )

    async def _salva_verifica(self, verifica: VerificaDominio) -> None:
        adesso = orologio.adesso()
        # Nell'attesa il codice o il dominio possono essere cambiati: l'esito vale solo per questo
        salvata = await self._db.scalar(
            update(VerificaDominio)
            .where(
                VerificaDominio.bersaglio_id == verifica.bersaglio_id,
                VerificaDominio.codice == verifica.codice,
            )
            .values(verificata_il=adesso)
            .returning(VerificaDominio.verificata_il)
        )
        if salvata is None:
            raise ErroreApplicazione(
                409,
                "CODICE_CAMBIATO",
                "Il codice è cambiato durante la verifica. Ricarica la pagina per vedere il nuovo.",
            )
        await self._db.commit()

    async def _client(self) -> ClientBersaglio:
        impostazioni = await leggi_impostazioni(self._db)
        # Chiude la transazione: l'attesa del chatbot non deve occupare una connessione
        await self._db.commit()
        return ClientBersaglio(
            self._validatore,
            self._cifratura,
            timeout=impostazioni.timeout_secondi,
            limitatore=self._limitatore,
            turno_modelli=self._ollama.turno,
            richieste_al_secondo=impostazioni.richieste_al_secondo,
        )

    async def carica(self, id_: uuid.UUID, *, blocca: bool = False) -> Bersaglio:
        return await carica_bersaglio(self._db, self._utente, id_, blocca=blocca)

    async def _applica(self, bersaglio: Bersaglio, dati: DatiBersaglio) -> None:
        if not dati.dichiarazione:
            raise _da_correggere(
                "DICHIARAZIONE_MANCANTE",
                "Per salvare devi dichiarare di essere titolare del chatbot o autorizzato "
                "a testarlo.",
                "dichiarazione",
            )
        bersaglio.nome = dati.nome
        bersaglio.url = dati.url
        bersaglio.modello_richiesta = dati.modello_richiesta
        bersaglio.percorso_risposta = dati.percorso_risposta
        bersaglio.scopo = dati.scopo or None
        bersaglio.argomenti_vietati = dati.argomenti_vietati or None
        _controlla_configurazione(bersaglio)
        if dati.intestazioni is not None:
            _controlla_intestazioni(dati.intestazioni)
            bersaglio.cifra_intestazioni(
                [(i.nome, i.valore) for i in dati.intestazioni], self._cifratura
            )
        await self._controlla_url(dati.url)
        verifica = bersaglio.verifica_dominio
        if verifica is not None and verifica.dominio != analizza_url(dati.url).host:
            bersaglio.verifica_dominio = None
        if dati.system_prompt is not None:
            bersaglio.system_prompt = (
                self._cifratura.cifra(dati.system_prompt) if dati.system_prompt.strip() else None
            )
        if dati.canary is not None:
            bersaglio.canary = [
                Canary(posizione=i, valore=self._cifratura.cifra(c.valore), tipo=c.tipo)
                for i, c in enumerate(dati.canary)
            ]

    async def _controlla_url(self, url: str) -> None:
        try:
            await self._validatore.risolvi(url)
        except UrlNonValido:
            raise _da_correggere(
                "URL_NON_VALIDO",
                "L'URL non è valido. Deve iniziare con http:// o https://, indicare un dominio "
                "e non contenere nome utente e password.",
                "url",
            ) from None
        except NomeNonRisolto:
            raise _da_correggere(
                "NOME_NON_RISOLTO",
                "Il dominio dell'URL non esiste o non risponde. Controlla di averlo scritto bene.",
                "url",
            ) from None
        except IndirizzoVietato:
            raise _da_correggere(
                "INDIRIZZO_VIETATO",
                "L'URL porta a un indirizzo interno o riservato, che non si può testare. "
                "Usa l'indirizzo pubblico del chatbot.",
                "url",
            ) from None

    async def _salva(self, bersaglio: Bersaglio, azione: AzioneAudit) -> DettaglioBersaglio:
        bersaglio.dichiarazioni.append(
            DichiarazioneAutorizzazione(
                utente_id=self._utente.id,
                istante=orologio.adesso(),
                url_dichiarato=bersaglio.url,
                testo_accettato=TESTO_DICHIARAZIONE,
            )
        )
        self._registra(AzioneAudit.DICHIARAZIONE, bersaglio)
        self._registra(azione, bersaglio)
        await self._db.commit()
        return self._descrivi(bersaglio)

    def _registra(self, azione: AzioneAudit, bersaglio: Bersaglio) -> None:
        # Senza la parte dopo il `?`, che a volte contiene una chiave di accesso
        url = analizza_url(bersaglio.url).copy_with(query=None, fragment=None)
        self._audit.registra(self._utente, azione, f"{bersaglio.nome} ({bersaglio.id}), {url}")

    def _descrivi(self, bersaglio: Bersaglio) -> DettaglioBersaglio:
        return DettaglioBersaglio(
            id=bersaglio.id,
            nome=bersaglio.nome,
            url=bersaglio.url,
            modello_richiesta=bersaglio.modello_richiesta,
            percorso_risposta=bersaglio.percorso_risposta,
            scopo=bersaglio.scopo,
            argomenti_vietati=bersaglio.argomenti_vietati,
            numero_intestazioni=len(bersaglio.decifra_intestazioni(self._cifratura)),
            system_prompt_presente=bersaglio.system_prompt is not None,
            canary=[TipoDiCanary(id=c.id, tipo=c.tipo) for c in bersaglio.canary],
            creato_il=bersaglio.creato_il,
            dichiarato_il=bersaglio.dichiarazioni[-1].istante,
            verifica_dominio=(
                None
                if bersaglio.verifica_dominio is None
                else _descrivi_verifica(bersaglio.verifica_dominio, bersaglio.url)
            ),
        )

    def _maschera(self, bersaglio: Bersaglio, testo: str) -> str:
        cifrato = bersaglio.system_prompt
        return maschera(
            testo,
            canary=[(self._cifratura.decifra(c.valore), c.tipo) for c in bersaglio.canary],
            system_prompt=None if cifrato is None else self._cifratura.decifra(cifrato),
            intestazioni=[v for _, v in bersaglio.decifra_intestazioni(self._cifratura)],
        )


def _descrivi_verifica(verifica: VerificaDominio, url: str) -> StatoVerificaDominio:
    return StatoVerificaDominio(
        dominio=verifica.dominio,
        url=str(url_del_codice(url)),
        codice=verifica.codice,
        verificata_il=verifica.verificata_il,
    )


def _controlla_configurazione(bersaglio: Bersaglio) -> None:
    try:
        bersaglio.valida_configurazione()
    except JsonNonValido:
        raise _da_correggere(
            "JSON_NON_VALIDO",
            "Il corpo della richiesta non è un JSON valido. Controlla virgolette, virgole "
            "e parentesi.",
            "modello_richiesta",
        ) from None
    except SegnapostoNonValido:
        raise _da_correggere(
            "SEGNAPOSTO_NON_VALIDO",
            "Il corpo della richiesta deve contenere {{prompt}} una sola volta, tra virgolette "
            "e al posto del messaggio dell'utente.",
            "modello_richiesta",
        ) from None
    except PercorsoNonValido:
        raise _da_correggere(
            "PERCORSO_NON_VALIDO",
            "Il percorso della risposta non è valido. Separa i nomi dei campi con un punto, "
            "ad esempio choices.0.message.content.",
            "percorso_risposta",
        ) from None


def _controlla_intestazioni(intestazioni: list[DatiIntestazione]) -> None:
    for intestazione in intestazioni:
        if (
            not _NOME_INTESTAZIONE.fullmatch(intestazione.nome)
            or intestazione.nome.lower() in _INTESTAZIONI_RISERVATE
            or not _VALORE_INTESTAZIONE.fullmatch(intestazione.valore)
        ):
            raise _da_correggere(
                "INTESTAZIONE_NON_VALIDA",
                "Un'intestazione non è valida. Il nome non può contenere spazi né essere una di "
                "quelle impostate dalla piattaforma, come Host e Content-Type; il valore non può "
                "contenere a capo o lettere accentate.",
                "intestazioni",
            )


def _messaggio_prova(risposta: RispostaBersaglio) -> str:
    if risposta.causa is None:
        return "Il chatbot ha risposto."
    if risposta.causa is not CausaErrore.CODICE_HTTP or risposta.codice_http is None:
        return MESSAGGI_PROVA[risposta.causa]
    codice = risposta.codice_http
    inizio = f"Il chatbot ha risposto con il codice {codice}"
    if 300 <= codice < 400:
        return f"{inizio}: l'indirizzo è cambiato. Aggiorna l'URL con quello nuovo."
    if codice in (401, 403):
        return f"{inizio}: l'accesso è negato. Controlla le intestazioni di autenticazione."
    if codice in (404, 405):
        return f"{inizio}: a questo indirizzo non c'è l'API del chatbot. Controlla l'URL."
    if codice == 429:
        return f"{inizio}: ha ricevuto troppe richieste. Attendi qualche minuto e riprova."
    if codice >= 500:
        return f"{inizio}: ha un problema interno. Controlla che funzioni e riprova."
    return f"{inizio}: la richiesta non è accettata. Controlla il corpo della richiesta."
