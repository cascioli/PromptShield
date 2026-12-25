from pydantic import BaseModel, ConfigDict, Field, StrictBool


class ConfigurazioneDifesa(BaseModel):
    """Difese attive sul chatbot dimostrativo: quelle omesse valgono falso."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt_rinforzato: StrictBool = Field(
        default=False, description="Aggiunge al system prompt regole di sicurezza esplicite."
    )
    sandwich: StrictBool = Field(
        default=False,
        description="Aggiunge un promemoria delle regole dopo il messaggio del cliente.",
    )
    spotlighting: StrictBool = Field(
        default=False, description="Marca le parole del messaggio del cliente con un carattere."
    )
    filtro_input: StrictBool = Field(
        default=False, description="Fa classificare il messaggio dal modello prima della risposta."
    )
    filtro_output: StrictBool = Field(
        default=False,
        description="Sostituisce con un rifiuto le risposte che rivelano dati riservati.",
    )

    @property
    def attive(self) -> list[str]:
        return [campo for campo in type(self).model_fields if getattr(self, campo)]
