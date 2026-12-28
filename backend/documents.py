"""The policy wording and the claims manual, split into their numbered sections."""

import re
from functools import cache

from backend import db

FILES = {"wording": "policy_wording.md", "manual": "claims_manual.md"}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)


@cache
def sections(document: str) -> dict[int, dict[str, str]]:
    """Return a document's sections by number, each with its title and text."""
    text = (db.DATA / FILES[document]).read_text(encoding="utf-8")
    headings = list(HEADING.finditer(text))
    ends = [match.start() for match in headings[1:]] + [len(text)]
    return {
        int(match[1]): {"title": match[2], "text": text[match.start() : end].strip()}
        for match, end in zip(headings, ends, strict=True)
    }


def title(document: str) -> str:
    """Return a document's title, its first line."""
    text = (db.DATA / FILES[document]).read_text(encoding="utf-8")
    return text.splitlines()[0].removeprefix("# ")
