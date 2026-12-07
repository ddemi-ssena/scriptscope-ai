"""Parse MovieSum's XML-tagged screenplays into scenes.

MovieSum scripts look like:

    <script>
      <scene>
        <stage_direction>INT. TAXI -- DAY</stage_direction>
        <scene_description>Welles gets in.</scene_description>
        <character>CAB DRIVER</character>
        <dialogue>Where to?</dialogue>
      </scene>
    </script>

Only for MovieSum data; plain-text scripts go through `split_scenes`.
"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from src.parser.scene_parser import SLUGLINE, normalize_heading
from src.schemas.screenplay import Scene

HEADING_TAG = "stage_direction"
CHARACTER_TAG = "character"
# Tags in which MovieSum sometimes puts a slugline that should start a new scene.
REPAIRABLE_TAGS = {"character", "dialogue", "scene_description"}
# Longer text that starts with INT/EXT is action, not a heading.
MAX_REPAIRED_HEADING_LENGTH = 100
# One trailing parenthesized extension, e.g. " (V.O.)" or "(CONT'D)".
CHARACTER_EXTENSION = re.compile(r"\s*\([^()]*\)\s*$")


def normalize_character(name: str) -> str:
    """'John (V.O.) (CONT'D)' -> 'JOHN'. Returns "" when nothing is left."""
    name = name.strip()
    while CHARACTER_EXTENSION.search(name):
        name = CHARACTER_EXTENSION.sub("", name, count=1)
    return " ".join(name.split()).upper()


@dataclass
class _SceneDraft:
    heading: str
    lines: list[str] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)
    speech_counts: dict[str, int] = field(default_factory=dict)

    def add(self, tag: str, text: str) -> None:
        self.lines.append(text)
        if tag == CHARACTER_TAG:
            name = normalize_character(text)
            if name:
                if name not in self.characters:
                    self.characters.append(name)
                self.speech_counts[name] = self.speech_counts.get(name, 0) + 1


def is_mistagged_slugline(tag: str, text: str) -> bool:
    return (
        tag in REPAIRABLE_TAGS
        and len(text) <= MAX_REPAIRED_HEADING_LENGTH
        and SLUGLINE.match(text) is not None
    )


def parse_moviesum_xml(script: str) -> tuple[list[Scene], dict[str, int]]:
    """Parse one MovieSum script into scenes, plus counts of what was skipped or changed.

    - A <scene> without a heading is merged into the previous scene. Headless
      content before the first heading becomes one leading scene with
      heading "" at index 0 (a script with no headings becomes that one scene).
    - A slugline mis-tagged as character/dialogue/scene_description starts a
      new scene; the rest of that <scene> belongs to it.
    """
    try:
        root = ET.fromstring(script)
    except ET.ParseError as error:
        raise ValueError(f"Not valid MovieSum XML: {error}") from error
    if root.tag != "script":
        raise ValueError(f"Expected a <script> root element, got <{root.tag}>")

    counts = {
        "empty_scenes_skipped": 0,
        "headless_merged": 0,
        "leading_headless_kept": 0,
        "repaired_splits": 0,
    }
    leading: _SceneDraft | None = None  # headless content before the first heading
    drafts: list[_SceneDraft] = []

    def headless_target() -> _SceneDraft:
        nonlocal leading
        if drafts:
            counts["headless_merged"] += 1
            return drafts[-1]
        if leading is None:
            leading = _SceneDraft(heading="")
            counts["leading_headless_kept"] = 1
        return leading

    for scene in root:
        if scene.tag != "scene":
            raise ValueError(f"Expected only <scene> elements under <script>, got <{scene.tag}>")
        parts = [(child.tag, "".join(child.itertext()).strip()) for child in scene]
        parts = [(tag, text) for tag, text in parts if text]
        if not parts:
            counts["empty_scenes_skipped"] += 1
            continue

        heading_at = next((i for i, (tag, _) in enumerate(parts) if tag == HEADING_TAG), None)
        current: _SceneDraft | None = None
        if heading_at is not None:
            current = _SceneDraft(heading=normalize_heading(parts[heading_at][1]))
            drafts.append(current)

        for i, (tag, text) in enumerate(parts):
            if i == heading_at:
                continue
            if is_mistagged_slugline(tag, text):
                current = _SceneDraft(heading=normalize_heading(text))
                drafts.append(current)
                counts["repaired_splits"] += 1
                continue
            if current is None:  # headless scene: resolved on its first body element
                current = headless_target()
            current.add(tag, text)

    ordered = ([leading] if leading is not None else []) + drafts
    scenes = [
        Scene(index=i, heading=d.heading, text="\n".join(d.lines), characters=d.characters,
              speech_counts=d.speech_counts)
        for i, d in enumerate(ordered)
    ]
    return scenes, counts
