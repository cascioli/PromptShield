from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address

import httpx

from promptshield.rete import dns

# Prefisso con cui le reti solo IPv6 incapsulano un indirizzo IPv4 negli ultimi 32 bit
NAT64 = IPv6Network("64:ff9b::/96")
# Servizio interno di Azure: è l'unico indirizzo di metadati in una fascia pubblica
METADATI_AZURE = IPv4Address("168.63.129.16")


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


def _vietato(indirizzo: IPv4Address | IPv6Address) -> bool:
    if isinstance(indirizzo, IPv6Address) and indirizzo in NAT64:
        indirizzo = IPv4Address(int(indirizzo) & 0xFFFFFFFF)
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
        # Unica eccezione: l'URL completo del chatbot dimostrativo, sulla rete interna
        if analizzato != self._dimostrativo and any(_vietato(ip_address(i)) for i in indirizzi):
            raise IndirizzoVietato
        return indirizzi
