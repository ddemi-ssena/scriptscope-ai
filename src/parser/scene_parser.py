"""Split raw screenplay text into scenes using sluglines."""
import re

from src.schemas.screenplay import Scene

# A scene heading: INT/EXT (with or without a dot), INTERIOR/EXTERIOR, INT/EXT
# combinations, or I/E, then a separator (".", ":" or whitespace), then text.
# Case-sensitive, so ordinary prose ("Interior design ...") never matches.
SLUGLINE = re.compile(
    r"^\s*(?:INT\.?\s*/\s*EXT\.?|I\s*/\s*E\.?|INTERIOR|EXTERIOR|INT|EXT)(?:\.|:|\s)\s*\S"
)
# One trailing parenthesized extension, e.g. " (V.O.)" or "(CONT'D)".
CHARACTER_EXTENSION = re.compile(r"\s*\([^()]*\)\s*$")
# A speaker cue in plain text: capitals, digits and a few name characters, not
# ending like a sentence or a transition.
CUE_NAME = re.compile(r"[A-Z0-9 .'&#-]*[A-Z][A-Z0-9 .'&#-]*")
MAX_CUE_WORDS = 4
MAX_CUE_CHARS = 40
# Room for indentation and extensions; longer lines never reach the regexes.
MAX_CUE_LINE = 140
LAYOUT_WORDS = {
    "CONTINUED", "MORE", "THE END", "FADE IN", "FADE OUT", "FADE TO BLACK", "CUT TO", "INTERCUT",
    "BACK TO SCENE", "MONTAGE", "END MONTAGE", "SUPER", "TITLE",
}


def normalize_heading(line: str) -> str:
    """Strip and collapse whitespace runs: 'INT.  MIAMI' -> 'INT. MIAMI'."""
    return " ".join(line.split())


def _strip_extensions(name: str) -> str:
    """'John (V.O.) (CONT'D)' -> 'John', whitespace collapsed."""
    name = name.strip()
    while CHARACTER_EXTENSION.search(name):
        name = CHARACTER_EXTENSION.sub("", name, count=1)
    return " ".join(name.split())


def normalize_character(name: str) -> str:
    """'John (V.O.) (CONT'D)' -> 'JOHN'. Returns "" when nothing is left."""
    return _strip_extensions(name).upper()


def _cue_name(line: str, next_line: str | None) -> str:
    """The speaker's name when `line` is a character cue directly above dialogue, else ""."""
    if next_line is None or not next_line.strip() or SLUGLINE.match(line):
        return ""
    if len(line) > MAX_CUE_LINE:
        return ""
    name = _strip_extensions(line)
    if (len(name) > MAX_CUE_CHARS or not CUE_NAME.fullmatch(name) or len(name.split()) > MAX_CUE_WORDS
            or name[-1] in ".!?:" or name in LAYOUT_WORDS):
        return ""
    return name


def _with_cues(scene: Scene) -> Scene:
    lines = scene.text.splitlines()
    characters: list[str] = []
    counts: dict[str, int] = {}
    for i, line in enumerate(lines):
        name = _cue_name(line, lines[i + 1] if i + 1 < len(lines) else None)
        if name:
            if name not in counts:
                characters.append(name)
            counts[name] = counts.get(name, 0) + 1
    return scene.model_copy(update={"characters": characters, "speech_counts": counts})


def split_scenes(text: str) -> list[Scene]:
    """Split plain screenplay text into scenes at each slugline.

    Non-blank text before the first slugline becomes a leading scene with
    heading "" (index 0). In headed scenes, speaker cues (a name in capitals on
    its own line, directly above dialogue) fill `characters` and
    `speech_counts`; the front-matter scene never gets cues.
    """
    scenes: list[Scene] = []
    heading = ""
    body: list[str] = []

    def flush() -> None:
        body_text = "\n".join(body).strip()
        if heading or body_text:
            scene = Scene(index=len(scenes), heading=heading, text=body_text)
            scenes.append(_with_cues(scene) if heading else scene)

    for line in text.splitlines():
        if SLUGLINE.match(line):
            flush()
            heading, body = normalize_heading(line), []
        else:
            body.append(line)
    flush()
    return scenes
