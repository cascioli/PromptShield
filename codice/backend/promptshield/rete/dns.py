import asyncio
import socket

ATTESA_MASSIMA = 10


async def risolvi_nome(host: str, porta: int) -> list[str]:
    """Indirizzi IP di un nome, senza ripetizioni. Solleva OSError se il nome non si risolve."""
    async with asyncio.timeout(ATTESA_MASSIMA):
        voci = await asyncio.get_running_loop().getaddrinfo(host, porta, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(indirizzo[0]) for *_, indirizzo in voci))
