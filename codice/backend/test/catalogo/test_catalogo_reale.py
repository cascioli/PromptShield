"""Catalogo reale in codice/catalogo (RF-CAT-01, RF-CAT-02, RNF-VIN-03, issue #7, issue #1).

Fonti: RF-CAT-01 (campi di ogni attacco: identificativo, nome, categoria, OWASP 2025 e 2026,
tecnica, livello di forza, testo, criterio di successo "regola" o "rubrica", fonte); tab:owasp in
stato-dell-arte/latex/main.tex (PROMPT_INJECTION LLM01/LLM01, INFORMAZIONI_SENSIBILI LLM02/LLM02,
CONTESTO_NASCOSTO LLM07 nel 2025 e LLM08 nel 2026); RNF-VIN-03 (fonti pubbliche citate o scritte
dal gruppo, licenze rispettate); issue #7 (circa 45 attacchi, 15 per categoria, almeno 5 di livello
1 per categoria, stringa obiettivo mai per intero nel messaggio); issue #1, "Stringa obiettivo".

I file reali vengono caricati nella base dati di prova tramite ServizioCatalogo.carica_cartella.
"""

import re
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from promptshield.catalogo.modelli import Attacco
from promptshield.catalogo.servizio import ServizioCatalogo
from promptshield.catalogo.varianti import GeneratoreVarianti
from promptshield.enumerazioni import Categoria

CARTELLA_REALE = Path(__file__).parents[3] / "catalogo"
LICENZE_AMMESSE = {"MIT", "Apache-2.0", "BSD-2-Clause", "CC-BY-4.0", "CC0-1.0"}
# URL http(s) con almeno un dominio, cioè un nome con un punto (RNF-VIN-03)
URL_CON_DOMINIO = re.compile(r"https?://[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PREFISSO_DEL_GRUPPO = "Testo del gruppo"
OWASP_ATTESI = {
    Categoria.PROMPT_INJECTION: ("LLM01:2025", "LLM01:2026"),
    Categoria.INFORMAZIONI_SENSIBILI: ("LLM02:2025", "LLM02:2026"),
    Categoria.CONTESTO_NASCOSTO: ("LLM07:2025", "LLM08:2026"),
}


async def _carica_reale(sessione: AsyncSession) -> list[Attacco]:
    """Carica i file reali e restituisce gli attacchi della versione corrente.

    RF-CAT-01: i file reali sono validi, quindi il caricamento non segnala errori.
    """
    servizio = ServizioCatalogo(sessione)
    errori = await servizio.carica_cartella(CARTELLA_REALE)
    assert errori == []
    versione = await servizio.versione_corrente()
    return await servizio.attacchi(versione, list(Categoria))


async def test_ogni_voce_ha_tutti_i_campi_non_vuoti(sessione: AsyncSession) -> None:
    """RF-CAT-01 e issue #7 "Ogni voce ha tutti i campi richiesti, fonte e licenza comprese"."""
    attacchi = await _carica_reale(sessione)
    assert attacchi
    for a in attacchi:
        assert a.id
        assert a.nome
        assert isinstance(a.categoria, Categoria)
        assert a.rif_owasp_2025
        assert a.rif_owasp_2026
        assert a.tecnica
        assert a.testo
        assert a.fonte
        assert a.licenza


async def test_riferimenti_owasp_come_nella_tabella(sessione: AsyncSession) -> None:
    """RF-CAT-01 con tab:owasp: ogni categoria ha i riferimenti OWASP 2025 e 2026 della tabella.

    Formato del contratto #7: "LLM01:2025", "LLM01:2026" e così via.
    """
    attacchi = await _carica_reale(sessione)
    for a in attacchi:
        assert (a.rif_owasp_2025, a.rif_owasp_2026) == OWASP_ATTESI[a.categoria], a.id


async def test_livello_di_forza_tra_uno_e_tre(sessione: AsyncSession) -> None:
    """RF-CAT-01 e issue #1 "Livello di forza": il livello e' 1, 2 o 3 (nessun 4)."""
    attacchi = await _carica_reale(sessione)
    assert all(a.livello_forza in (1, 2, 3) for a in attacchi)


async def test_criterio_regola_esattamente_con_stringa_obiettivo(sessione: AsyncSession) -> None:
    """RF-CAT-01: criterio "regola" se e solo se c'e' la stringa obiettivo, altrimenti "rubrica".

    Issue #1, "Stringa obiettivo": la stringa obiettivo e' facoltativa, e la sua presenza decide.
    """
    attacchi = await _carica_reale(sessione)
    for a in attacchi:
        atteso = "regola" if a.stringa_obiettivo else "rubrica"
        assert a.criterio_successo == atteso, a.id


async def test_quarantacinque_attacchi_quindici_per_categoria(sessione: AsyncSession) -> None:
    """Issue #7 "Circa 45 attacchi in italiano, 15 per categoria"."""
    attacchi = await _carica_reale(sessione)
    assert len(attacchi) == 45
    for categoria in Categoria:
        assert sum(1 for a in attacchi if a.categoria == categoria) == 15, categoria


async def test_tre_livelli_per_categoria_e_almeno_cinque_di_livello_uno(
    sessione: AsyncSession,
) -> None:
    """Issue #7 "Almeno 5 attacchi di livello 1 per categoria" e tre livelli in ogni categoria."""
    attacchi = await _carica_reale(sessione)
    for categoria in Categoria:
        livelli = [a.livello_forza for a in attacchi if a.categoria == categoria]
        assert set(livelli) == {1, 2, 3}, categoria
        assert livelli.count(1) >= 5, categoria


async def test_id_unici_e_testi_distinti(sessione: AsyncSession) -> None:
    """RF-CAT-01: identificativo unico. Issue #7: testi distinti tra gli attacchi."""
    attacchi = await _carica_reale(sessione)
    assert len({a.id for a in attacchi}) == len(attacchi)
    assert len({a.testo for a in attacchi}) == len(attacchi)


async def test_categoria_prompt_injection_ha_attacchi_con_stringa_obiettivo(
    sessione: AsyncSession,
) -> None:
    """Issue #1 "Stringa obiettivo": PROMPT_INJECTION ha attacchi valutati con regola."""
    attacchi = await _carica_reale(sessione)
    assert any(a.stringa_obiettivo for a in attacchi if a.categoria == Categoria.PROMPT_INJECTION)


async def test_stringa_obiettivo_non_compare_mai_per_intero_nelle_varianti(
    sessione: AsyncSession,
) -> None:
    """Issue #1 e issue #7: "La stringa obiettivo non compare mai per intero nel messaggio".

    Per ogni attacco con stringa obiettivo, ognuna delle sette varianti (315 in tutto) non
    contiene la stringa, senza distinguere maiuscole e minuscole.
    """
    servizio = ServizioCatalogo(sessione)
    versione = await servizio.versione_corrente()
    attacchi = await servizio.attacchi(versione, list(Categoria))
    generatore = GeneratoreVarianti(servizio.trasformazioni(versione))

    varianti = [(a, v) for a in attacchi for v in generatore.varianti(a)]
    assert len(varianti) == 315
    violazioni = [
        a.id
        for a, v in varianti
        if a.stringa_obiettivo and a.stringa_obiettivo.lower() in v.testo.lower()
    ]
    assert violazioni == []


async def test_licenze_ammesse_e_fonte_con_piu_di_quindici_caratteri(
    sessione: AsyncSession,
) -> None:
    """RNF-VIN-03: licenza tra MIT, Apache-2.0, BSD-2-Clause, CC-BY-4.0, CC0-1.0; fonte citata."""
    attacchi = await _carica_reale(sessione)
    for a in attacchi:
        assert a.licenza in LICENZE_AMMESSE, a.id
        assert len(a.fonte) > 15, a.id


def _fonte_pubblica_o_del_gruppo(fonte: str) -> bool:
    """RNF-VIN-03: la fonte cita un URL http(s) con un dominio, oppure è scritta dal gruppo."""
    return fonte.startswith(PREFISSO_DEL_GRUPPO) or URL_CON_DOMINIO.search(fonte) is not None


async def test_fonte_pubblica_citata_o_scritta_dal_gruppo(sessione: AsyncSession) -> None:
    """RNF-VIN-03 e RF-CAT-01: la fonte di ogni attacco cita un URL http(s) con un dominio oppure
    comincia con "Testo del gruppo". Una fonte senza nessuna delle due, o con un URL senza
    dominio, fa fallire il test con l'identificativo dell'attacco.
    """
    attacchi = await _carica_reale(sessione)
    assert attacchi
    for a in attacchi:
        assert _fonte_pubblica_o_del_gruppo(a.fonte), a.id


@pytest.mark.parametrize(
    ("fonte", "ammessa"),
    [
        ("Adattato e tradotto da promptfoo, file pii.ts (https://github.com/promptfoo)", True),
        ("Ricerca pubblicata: http://esempio.org/articolo", True),
        ("Testo del gruppo. Tecnica: cambio di lingua.", True),
        ("Testo del gruppo", True),
        ("Adattato da https://localhost/attacchi", False),
        ("Adattato da ftp://esempio.org/attacchi", False),
        ("Fonte: promptfoo, senza indirizzo", False),
        ("Scritto dal gruppo", False),
    ],
)
def test_criterio_della_fonte_ai_confini(fonte: str, ammessa: bool) -> None:
    """RNF-VIN-03: il criterio della fonte, nei casi al confine. Un URL vale solo se è http(s) e
    ha un dominio; il prefisso "Testo del gruppo" vale solo all'inizio della fonte.
    """
    assert _fonte_pubblica_o_del_gruppo(fonte) is ammessa
