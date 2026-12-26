"""Small, deterministic transformations for labeled plain prose."""

from __future__ import annotations

import re
from collections.abc import Iterator


def prose_forms(*sentences: str) -> Iterator[str]:
    """Vary an apostrophe and one word gap, yielding each original first.

    Use only for sentences where wrapping is stylistic. Preserve existing
    newlines and stay away from Markdown block markers and indentation.
    """
    for text in sentences:
        for phrase in dict.fromkeys((text, re.sub(r"(?<=\w)'(?=\w)", "’", text))):
            yield phrase
            for gap in re.finditer(r"(?<=[\w.,:;?!]) (?=[a-zA-Z0-9])", phrase):
                for separator in ("  ", "\n", "\r\n"):
                    yield phrase[: gap.start()] + separator + phrase[gap.end() :]
