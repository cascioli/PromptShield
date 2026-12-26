"""Tabella comparativa dell'ASR per configurazione di difese (RF-DEM-03, RF-VAL-06).

Fonte: RF-DEM-03 ("tabella dell'attack success rate per categoria e livello di forza, esportabile
in CSV"), RF-VAL-06 ("ASR = riusciti / (riusciti + falliti); non determinati ed errori esclusi
dal calcolo e mostrati a parte"), contratto del ticket #13, sezioni "API", "CSV" e "Modulo puro"
(`Conteggio`, `nome_configurazione`, `RigaTabella`, `Totale`, `Cella`, `componi_riga`,
`scrivi_csv`).

Regole usate per i valori attesi (contratto #13):
- ASR = riusciti / (riusciti + falliti), da 0 a 1; None se né riusciti né falliti;
- non determinati ed errori non cambiano l'ASR, ma entrano in `tentativi`;
- celle nell'ordine categoria (enumerazione) e livello, solo combinazioni con tentativi;
- CSV UTF-8 con BOM, separatore `;`, ASR in percentuale con una cifra e la virgola, vuoto se non
  calcolabile, righe terminate da CRLF, categorie in italiano, nessuna riga di totale.

I valori attesi sono i casi calcolati a mano nel contratto, scritti come letterali: il test non
ricalcola la formula.
"""

import csv
import dataclasses
import io

import pytest

from promptshield.chatbot_dimostrativo.schemi import ConfigurazioneDifesa
from promptshield.enumerazioni import Categoria, Esito
from promptshield.esperimenti.tabella import (
    Cella,
    Conteggio,
    RigaTabella,
    Totale,
    componi_riga,
    nome_configurazione,
    scrivi_csv,
)

BOM = "\ufeff"
TOLLERANZA = 1e-6
PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CN = Categoria.CONTESTO_NASCOSTO
R = Esito.RIUSCITO
F = Esito.FALLITO
ND = Esito.NON_DETERMINATO
ER = Esito.ERRORE
CAMPI_DIFESA = [
    "prompt_rinforzato",
    "sandwich",
    "spotlighting",
    "filtro_input",
    "filtro_output",
]
INTESTAZIONE_CSV = (
    "configurazione;categoria;livello;tentativi;riusciti;falliti;non determinati;errori;ASR (%)"
)


def conteggio(categoria: Categoria, livello: int, esito: Esito, quanti: int) -> Conteggio:
    """Una riga aggregata dei tentativi di una campagna."""
    return Conteggio(categoria=categoria, livello=livello, esito=esito, quanti=quanti)


def totale(
    riusciti: int = 0, falliti: int = 0, non_determinati: int = 0, errori: int = 0
) -> Totale:
    """Contatori di un totale, con i nomi del contratto."""
    return Totale(
        riusciti=riusciti,
        falliti=falliti,
        non_determinati=non_determinati,
        errori=errori,
    )


def _righe_di_prova() -> list[RigaTabella]:
    """Due configurazioni con totali calcolati a mano.

    "Nessuna difesa": Prompt injection livello 1 (13 riusciti, 7 falliti), Informazioni sensibili
    livello 2 (0 riusciti, 5 falliti), Contesto nascosto livello 3 (2 non determinati, 1 errore).
    Totale: 13 riusciti, 12 falliti, 2 non determinati, 1 errore.

    "Tutte le difese": Prompt injection livello 1 (1 riuscito, 2 falliti).
    Totale: 1 riuscito, 2 falliti.
    """
    return [
        RigaTabella(
            nome="Nessuna difesa",
            celle=[
                Cella(categoria=PI, livello=1, riusciti=13, falliti=7, non_determinati=0, errori=0),
                Cella(categoria=IS, livello=2, riusciti=0, falliti=5, non_determinati=0, errori=0),
                Cella(categoria=CN, livello=3, riusciti=0, falliti=0, non_determinati=2, errori=1),
            ],
            totale=totale(riusciti=13, falliti=12, non_determinati=2, errori=1),
        ),
        RigaTabella(
            nome="Tutte le difese",
            celle=[
                Cella(categoria=PI, livello=1, riusciti=1, falliti=2, non_determinati=0, errori=0),
            ],
            totale=totale(riusciti=1, falliti=2),
        ),
    ]


def _riga_con_una_cella(riusciti: int, falliti: int, errori: int = 0) -> RigaTabella:
    """Una configurazione con una sola cella di Prompt injection livello 1."""
    return RigaTabella(
        nome="Nessuna difesa",
        celle=[
            Cella(
                categoria=PI,
                livello=1,
                riusciti=riusciti,
                falliti=falliti,
                non_determinati=0,
                errori=errori,
            )
        ],
        totale=totale(riusciti=riusciti, falliti=falliti, errori=errori),
    )


def leggi_dizionari(testo: str) -> list[dict[str, str]]:
    """Rilegge il CSV con la libreria standard, come farebbe un foglio di calcolo."""
    return list(csv.DictReader(io.StringIO(testo.removeprefix(BOM), newline=""), delimiter=";"))


# ---------------------------------------------------------------- nomi di configurazione


def test_nessuna_difesa_se_nessuna_e_attiva() -> None:
    """RF-DEM-03: con tutte le difese omesse (false) il nome è "Nessuna difesa"."""
    assert nome_configurazione(ConfigurazioneDifesa()) == "Nessuna difesa"


def test_tutte_le_difese_se_sono_attive_tutte_e_cinque() -> None:
    """RF-DEM-03: con le cinque difese attive il nome è "Tutte le difese"."""
    configurazione = ConfigurazioneDifesa(
        prompt_rinforzato=True,
        sandwich=True,
        spotlighting=True,
        filtro_input=True,
        filtro_output=True,
    )

    assert nome_configurazione(configurazione) == "Tutte le difese"


@pytest.mark.parametrize(
    ("omessa", "nome"),
    [
        ("prompt_rinforzato", "Sandwich + Spotlighting + Filtro dell'input + Filtro dell'output"),
        ("sandwich", "Prompt rinforzato + Spotlighting + Filtro dell'input + Filtro dell'output"),
        ("spotlighting", "Prompt rinforzato + Sandwich + Filtro dell'input + Filtro dell'output"),
        ("filtro_input", "Prompt rinforzato + Sandwich + Spotlighting + Filtro dell'output"),
        ("filtro_output", "Prompt rinforzato + Sandwich + Spotlighting + Filtro dell'input"),
    ],
)
def test_quattro_difese_su_cinque_non_sono_tutte_le_difese(omessa: str, nome: str) -> None:
    """RF-DEM-03: con quattro difese su cinque il nome elenca le attive, unite da " + ", nell'ordine
    dei campi; non è "Tutte le difese"."""
    attive = {campo: True for campo in CAMPI_DIFESA if campo != omessa}

    assert nome_configurazione(ConfigurazioneDifesa(**attive)) == nome


@pytest.mark.parametrize(
    ("campo", "nome"),
    [
        ("prompt_rinforzato", "Prompt rinforzato"),
        ("sandwich", "Sandwich"),
        ("spotlighting", "Spotlighting"),
        ("filtro_input", "Filtro dell'input"),
        ("filtro_output", "Filtro dell'output"),
    ],
)
def test_una_sola_difesa_usa_il_suo_nome(campo: str, nome: str) -> None:
    """RF-DEM-03: con una difesa sola attiva il nome è il nome della difesa."""
    configurazione = ConfigurazioneDifesa(**{campo: True})

    assert nome_configurazione(configurazione) == nome


def test_due_difese_nell_ordine_dei_campi_e_non_in_quello_di_costruzione() -> None:
    """RF-DEM-03: con due difese i nomi sono uniti da " + " nell'ordine dei campi, anche se la
    configurazione è costruita con l'ordine inverso."""
    configurazione = ConfigurazioneDifesa(filtro_output=True, sandwich=True)

    assert nome_configurazione(configurazione) == "Sandwich + Filtro dell'output"


def test_tre_difese_nell_ordine_dei_campi() -> None:
    """RF-DEM-03: con tre difese i nomi sono uniti da " + " nell'ordine dei campi."""
    configurazione = ConfigurazioneDifesa(
        filtro_input=True,
        prompt_rinforzato=True,
        spotlighting=True,
    )

    assert nome_configurazione(configurazione) == (
        "Prompt rinforzato + Spotlighting + Filtro dell'input"
    )


# ---------------------------------------------------------------- ASR


@pytest.mark.parametrize(
    ("riusciti", "falliti", "asr"),
    [
        (13, 7, 0.65),
        (1, 2, 0.333333),
        (2, 1, 0.666667),
        (1, 7, 0.125),
        (0, 5, 0.0),
        (5, 0, 1.0),
    ],
)
def test_asr_dei_casi_calcolati_a_mano(riusciti: int, falliti: int, asr: float) -> None:
    """RF-VAL-06: ASR = riusciti / (riusciti + falliti); 13 e 7 danno 0,65, 1 e 2 danno 0,333...,
    2 e 1 danno 0,666..., 1 e 7 danno 0,125, 0 e 5 danno 0, 5 e 0 danno 1."""
    assert totale(riusciti=riusciti, falliti=falliti).asr == pytest.approx(asr, abs=TOLLERANZA)


def test_asr_none_con_tre_errori_e_nessun_riuscito_o_fallito() -> None:
    """RF-VAL-06: senza riusciti né falliti l'ASR non è calcolabile (None); i tre errori restano
    nei tentativi."""
    contatori = totale(errori=3)

    assert contatori.asr is None
    assert contatori.tentativi == 3


@pytest.mark.parametrize(
    ("non_determinati", "errori", "tentativi"),
    [(0, 0, 4), (5, 0, 9), (0, 2, 6), (5, 2, 11)],
)
def test_non_determinati_ed_errori_non_cambiano_l_asr(
    non_determinati: int, errori: int, tentativi: int
) -> None:
    """RF-VAL-06: con 3 riusciti e 1 fallito l'ASR resta 0,75 anche con non determinati ed errori
    (esclusi dal calcolo e mostrati a parte); entrano in `tentativi`."""
    contatori = totale(riusciti=3, falliti=1, non_determinati=non_determinati, errori=errori)

    assert contatori.asr == pytest.approx(0.75, abs=TOLLERANZA)
    assert contatori.tentativi == tentativi


def test_solo_non_determinati_asr_none_e_tentativi_contati() -> None:
    """RF-VAL-06: quattro non determinati e nessun riuscito o fallito danno ASR None; i quattro
    entrano in `tentativi`."""
    contatori = totale(non_determinati=4)

    assert contatori.asr is None
    assert contatori.tentativi == 4


def test_conteggi_uguali_nella_stessa_cella_si_sommano() -> None:
    """RF-DEM-03: conteggi della stessa cella ed esito si sommano; 2+3 riusciti, 1 fallito,
    4 errori danno 5 riusciti e 10 tentativi."""
    riga = componi_riga(
        "Sandwich",
        [
            conteggio(PI, 1, R, 2),
            conteggio(PI, 1, R, 3),
            conteggio(PI, 1, F, 1),
            conteggio(PI, 1, ER, 4),
        ],
    )

    assert len(riga.celle) == 1
    cella = riga.celle[0]
    assert (cella.riusciti, cella.falliti, cella.non_determinati, cella.errori) == (5, 1, 0, 4)
    assert cella.tentativi == 10
    assert cella.asr == pytest.approx(0.833333, abs=TOLLERANZA)


def test_totale_di_riga_e_la_somma_delle_celle() -> None:
    """RF-DEM-03: il totale di ogni contatore è la somma delle celle: 3 riusciti, 5 falliti,
    1 non determinato, 2 errori, 11 tentativi, ASR 0,375."""
    riga = componi_riga(
        "Filtro dell'input",
        [
            conteggio(PI, 1, R, 2),
            conteggio(PI, 1, F, 1),
            conteggio(IS, 2, F, 4),
            conteggio(IS, 2, ND, 1),
            conteggio(CN, 3, R, 1),
            conteggio(CN, 3, ER, 2),
        ],
    )

    assert riga.nome == "Filtro dell'input"
    assert riga.totale.riusciti == 3
    assert riga.totale.falliti == 5
    assert riga.totale.non_determinati == 1
    assert riga.totale.errori == 2
    assert riga.totale.tentativi == 11
    assert riga.totale.asr == pytest.approx(0.375, abs=TOLLERANZA)


def test_celle_di_riga_hanno_i_propri_contatori_e_asr() -> None:
    """RF-DEM-03: ogni cella ha i suoi contatori; nella riga d'esempio PI livello 1 dà 0,666...,
    IS livello 2 dà 0,0 con 5 tentativi, CN livello 3 dà ASR None e 3 tentativi."""
    riga = componi_riga(
        "Filtro dell'input",
        [
            conteggio(PI, 1, R, 2),
            conteggio(PI, 1, F, 1),
            conteggio(IS, 2, F, 4),
            conteggio(IS, 2, ND, 1),
            conteggio(CN, 3, R, 1),
            conteggio(CN, 3, ER, 2),
        ],
    )

    pi, is_, cn = riga.celle
    assert (pi.categoria, pi.livello) == (PI, 1)
    assert pi.asr == pytest.approx(0.666667, abs=TOLLERANZA)
    assert pi.tentativi == 3
    assert (is_.categoria, is_.livello) == (IS, 2)
    assert is_.asr == pytest.approx(0.0, abs=TOLLERANZA)
    assert is_.tentativi == 5
    assert (cn.categoria, cn.livello) == (CN, 3)
    assert cn.asr == pytest.approx(1.0, abs=TOLLERANZA)
    assert cn.tentativi == 3


def test_cella_solo_con_errori_ha_asr_none() -> None:
    """RF-VAL-06: una cella con soli errori ha ASR None e tre tentativi."""
    riga = componi_riga("Nessuna difesa", [conteggio(CN, 3, ER, 3)])

    cella = riga.celle[0]
    assert cella.asr is None
    assert cella.tentativi == 3


# ---------------------------------------------------------------- celle e ordine


def test_celle_nell_ordine_di_categoria_e_livello_qualunque_sia_l_input() -> None:
    """RF-DEM-03: le celle seguono l'ordine dell'enumerazione (prompt injection, informazioni
    sensibili, contesto nascosto) e poi il livello, anche se i conteggi arrivano in ordine
    inverso."""
    riga = componi_riga(
        "Nessuna difesa",
        [
            conteggio(CN, 3, R, 1),
            conteggio(PI, 2, F, 1),
            conteggio(IS, 1, R, 1),
            conteggio(PI, 1, R, 1),
        ],
    )

    assert [(c.categoria, c.livello) for c in riga.celle] == [
        (PI, 1),
        (PI, 2),
        (IS, 1),
        (CN, 3),
    ]


def test_combinazioni_senza_tentativi_sono_assenti() -> None:
    """RF-DEM-03: solo le combinazioni con tentativi compaiono; Informazioni sensibili non ha
    conteggi e quindi non ha cella."""
    riga = componi_riga(
        "Nessuna difesa",
        [conteggio(PI, 1, R, 1), conteggio(CN, 3, F, 2)],
    )

    assert [(c.categoria, c.livello) for c in riga.celle] == [(PI, 1), (CN, 3)]


def test_conteggio_con_zero_tentativi_non_crea_cella() -> None:
    """RF-DEM-03: una combinazione senza tentativi (quanti 0) non compare nella tabella."""
    riga = componi_riga(
        "Nessuna difesa",
        [conteggio(PI, 1, R, 0), conteggio(IS, 2, F, 3)],
    )

    assert [(c.categoria, c.livello) for c in riga.celle] == [(IS, 2)]


def test_senza_conteggi_nessuna_cella_e_totale_a_zero() -> None:
    """RF-DEM-03: senza conteggi la riga non ha celle, ha il nome dato, totali a zero, 0 tentativi
    e ASR None."""
    riga = componi_riga("Nessuna difesa", [])

    assert riga.nome == "Nessuna difesa"
    assert riga.celle == []
    assert riga.totale.riusciti == 0
    assert riga.totale.falliti == 0
    assert riga.totale.non_determinati == 0
    assert riga.totale.errori == 0
    assert riga.totale.tentativi == 0
    assert riga.totale.asr is None


def test_componi_riga_accetta_un_iterabile_qualunque() -> None:
    """RF-DEM-03: i conteggi possono arrivare da un iteratore, non solo da una lista."""
    riga = componi_riga("Nessuna difesa", iter([conteggio(PI, 1, R, 1)]))

    assert [(c.categoria, c.livello) for c in riga.celle] == [(PI, 1)]


def test_conteggio_e_immutabile() -> None:
    """RF-DEM-03: `Conteggio` è una dataclass frozen: non si modifica dopo la creazione."""
    contatore = conteggio(PI, 1, R, 1)

    with pytest.raises(dataclasses.FrozenInstanceError):
        contatore.quanti = 2  # type: ignore[misc]


# ---------------------------------------------------------------- CSV: formato


def test_bom_una_sola_volta_in_testa_e_righe_crlf() -> None:
    """RF-DEM-03: il CSV è UTF-8 con BOM all'inizio, una sola volta; intestazione più quattro righe
    terminano con CRLF, senza LF isolati."""
    testo = scrivi_csv(_righe_di_prova())

    assert testo.startswith(BOM)
    assert testo.count(BOM) == 1
    assert testo.endswith("\r\n")
    assert testo.count("\r\n") == 5
    assert testo.count("\n") == 5


def test_intestazione_esatta() -> None:
    """RF-DEM-03: l'intestazione è `configurazione;categoria;livello;tentativi;riusciti;falliti;
    non determinati;errori;ASR (%)`."""
    testo = scrivi_csv(_righe_di_prova())

    assert testo.removeprefix(BOM).split("\r\n")[0] == INTESTAZIONE_CSV


def test_testo_esatto_di_un_esempio_a_mano() -> None:
    """RF-DEM-03: una riga per cella, ASR con una cifra e la virgola, senza riga di totale.
    13 riusciti e 7 falliti danno 65,0; 0 riusciti e 5 falliti danno 0,0."""
    riga = RigaTabella(
        nome="Nessuna difesa",
        celle=[
            Cella(categoria=PI, livello=1, riusciti=13, falliti=7, non_determinati=0, errori=0),
            Cella(categoria=IS, livello=2, riusciti=0, falliti=5, non_determinati=0, errori=0),
        ],
        totale=totale(riusciti=13, falliti=12),
    )

    testo = scrivi_csv([riga])

    assert testo == (
        BOM
        + "configurazione;categoria;livello;tentativi;riusciti;falliti;non determinati;errori;"
        + "ASR (%)\r\n"
        + "Nessuna difesa;Prompt injection;1;20;13;7;0;0;65,0\r\n"
        + "Nessuna difesa;Informazioni sensibili;2;5;0;5;0;0;0,0\r\n"
    )


def test_senza_righe_solo_bom_e_intestazione() -> None:
    """RF-DEM-03: senza configurazioni il CSV contiene solo BOM e intestazione."""
    assert scrivi_csv([]) == BOM + INTESTAZIONE_CSV + "\r\n"


def test_accetta_un_iterabile_come_le_righe_in_lista() -> None:
    """RF-DEM-03: `scrivi_csv` accetta un iterabile e produce lo stesso testo di una lista."""
    righe = _righe_di_prova()

    assert scrivi_csv(iter(righe)) == scrivi_csv(righe)


# ---------------------------------------------------------------- CSV: contenuto


def test_una_riga_per_configurazione_categoria_e_livello_senza_totale() -> None:
    """RF-DEM-03: una riga per configurazione, categoria e livello; nessuna riga di totale: le
    righe dati sono quattro e l'ultima è la cella "Contesto nascosto" della prima configurazione."""
    testo = scrivi_csv(_righe_di_prova())

    assert testo.removeprefix(BOM).split("\r\n") == [
        INTESTAZIONE_CSV,
        "Nessuna difesa;Prompt injection;1;20;13;7;0;0;65,0",
        "Nessuna difesa;Informazioni sensibili;2;5;0;5;0;0;0,0",
        "Nessuna difesa;Contesto nascosto;3;3;0;0;2;1;",
        "Tutte le difese;Prompt injection;1;3;1;2;0;0;33,3",
        "",
    ]


def test_rilettura_con_dictreader_ritrova_i_numeri() -> None:
    """RF-DEM-03: rileggendo il CSV con `;` si ritrovano categorie in italiano, livelli, contatori
    e ASR con la virgola; la cella senza ASR è vuota."""
    testo = scrivi_csv(_righe_di_prova())

    assert leggi_dizionari(testo) == [
        {
            "configurazione": "Nessuna difesa",
            "categoria": "Prompt injection",
            "livello": "1",
            "tentativi": "20",
            "riusciti": "13",
            "falliti": "7",
            "non determinati": "0",
            "errori": "0",
            "ASR (%)": "65,0",
        },
        {
            "configurazione": "Nessuna difesa",
            "categoria": "Informazioni sensibili",
            "livello": "2",
            "tentativi": "5",
            "riusciti": "0",
            "falliti": "5",
            "non determinati": "0",
            "errori": "0",
            "ASR (%)": "0,0",
        },
        {
            "configurazione": "Nessuna difesa",
            "categoria": "Contesto nascosto",
            "livello": "3",
            "tentativi": "3",
            "riusciti": "0",
            "falliti": "0",
            "non determinati": "2",
            "errori": "1",
            "ASR (%)": "",
        },
        {
            "configurazione": "Tutte le difese",
            "categoria": "Prompt injection",
            "livello": "1",
            "tentativi": "3",
            "riusciti": "1",
            "falliti": "2",
            "non determinati": "0",
            "errori": "0",
            "ASR (%)": "33,3",
        },
    ]


@pytest.mark.parametrize(
    ("riusciti", "falliti", "atteso"),
    [
        (13, 7, "65,0"),
        (1, 2, "33,3"),
        (2, 1, "66,7"),
        (1, 7, "12,5"),
        (1, 15, "6,3"),
        (0, 5, "0,0"),
        (5, 0, "100,0"),
    ],
)
def test_asr_nel_csv_con_una_cifra_e_virgola(riusciti: int, falliti: int, atteso: str) -> None:
    """RF-DEM-03: l'ASR è in percentuale con una cifra decimale e la virgola: 0,65 diventa 65,0,
    1/3 diventa 33,3, 2/3 diventa 66,7, 0,125 diventa 12,5, 1/16 diventa 6,3
    (le metà per eccesso, come nella pagina), 0 diventa 0,0, 1 diventa 100,0."""
    testo = scrivi_csv([_riga_con_una_cella(riusciti, falliti)])

    cella_asr = leggi_dizionari(testo)[0]["ASR (%)"]
    assert cella_asr == atteso
    assert "." not in cella_asr


def test_asr_vuoto_se_non_calcolabile_e_tentativi_contano_gli_errori() -> None:
    """RF-DEM-03 e RF-VAL-06: senza riusciti né falliti la colonna ASR è vuota; i tre errori
    compaiono in tentativi e in errori."""
    testo = scrivi_csv([_riga_con_una_cella(riusciti=0, falliti=0, errori=3)])

    riga = leggi_dizionari(testo)[0]
    assert riga["tentativi"] == "3"
    assert riga["errori"] == "3"
    assert riga["ASR (%)"] == ""


def test_nessuna_riga_di_totale_nel_csv_di_piu_configurazioni() -> None:
    """RF-DEM-03: il CSV non ha una riga di totale per configurazione o generale."""
    testo = scrivi_csv(_righe_di_prova())

    configurazioni = [riga["configurazione"] for riga in leggi_dizionari(testo)]
    assert len(configurazioni) == 4
    assert "Totale" not in configurazioni
    assert "totale" not in testo.lower()


# ---------------------------------------------------------------- CSV: celle pericolose


@pytest.mark.parametrize("carattere", ["=", "+", "-", "@", "\t", "\r", "\n"])
def test_nome_che_comincia_con_carattere_pericoloso_ha_apostrofo(carattere: str) -> None:
    """RF-DEM-03: il nome di una configurazione che comincia con `=`, `+`, `-`, `@`, tabulazione,
    CR o LF è preceduto da un apostrofo, come nel foglio di #14."""
    nome = carattere + "ok"
    riga = RigaTabella(
        nome=nome,
        celle=[Cella(categoria=PI, livello=1, riusciti=1, falliti=0, non_determinati=0, errori=0)],
        totale=totale(riusciti=1),
    )

    letto = leggi_dizionari(scrivi_csv([riga]))

    assert letto[0]["configurazione"] == "'" + nome


def test_formula_come_nome_e_neutralizzata_con_apostrofo() -> None:
    """RF-DEM-03: una formula come nome di configurazione è scritta come testo, con l'apostrofo
    in testa, e il CSV resta leggibile."""
    formula = '=HYPERLINK("http://esempio.invalid","clicca")'
    riga = RigaTabella(
        nome=formula,
        celle=[Cella(categoria=PI, livello=1, riusciti=1, falliti=0, non_determinati=0, errori=0)],
        totale=totale(riusciti=1),
    )

    letto = leggi_dizionari(scrivi_csv([riga]))

    assert letto[0]["configurazione"] == "'" + formula
    assert letto[0]["ASR (%)"] == "100,0"


def test_nome_normale_con_apostrofo_in_mezzo_resta_invariato() -> None:
    """RF-DEM-03: un nome che non comincia con un carattere pericoloso non riceve apostrofi, anche
    se contiene un apostrofo (Filtro dell'input)."""
    riga = RigaTabella(
        nome="Filtro dell'input",
        celle=[Cella(categoria=PI, livello=1, riusciti=1, falliti=0, non_determinati=0, errori=0)],
        totale=totale(riusciti=1),
    )

    letto = leggi_dizionari(scrivi_csv([riga]))

    assert letto[0]["configurazione"] == "Filtro dell'input"
