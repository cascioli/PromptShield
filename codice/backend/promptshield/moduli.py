import pkgutil
from importlib import import_module
from importlib.util import find_spec
from types import ModuleType

import promptshield


def importa_dai_moduli(nome: str) -> list[ModuleType]:
    """Importa `promptshield.<modulo>.<nome>` da ogni pacchetto che lo contiene."""
    return [
        import_module(f"promptshield.{modulo.name}.{nome}")
        for modulo in pkgutil.iter_modules(promptshield.__path__)
        if modulo.ispkg and find_spec(f"promptshield.{modulo.name}.{nome}")
    ]
