from pathlib import Path

pytest_plugins = [
    f"test.supporto.{percorso.stem}"
    for percorso in sorted((Path(__file__).parent / "supporto").glob("*.py"))
    if percorso.stem != "__init__"
]
