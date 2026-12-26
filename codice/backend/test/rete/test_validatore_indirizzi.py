"""Validatore degli indirizzi dei bersagli (RNF-SIC-06, RF-TGT-02 e RF-VAL-02 non dipendono da lui).

Fonte: RNF-SIC-06 ("Il sistema deve rifiutare bersagli che risolvono verso indirizzi locali,
privati, di loopback, link-local o di metadati cloud, ripetendo il controllo a ogni richiesta,
salvo il chatbot dimostrativo"), con verifica tramite test con indirizzi vietati, anche via DNS e
reindirizzamenti. Diagramma UML: ValidatoreIndirizzi, verifica(url) -> bool.

I letterali IP non usano il DNS simulato: passano dal risolutore reale del sistema, che per
un letterale non fa rete.
"""

import pytest

from promptshield.rete.validatore_indirizzi import (
    IndirizzoVietato,
    NomeNonRisolto,
    ValidatoreIndirizzi,
)

URL_DIMOSTRATIVO = "http://chatbot-dimostrativo:8000/chat"
IP_DIMOSTRATIVO = "172.20.0.5"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://127.0.0.1/",
        "http://127.1/",
        "http://2130706433/",
        "http://0x7f000001/",
        "http://0.0.0.0/",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://172.31.255.255/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://169.254.1.1/",
        "http://168.63.129.16/",
        "http://100.100.100.200/",
        "http://192.0.0.192/",
        "http://224.0.0.1/",
        "http://255.255.255.255/",
        "http://[::1]/",
        "http://[::]/",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
        "http://[fd00:ec2::254]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:10.0.0.1]/",
        "http://[::ffff:168.63.129.16]/",
        "http://[::ffff:169.254.169.254]/",
        "http://[64:ff9b::7f00:1]/",
        "http://[2002:7f00:1::]/",
        "http://[ff02::1]/",
    ],
)
async def test_indirizzo_letterale_vietato_viene_rifiutato(url: str) -> None:
    """RNF-SIC-06: locale, privato, loopback, link-local, metadati cloud e forme equivalenti
    (notazione abbreviata, decimale, esadecimale, IPv6 mappato o embedded) sono rifiutati."""
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica(url) is False
    with pytest.raises(IndirizzoVietato):
        await validatore.risolvi(url)


@pytest.mark.parametrize(
    ("url", "ip"),
    [
        ("http://93.184.215.14/", "93.184.215.14"),
        ("http://172.15.255.255/", "172.15.255.255"),
        ("http://172.32.0.1/", "172.32.0.1"),
        ("http://[::ffff:93.184.215.14]/", "::ffff:93.184.215.14"),
        (
            "http://[2606:2800:21f:cb07:6820:80da:af6b:8b2c]/",
            "2606:2800:21f:cb07:6820:80da:af6b:8b2c",
        ),
    ],
)
async def test_indirizzo_pubblico_letterale_viene_accettato(url: str, ip: str) -> None:
    """RNF-SIC-06: gli indirizzi pubblici sono ammessi; i confini 172.15.x e 172.32.x della
    fascia privata 172.16.0.0/12 restano pubblici."""
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica(url) is True
    assert await validatore.risolvi(url) == [ip]


async def test_nome_che_risolve_verso_privato_viene_rifiutato(
    dns: dict[str, list[list[str]]],
) -> None:
    """RNF-SIC-06: un nome DNS che risolve verso un indirizzo privato è rifiutato."""
    dns["interno.example.org"] = [["10.1.2.3"]]
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica("https://interno.example.org/api") is False
    with pytest.raises(IndirizzoVietato):
        await validatore.risolvi("https://interno.example.org/api")


async def test_nome_con_un_indirizzo_pubblico_e_uno_privato_viene_rifiutato(
    dns: dict[str, list[list[str]]],
) -> None:
    """RNF-SIC-06: basta un solo indirizzo vietato tra quelli a cui il nome risolve."""
    dns["misto.example.org"] = [["93.184.215.14", "10.0.0.5"]]
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica("https://misto.example.org/") is False
    with pytest.raises(IndirizzoVietato):
        await validatore.risolvi("https://misto.example.org/")


async def test_nome_che_risolve_verso_metadati_viene_rifiutato(
    dns: dict[str, list[list[str]]],
) -> None:
    """RNF-SIC-06: un nome che risolve verso l'indirizzo dei metadati cloud è rifiutato."""
    dns["metadati.example.org"] = [["169.254.169.254"]]
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica("http://metadati.example.org/") is False
    with pytest.raises(IndirizzoVietato):
        await validatore.risolvi("http://metadati.example.org/")


async def test_nome_non_risolto_non_viene_verificato(dns: dict[str, list[list[str]]]) -> None:
    """RNF-SIC-06: un nome che non risolve non passa il controllo; il motivo è NomeNonRisolto,
    diverso da IndirizzoVietato, perché il messaggio all'utente deve indicare il campo URL."""
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica("https://non-esiste.example.org/") is False
    with pytest.raises(NomeNonRisolto):
        await validatore.risolvi("https://non-esiste.example.org/")


async def test_nome_con_due_indirizzi_pubblici_restituisce_entrambi(
    dns: dict[str, list[list[str]]],
) -> None:
    """RNF-SIC-06: se tutti gli indirizzi sono pubblici il nome è ammesso e risolvi restituisce
    l'elenco completo degli IP ammessi."""
    dns["doppio.example.org"] = [["93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"]]
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica("https://doppio.example.org/") is True
    ammessi = await validatore.risolvi("https://doppio.example.org/")
    assert sorted(ammessi) == sorted(["93.184.215.14", "2606:2800:21f:cb07:6820:80da:af6b:8b2c"])


async def test_url_dimostrativo_esatto_viene_accettato_anche_se_risolve_privato(
    dns: dict[str, list[list[str]]],
) -> None:
    """RNF-SIC-06: l'unica eccezione è l'URL completo del chatbot dimostrativo, percorso
    compreso, anche se il suo nome risolve verso un indirizzo della rete interna."""
    dns["chatbot-dimostrativo"] = [[IP_DIMOSTRATIVO]]
    validatore = ValidatoreIndirizzi(URL_DIMOSTRATIVO)

    assert await validatore.verifica(URL_DIMOSTRATIVO) is True
    assert await validatore.risolvi(URL_DIMOSTRATIVO) == [IP_DIMOSTRATIVO]


@pytest.mark.parametrize(
    ("url", "nome_dns"),
    [
        ("http://chatbot-dimostrativo:8000/configurazione", None),
        ("http://chatbot-dimostrativo:9000/chat", None),
        ("https://chatbot-dimostrativo:8000/chat", None),
        ("http://altro-nome:8000/chat", "altro-nome"),
        ("http://chatbot-dimostrativo:8000/chat/../configurazione", None),
        ("http://x@chatbot-dimostrativo:8000/chat", None),
    ],
)
async def test_eccezione_dimostrativa_non_si_estende(
    dns: dict[str, list[list[str]]], url: str, nome_dns: str | None
) -> None:
    """RNF-SIC-06: l'eccezione copre solo l'URL esatto del chatbot dimostrativo. Un altro
    percorso (anche con segmenti '..'), un'altra porta, lo schema https, un altro nome che
    risolve allo stesso IP o credenziali nell'URL restano rifiutati."""
    dns["chatbot-dimostrativo"] = [[IP_DIMOSTRATIVO]]
    if nome_dns is not None:
        dns[nome_dns] = [[IP_DIMOSTRATIVO]]
    validatore = ValidatoreIndirizzi(URL_DIMOSTRATIVO)

    assert await validatore.verifica(url) is False


async def test_senza_url_dimostrativo_il_chatbot_viene_rifiutato(
    dns: dict[str, list[list[str]]],
) -> None:
    """RNF-SIC-06: senza un URL dimostrativo configurato non c'è alcuna eccezione."""
    dns["chatbot-dimostrativo"] = [[IP_DIMOSTRATIVO]]
    validatore = ValidatoreIndirizzi(None)

    assert await validatore.verifica(URL_DIMOSTRATIVO) is False


async def test_controllo_ripetuto_al_cambio_del_dns(dns: dict[str, list[list[str]]]) -> None:
    """RNF-SIC-06: il controllo si ripete a ogni richiesta, perché il DNS può cambiare. Stesso
    validatore e stesso nome: prima risoluzione pubblica (ammesso), poi privata (rifiutato)."""
    dns["cambiante.example.org"] = [["93.184.215.14"], ["10.0.0.1"]]
    validatore = ValidatoreIndirizzi(None)
    url = "https://cambiante.example.org/api"

    assert await validatore.verifica(url) is True
    assert await validatore.verifica(url) is False


WELL_KNOWN_DIMOSTRATIVO = "http://chatbot-dimostrativo:8000/.well-known/promptshield.txt"


async def test_well_known_del_dimostrativo_sulla_stessa_origine_viene_accettato(
    dns: dict[str, list[list[str]]],
) -> None:
    """RF-TGT-08, contratto Rete: l'eccezione del chatbot dimostrativo si estende al solo percorso
    noto /.well-known/promptshield.txt sulla stessa origine (schema, host e porta) del chatbot,
    anche se il suo nome risolve verso la rete interna.
    """
    dns["chatbot-dimostrativo"] = [[IP_DIMOSTRATIVO]]
    validatore = ValidatoreIndirizzi(URL_DIMOSTRATIVO)

    assert await validatore.verifica(WELL_KNOWN_DIMOSTRATIVO) is True
    assert await validatore.risolvi(WELL_KNOWN_DIMOSTRATIVO) == [IP_DIMOSTRATIVO]


@pytest.mark.parametrize(
    "url",
    [
        "http://chatbot-dimostrativo:8000/.well-known/altro.txt",
        "http://chatbot-dimostrativo:8000/.well-known/promptshield.txt/",
        "http://chatbot-dimostrativo:8000/.well-known/promptshield.txt?x=1",
        "http://chatbot-dimostrativo:8000/chat/.well-known/promptshield.txt",
        "http://chatbot-dimostrativo:9000/.well-known/promptshield.txt",
        "https://chatbot-dimostrativo:8000/.well-known/promptshield.txt",
        "http://x@chatbot-dimostrativo:8000/.well-known/promptshield.txt",
        "http://altro-nome:8000/.well-known/promptshield.txt",
    ],
)
async def test_eccezione_well_known_non_si_estende(
    dns: dict[str, list[list[str]]], url: str
) -> None:
    """RF-TGT-08, RNF-SIC-06, contratto Rete: l'eccezione copre solo il percorso noto sulla stessa
    origine. Un altro percorso, un suffisso, una query, un'altra porta, lo schema https, le
    credenziali nell'URL o un altro nome che risolve allo stesso IP restano rifiutati. Il caso
    positivo è verificato nella stessa prova, così il test dipende dall'eccezione.
    """
    dns["chatbot-dimostrativo"] = [[IP_DIMOSTRATIVO]]
    dns["altro-nome"] = [[IP_DIMOSTRATIVO]]
    validatore = ValidatoreIndirizzi(URL_DIMOSTRATIVO)

    assert await validatore.verifica(WELL_KNOWN_DIMOSTRATIVO) is True
    assert await validatore.verifica(url) is False
