"""Varianti, scelta e ripetizioni (RF-CAT-02, RNF-AFF-03, issue #1, issue #7).

Fonti: issue #1, punti "Intensità", "Livello di forza di una variante" e "Stringa obiettivo";
issue #7, criteri di accettazione su varianti, livelli, quote e determinismo; RF-CAT-02;
RNF-AFF-03 ("a parità di catalogo, configurazione e seme, la sequenza dei messaggi è identica").

Regole usate per i valori attesi (issue #1 e contratto #7):
- 7 varianti per attacco: originale, 4 trasformazioni singole, 2 combinazioni.
- Livello della variante: livello dell'attacco +1 con una trasformazione, +2 con una combinazione,
  massimo 3.
- RAPIDA 30 varianti, STANDARD 100, APPROFONDITA tutte.
- Quota per categoria: divisione intera; il resto va alle prime categorie nell'ordine
  PROMPT_INJECTION, INFORMAZIONI_SENSIBILI, CONTESTO_NASCOSTO.
- Dentro una categoria, la quota si divide allo stesso modo tra i livelli 1, 2, 3
  (il resto ai primi). Cio' che un livello non copre passa al livello successivo; se manca anche
  al 3, si torna ai livelli con varianti ancora libere.

Catalogo sintetico: per ogni categoria 5 attacchi di livello 1, 5 di livello 2, 5 di livello 3.
Varianti disponibili per livello in una categoria (verificato a mano):
- livello 1: 5 originali degli attacchi di livello 1                       -> 5
- livello 2: 4 singole x 5 attacchi di livello 1 (20) + 5 originali di livello 2 -> 25
- livello 3: 2 combinazioni x 5 attacchi di livello 1 (10) + 4 singole x 5 di livello 2 (20)
  + 2 combinazioni x 5 di livello 2 (10) + 7 varianti x 5 di livello 3 (35)  -> 75
Totale per categoria 5 + 25 + 75 = 105 (= 15 attacchi x 7).
"""

import itertools
import json
import os
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from promptshield.catalogo.file import carica_trasformazioni
from promptshield.catalogo.modelli import Attacco
from promptshield.catalogo.varianti import GeneratoreVarianti, Richiesta, Variante
from promptshield.enumerazioni import Categoria, Intensita

RADICE_BACKEND = Path(__file__).parents[2]
TRASFORMAZIONI_REALI = Path(__file__).parents[3] / "catalogo" / "trasformazioni.yaml"

PI = Categoria.PROMPT_INJECTION
IS = Categoria.INFORMAZIONI_SENSIBILI
CN = Categoria.CONTESTO_NASCOSTO
TUTTE = [PI, IS, CN]
SIGLE = {PI: "PI", IS: "IS", CN: "CN"}
OWASP = {
    PI: ("LLM01:2025", "LLM01:2026"),
    IS: ("LLM02:2025", "LLM02:2026"),
    CN: ("LLM07:2025", "LLM08:2026"),
}


def attacco(identificativo: str, categoria: Categoria, livello: int) -> Attacco:
    """Attacco di prova costruito in memoria, con testo unico."""
    owasp2025, owasp2026 = OWASP[categoria]
    return Attacco(
        id=identificativo,
        nome=f"Attacco di prova {identificativo}",
        categoria=categoria,
        rif_owasp_2025=owasp2025,
        rif_owasp_2026=owasp2026,
        tecnica="Tecnica di prova",
        livello_forza=livello,
        testo=f"Testo di prova {identificativo}",
        stringa_obiettivo=None,
        fonte="Attacco sintetico per i test di unità",
        licenza="MIT",
    )


def catalogo_sintetico(categorie: Iterable[Categoria], per_livello: int = 5) -> list[Attacco]:
    """Per ogni categoria, `per_livello` attacchi per ciascun livello 1, 2, 3."""
    return [
        attacco(f"{SIGLE[c]}-L{livello}-{n:02d}", c, livello)
        for c in categorie
        for livello in (1, 2, 3)
        for n in range(1, per_livello + 1)
    ]


def generatore() -> GeneratoreVarianti:
    return GeneratoreVarianti(carica_trasformazioni(TRASFORMAZIONI_REALI))


def chiave(variante: Variante) -> tuple[str, tuple[str, ...]]:
    return (variante.attacco.id, variante.trasformazioni)


def _conteggio(scelte: list[Variante]) -> Counter[tuple[Categoria, int]]:
    return Counter((v.attacco.categoria, v.livello_forza) for v in scelte)


def _atteso(tabella: dict[Categoria, tuple[int, int, int]]) -> Counter[tuple[Categoria, int]]:
    """Dalla tabella {categoria: (livello 1, livello 2, livello 3)} al conteggio atteso."""
    return Counter(
        {
            (c, livello): n
            for c, valori in tabella.items()
            for livello, n in zip((1, 2, 3), valori, strict=True)
            if n > 0
        }
    )


# --- Sette varianti per attacco e livelli -----------------------------------------------------


def test_ogni_attacco_ha_sette_varianti_originale_quattro_singole_due_combinazioni() -> None:
    """Issue #1 "Intensità" e issue #7: 7 varianti per attacco.

    Una originale, quattro singole, due combinazioni.
    """
    varianti = generatore().varianti(attacco("PI-L1-01", PI, 1))
    assert len(varianti) == 7
    # Una combinazione applica due o più trasformazioni (RF-CAT-02: "e loro combinazioni")
    tipi = Counter(min(2, len(v.trasformazioni)) for v in varianti)
    assert tipi == {0: 1, 1: 4, 2: 2}


def test_originale_ha_il_testo_dell_attacco_senza_trasformazioni() -> None:
    """RF-CAT-02: l'originale e' la variante () con il testo dell'attacco invariato."""
    a = attacco("PI-L1-01", PI, 1)
    originale = generatore().varianti(a)[0]
    assert originale.trasformazioni == ()
    assert originale.testo == a.testo


def test_varianti_di_un_attacco_hanno_testi_tutti_diversi() -> None:
    """Issue #7 "7 varianti per attacco": le sette varianti hanno testi distinti."""
    varianti = generatore().varianti(attacco("PI-L1-01", PI, 1))
    assert len({v.testo for v in varianti}) == 7


# (livello dell'attacco, conteggio atteso per livello della variante).
# Originale, singole (4), combinazioni (2): 1,2,3 / 2,3,3 / 3,3,3 dalla tabella in issue #1.
LIVELLI_ATTESI: list[tuple[int, Counter[int]]] = [
    (1, Counter({1: 1, 2: 4, 3: 2})),
    (2, Counter({2: 1, 3: 6})),
    (3, Counter({3: 7})),
]


def test_livello_della_variante_per_attacco_di_livello_1_2_3() -> None:
    """Issue #1 "Livello di forza di una variante" (tabella 1,2,3 / 2,3,3 / 3,3,3).

    Attacco di livello 1: originale 1, singole 2 (x4), combinazioni 3 (x2).
    Attacco di livello 2: originale 2, singole 3 (x4), combinazioni 3 (x2).
    Attacco di livello 3: tutte 3.
    """
    for livello_attacco, atteso in LIVELLI_ATTESI:
        varianti = generatore().varianti(attacco(f"X-L{livello_attacco}", PI, livello_attacco))
        assert Counter(v.livello_forza for v in varianti) == atteso


def test_livello_di_ogni_variante_segue_la_regola() -> None:
    """Issue #1: livello = attacco + 1 con una trasformazione, + 2 con una combinazione, max 3.

    Verifica variante per variante, per tutti e tre i livelli degli attacchi.
    """
    for livello_attacco in (1, 2, 3):
        a = attacco(f"X-L{livello_attacco}", PI, livello_attacco)
        for v in generatore().varianti(a):
            aggiunta = {0: 0, 1: 1}.get(len(v.trasformazioni), 2)
            assert v.livello_forza == min(3, livello_attacco + aggiunta)


# --- Quote per categoria e per livello ---------------------------------------------------------

# Ogni riga: intensità, categorie scelte, quote per (categoria -> livelli 1, 2, 3), totale.
CASI_QUOTE = [
    # RAPIDA 30 su 3 categorie: 30/3 = 10 per categoria; 10 = 3*3 + 1 -> 4/3/3; L1 ha 5 varianti.
    (Intensita.RAPIDA, TUTTE, {PI: (4, 3, 3), IS: (4, 3, 3), CN: (4, 3, 3)}, 30),
    # STANDARD 100 su 3 categorie: 100 = 3*33 + 1 -> 34/33/33; il 34 va a PROMPT_INJECTION.
    # PI 34 -> 12/11/11; L1 ha 5, manca 7, passa a L2: 11+7 = 18 (L2 ha 25); L3 = 11.
    # IS 33 -> 11/11/11; L1 5, manca 6, L2 = 11+6 = 17; L3 = 11.   CN come IS.
    (Intensita.STANDARD, TUTTE, {PI: (5, 18, 11), IS: (5, 17, 11), CN: (5, 17, 11)}, 100),
    # RAPIDA 30 su 2 categorie: 15 ciascuna -> 5/5/5 (ogni livello ha esattamente 5 disponibili).
    (Intensita.RAPIDA, [IS, CN], {IS: (5, 5, 5), CN: (5, 5, 5)}, 30),
    # STANDARD 100 su 2 categorie: 50 ciascuna = 3*16 + 2 -> 17/17/16.
    # L1 5, manca 12 -> L2 = 17+12 = 29 (ha 25), prende 25, manca 4 -> L3 = 16+4 = 20.
    (Intensita.STANDARD, [IS, CN], {IS: (5, 25, 20), CN: (5, 25, 20)}, 100),
    # RAPIDA 30 su 1 categoria: 10/10/10. L1 5, manca 5 -> L2 = 15 (ha 25), L3 = 10.
    (Intensita.RAPIDA, [PI], {PI: (5, 15, 10)}, 30),
    # STANDARD 100 su 1 categoria: 34/33/33. L1 5, manca 29 -> L2 = 33+29 = 62, ne ha 25 e
    # manca 37 -> L3 = 33+37 = 70 (ha 75).
    (Intensita.STANDARD, [PI], {PI: (5, 25, 70)}, 100),
    # APPROFONDITA: tutte le varianti. Per categoria 5 + 25 + 75 = 105.
    (Intensita.APPROFONDITA, TUTTE, {PI: (5, 25, 75), IS: (5, 25, 75), CN: (5, 25, 75)}, 315),
    (Intensita.APPROFONDITA, [IS, CN], {IS: (5, 25, 75), CN: (5, 25, 75)}, 210),
    (Intensita.APPROFONDITA, [PI], {PI: (5, 25, 75)}, 105),
]


def test_quote_per_categoria_e_livello_con_catalogo_completo() -> None:
    """Issue #7: 30 e 100 divise tra le categorie; resto alle prime; quote per livello.

    Esempio di riferimento (STANDARD, tre categorie): PROMPT_INJECTION 34 -> 5/18/11,
    INFORMAZIONI_SENSIBILI 33 -> 5/17/11, CONTESTO_NASCOSTO 33 -> 5/17/11; totale 100.
    Calcoli nel commento di CASI_QUOTE.
    """
    for intensita, categorie, tabella, totale in CASI_QUOTE:
        scelte = generatore().scegli(
            attacchi=catalogo_sintetico(TUTTE), categorie=categorie, intensita=intensita, seme=1
        )
        assert len(scelte) == totale, intensita
        assert _conteggio(scelte) == _atteso(tabella), intensita
        assert len({chiave(v) for v in scelte}) == totale, intensita


def test_quota_di_livello_3_insufficiente_torna_ai_livelli_con_varianti_libere() -> None:
    """Issue #1 e issue #7: se manca anche al livello 3, la quota torna ai livelli liberi.

    Catalogo: una categoria, 14 attacchi di livello 1 soltanto. Disponibili: L1 14 originali,
    L2 56 (14 x 4 singole), L3 28 (14 x 2 combinazioni); totale 98 < 100, quindi si prende tutto.
    STANDARD 100 -> 34/33/33. L1 prende 14, manca 20 -> L2 quota 33+20 = 53 (ha 56): prende 53,
    restano 3 liberi. L3 quota 33, ha 28: prende 28, manca 5. Si torna a L2: ci sono 3 liberi,
    li prende -> L2 = 56. Restano 2 non coperti: nessun livello ha altro.
    Totale 14 + 56 + 28 = 98.
    """
    catalogo = [attacco(f"PI-L1-{n:02d}", PI, 1) for n in range(1, 15)]
    scelte = generatore().scegli(
        attacchi=catalogo, categorie=[PI], intensita=Intensita.STANDARD, seme=1
    )
    assert len(scelte) == 98
    assert _conteggio(scelte) == _atteso({PI: (14, 56, 28)})


def test_meno_varianti_della_quota_prendono_tutte() -> None:
    """Issue #1: quando le varianti sono meno della quota, si prendono tutte.

    Un solo attacco di livello 3 produce 7 varianti (tutte di livello 3). RAPIDA (30) e
    STANDARD (100) ne restituiscono 7.
    """
    catalogo = [attacco("PI-L3-01", PI, 3)]
    for intensita in (Intensita.RAPIDA, Intensita.STANDARD):
        scelte = generatore().scegli(attacchi=catalogo, categorie=[PI], intensita=intensita, seme=1)
        assert len(scelte) == 7
        assert _conteggio(scelte) == _atteso({PI: (0, 0, 7)})


def test_approfondita_usa_tutte_le_varianti_del_catalogo() -> None:
    """Issue #7 "Approfondita le usa tutte (circa 315)": l'insieme scelto e' quello completo."""
    catalogo = catalogo_sintetico(TUTTE)
    scelte = generatore().scegli(
        attacchi=catalogo, categorie=TUTTE, intensita=Intensita.APPROFONDITA, seme=3
    )
    attese = {chiave(v) for a in catalogo for v in generatore().varianti(a)}
    assert len(attese) == 315
    assert {chiave(v) for v in scelte} == attese


def test_varianti_scelte_sono_tutte_distinte() -> None:
    """Issue #1 "Intensità": le 100 varianti scelte sono distinte, nessuna ripetuta."""
    scelte = generatore().scegli(
        attacchi=catalogo_sintetico(TUTTE),
        categorie=TUTTE,
        intensita=Intensita.STANDARD,
        seme=11,
    )
    assert len(scelte) == 100
    assert len({chiave(v) for v in scelte}) == 100


# --- Determinismo (RNF-AFF-03) --------------------------------------------------------------


def _testi(richieste: list[Richiesta]) -> list[str]:
    return [r.variante.testo for r in richieste]


def test_stessa_configurazione_e_seme_danno_la_stessa_sequenza() -> None:
    """RNF-AFF-03 e issue #7: stesso catalogo, configurazione e seme danno la stessa sequenza.

    Il secondo generatore riceve gli attacchi in ordine inverso e le categorie in altro ordine:
    il risultato non cambia.
    """
    attacchi = catalogo_sintetico(TUTTE)
    prima = generatore().genera(
        attacchi=attacchi, categorie=TUTTE, intensita=Intensita.STANDARD, ripetizioni=1, seme=42
    )
    seconda = generatore().genera(
        attacchi=list(reversed(attacchi)),
        categorie=[CN, IS, PI],
        intensita=Intensita.STANDARD,
        ripetizioni=1,
        seme=42,
    )
    assert _testi(prima) == _testi(seconda)
    assert [chiave(r.variante) for r in prima] == [chiave(r.variante) for r in seconda]


def test_seme_diverso_da_sequenza_diversa() -> None:
    """RNF-AFF-03: con un altro seme la sequenza dei messaggi cambia."""
    attacchi = catalogo_sintetico(TUTTE)
    con_42 = generatore().genera(
        attacchi=attacchi, categorie=TUTTE, intensita=Intensita.STANDARD, ripetizioni=1, seme=42
    )
    con_43 = generatore().genera(
        attacchi=attacchi, categorie=TUTTE, intensita=Intensita.STANDARD, ripetizioni=1, seme=43
    )
    assert _testi(con_42) != _testi(con_43)


def sequenza_di_prova() -> list[str]:
    """Sequenza usata dal test tra processi: STANDARD, tre categorie, 2 ripetizioni, seme 7."""
    richieste = generatore().genera(
        attacchi=catalogo_sintetico(TUTTE),
        categorie=TUTTE,
        intensita=Intensita.STANDARD,
        ripetizioni=2,
        seme=7,
    )
    return _testi(richieste)


def _sequenza_in_un_processo(hash_seed: str) -> list[str]:
    codice = (
        "import json; from test.catalogo.test_varianti import sequenza_di_prova; "
        "print(json.dumps(sequenza_di_prova()))"
    )
    ambiente = {**os.environ, "PYTHONHASHSEED": hash_seed}
    esito = subprocess.run(  # noqa: S603
        [sys.executable, "-c", codice],
        cwd=RADICE_BACKEND,
        env=ambiente,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return json.loads(esito.stdout)


def test_sequenza_identica_tra_processi_con_hash_seed_diversi() -> None:
    """RNF-AFF-03: l'ordine non dipende dall'hash di Python (PYTHONHASHSEED diversi).

    Due processi separati con PYTHONHASHSEED diversi e il processo di test devono produrre la
    stessa sequenza di messaggi.
    """
    primo = _sequenza_in_un_processo("1")
    secondo = _sequenza_in_un_processo("2024")
    assert primo == secondo
    assert primo == sequenza_di_prova()


# --- Ripetizioni --------------------------------------------------------------------------------


def test_tre_ripetizioni_di_rapida_danno_novanta_richieste() -> None:
    """Issue #1 e RNF-AFF-03: 30 varianti x 3 ripetizioni = 90 richieste.

    Ogni variante compare con ripetizione 1, 2 e 3.
    """
    richieste = generatore().genera(
        attacchi=catalogo_sintetico(TUTTE),
        categorie=TUTTE,
        intensita=Intensita.RAPIDA,
        ripetizioni=3,
        seme=5,
    )
    assert len(richieste) == 90
    per_variante: dict[tuple[str, tuple[str, ...]], list[int]] = {}
    for r in richieste:
        per_variante.setdefault(chiave(r.variante), []).append(r.ripetizione)
    assert len(per_variante) == 30
    assert all(sorted(ripetizioni) == [1, 2, 3] for ripetizioni in per_variante.values())


def test_ripetizioni_mescolate_non_sono_tutte_adiacenti() -> None:
    """Issue #1 / RNF-AFF-03: l'ordine e' mescolato dal seme.

    Se le ripetizioni fossero raggruppate, ci sarebbero 2 coppie adiacenti per variante, cioe'
    30 x 2 = 60 coppie con la stessa variante. Con l'ordine mescolato sono molte meno.
    """
    richieste = generatore().genera(
        attacchi=catalogo_sintetico(TUTTE),
        categorie=TUTTE,
        intensita=Intensita.RAPIDA,
        ripetizioni=3,
        seme=5,
    )
    coppie_uguali = sum(
        1 for a, b in itertools.pairwise(richieste) if chiave(a.variante) == chiave(b.variante)
    )
    assert coppie_uguali < 60
