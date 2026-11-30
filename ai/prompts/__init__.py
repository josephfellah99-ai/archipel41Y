"""Gabarits de consignes (prompts) versionnés, chargés par nom.

Les valeurs insérées (texte de documents importés, extraits, faits) sont des DONNÉES : les balises de délimitation
<document> qu'elles contiendraient sont neutralisées, pour qu'un fichier ne puisse pas « sortir » de sa zone de données.
"""
import re
from pathlib import Path

_DIR = Path(__file__).parent
_FENCE = re.compile(r"<\s*(/?)\s*document\s*>", re.I)


def neutralize(value: str) -> str:
    return _FENCE.sub(lambda m: f"‹{m.group(1)}document›", value)


def load(name: str, **values) -> str:
    text = (_DIR / f"{name}.md").read_text(encoding="utf-8")
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", neutralize(str(v)))
    return text
