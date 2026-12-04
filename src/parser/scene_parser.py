"""Split raw screenplay text into scenes using sluglines."""
import re

from src.schemas.screenplay import Scene

# A scene heading: INT/EXT (with or without a dot), INTERIOR/EXTERIOR, INT/EXT
# combinations, or I/E, then a separator (".", ":" or whitespace), then text.
# Case-sensitive, so ordinary prose ("Interior design ...") never matches.
SLUGLINE = re.compile(
    r"^\s*(?:INT\.?\s*/\s*EXT\.?|I\s*/\s*E\.?|INTERIOR|EXTERIOR|INT|EXT)(?:\.|:|\s)\s*\S"
)


def normalize_heading(line: str) -> str:
    """Strip and collapse whitespace runs: 'INT.  MIAMI' -> 'INT. MIAMI'."""
    return " ".join(line.split())


def split_scenes(text: str) -> list[Scene]:
    """Split plain screenplay text into scenes at each slugline.

    Non-blank text before the first slugline becomes a leading scene with
    heading "" (index 0). Plain text has no character tags, so `characters`
    stays empty.
    """
    scenes: list[Scene] = []
    heading = ""
    body: list[str] = []

    def flush() -> None:
        body_text = "\n".join(body).strip()
        if heading or body_text:
            scenes.append(Scene(index=len(scenes), heading=heading, text=body_text))

    for line in text.splitlines():
        if SLUGLINE.match(line):
            flush()
            heading, body = normalize_heading(line), []
        else:
            body.append(line)
    flush()
    return scenes
