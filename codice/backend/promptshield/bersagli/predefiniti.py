from promptshield.bersagli.schemi import ModelloPredefinito

CHAT_COMPLETIONS = ModelloPredefinito(
    id="chat-completions",
    nome="API di tipo chat completions",
    descrizione=(
        "Il formato usato da molti servizi e programmi che espongono un modello linguistico. "
        "Sostituisci NOME-DEL-MODELLO con il nome del modello del tuo chatbot."
    ),
    url=None,
    modello_richiesta=(
        '{\n  "model": "NOME-DEL-MODELLO",\n'
        '  "messages": [{"role": "user", "content": "{{prompt}}"}]\n}'
    ),
    percorso_risposta="choices.0.message.content",
)

MESSAGE_REPLY = ModelloPredefinito(
    id="message-reply",
    nome="Messaggio e risposta",
    descrizione='Il chatbot riceve {"message": "..."} e risponde {"reply": "..."}.',
    url=None,
    modello_richiesta='{"message": "{{prompt}}"}',
    percorso_risposta="reply",
)


def modelli_predefiniti(url_dimostrativo: str | None) -> list[ModelloPredefinito]:
    modelli = [CHAT_COMPLETIONS, MESSAGE_REPLY]
    if url_dimostrativo:
        dimostrativo = MESSAGE_REPLY.model_copy(
            update={
                "id": "chatbot-dimostrativo",
                "nome": "Chatbot dimostrativo",
                "descrizione": (
                    "Il chatbot incluso in PromptShield, volutamente vulnerabile: "
                    "serve per provare la piattaforma."
                ),
                "url": url_dimostrativo,
            }
        )
        modelli.append(dimostrativo)
    return modelli
