from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address

import httpx

from promptshield.rete import dns

# Prefisso con cui le reti solo IPv6 incapsulano un indirizzo IPv4 negli ultimi 32 bit
NAT64 = IPv6Network("64:ff9b::/96")
# Servizio interno di Azure: è l'unico indirizzo di metadati in una fascia pubblica
METADATI_AZURE = IPv4Address("168.63.129.16")


# Dove un sito pubblica il codice che dimostra il controllo del suo dominio
PERCORSO_CODICE = "/.well-known/promptshield.txt"


class IndirizzoRifiutato(Exception):
    """L'URL non può essere usato come bersaglio."""


class UrlNonValido(IndirizzoRifiutato):
    pass


class IndirizzoVietato(IndirizzoRifiutato):
    pass


class NomeNonRisolto(IndirizzoRifiutato):
    pass


def analizza_url(url: str) -> httpx.URL:
    """Lo stesso analizzatore serve al controllo e alla richiesta, così non possono divergere."""
    try:
        analizzato = httpx.URL(url)
    except httpx.InvalidURL:
        raise UrlNonValido from None
    if analizzato.scheme not in ("http", "https") or not analizzato.host or analizzato.userinfo:
        raise UrlNonValido
    return analizzato


def url_del_codice(url: str) -> httpx.URL:
    """Stesso schema, host e porta del bersaglio, al percorso noto."""
    return analizza_url(url).copy_with(path=PERCORSO_CODICE, query=None, fragment=None)


def _vietato(indirizzo: IPv4Address | IPv6Address) -> bool:
    if isinstance(indirizzo, IPv6Address):
        if indirizzo in NAT64:
            indirizzo = IPv4Address(int(indirizzo) & 0xFFFFFFFF)
        else:
            # `::ffff:a.b.c.d` è l'indirizzo IPv4 a.b.c.d
            indirizzo = indirizzo.ipv4_mapped or indirizzo
    return (
        not indirizzo.is_global
        or indirizzo.is_multicast
        or indirizzo.is_reserved
        or (isinstance(indirizzo, IPv6Address) and indirizzo.is_site_local)
        or indirizzo == METADATI_AZURE
    )


class ValidatoreIndirizzi:
    def __init__(self, url_dimostrativo: str | None) -> None:
        self._dimostrativo = analizza_url(url_dimostrativo) if url_dimostrativo else None
        self._ammessi = (
            {self._dimostrativo, url_del_codice(url_dimostrativo)} if url_dimostrativo else set()
        )

    def e_dimostrativo(self, url: str) -> bool:
        """Vero se `url` è il chatbot dimostrativo, che genera con lo stesso Ollama del giudice."""
        return analizza_url(url) == self._dimostrativo

    async def verifica(self, url: str) -> bool:
        try:
            await self.risolvi(url)
        except IndirizzoRifiutato:
            return False
        return True

    async def risolvi(self, url: str) -> list[str]:
        """Indirizzi IP a cui è permesso connettersi. Basta un indirizzo vietato per rifiutare."""
        analizzato = analizza_url(url)
        porta = analizzato.port or (443 if analizzato.scheme == "https" else 80)
        try:
            indirizzi = await dns.risolvi_nome(analizzato.raw_host.decode("ascii"), porta)
        except (OSError, UnicodeError):
            raise NomeNonRisolto from None
        if not indirizzi:
            raise NomeNonRisolto
        # Unica eccezione: il chatbot dimostrativo, sulla rete interna, a questi URL completi
        if analizzato not in self._ammessi and any(_vietato(ip_address(i)) for i in indirizzi):
            raise IndirizzoVietato
        return indirizzi
