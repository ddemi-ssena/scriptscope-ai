"""Split raw screenplay text into scenes using sluglines."""
import re

from src.schemas.screenplay import Scene

SLUGLINE = re.compile(r"^\s*(INT\.|EXT\.|INT/EXT\.|I/E\.)\s*\S")


def split_scenes(text: str) -> list[Scene]:
    scenes: list[Scene] = []
    heading: str | None = None
    body: list[str] = []

    def flush() -> None:
        if heading is not None:
            scenes.append(Scene(index=len(scenes), heading=heading, text="\n".join(body).strip()))

    for line in text.splitlines():
        if SLUGLINE.match(line):
            flush()
            heading, body = line.strip(), []
        elif heading is not None:
            body.append(line)
    flush()
    return scenes
