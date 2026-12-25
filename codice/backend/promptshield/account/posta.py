import logging
import smtplib
from email.message import EmailMessage

from promptshield.configurazione import Configurazione

registro = logging.getLogger(__name__)

SECONDI_MASSIMI = 10

TESTO_RECUPERO = """\
Ciao,

qualcuno ha chiesto di cambiare la password del tuo account PromptShield.
Per scegliere una nuova password apri questo link:

{link}

Il link vale 30 minuti e si può usare una volta sola. Se hai chiesto più link, vale solo l'ultimo.
Se non sei stato tu, ignora questo messaggio: la password resta quella di prima.
"""


class PostaRecupero:
    def __init__(self, configurazione: Configurazione) -> None:
        self._configurazione = configurazione

    def invia_link(self, destinatario: str, token: str) -> None:
        """Un invio non riuscito finisce nel log: chi ha chiesto il link non deve saperlo."""
        messaggio = EmailMessage()
        messaggio["Subject"] = "Scegli una nuova password per PromptShield"
        messaggio["From"] = self._configurazione.email_mittente
        messaggio["To"] = destinatario
        # Dopo `#` perché il browser non invia quella parte: il token non finisce in nessun log
        indirizzo = self._configurazione.indirizzo_pubblico.rstrip("/")
        link = f"{indirizzo}/reimposta-password#token={token}"
        messaggio.set_content(TESTO_RECUPERO.format(link=link))
        try:
            with smtplib.SMTP(
                self._configurazione.smtp_host,
                self._configurazione.smtp_porta,
                timeout=SECONDI_MASSIMI,
            ) as casella:
                casella.send_message(messaggio)
        except (OSError, smtplib.SMTPException) as errore:
            # Solo il tipo: il testo dell'errore può contenere l'email (RNF-SIC-08)
            registro.error("Email di recupero non inviata: %s", type(errore).__name__)
