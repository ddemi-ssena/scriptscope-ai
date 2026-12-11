import pytest

from src.parser.scene_parser import SLUGLINE, normalize_heading, split_scenes
from src.schemas.screenplay import Scene

SAMPLE = """FADE IN:

INT. KITCHEN - NIGHT
Anna pours coffee.

EXT. STREET - DAY
A car passes.
"""


def test_split_scenes():
    scenes = split_scenes(SAMPLE)
    assert [s.heading for s in scenes] == ["", "INT. KITCHEN - NIGHT", "EXT. STREET - DAY"]
    assert [s.index for s in scenes] == [0, 1, 2]
    assert scenes[0].text == "FADE IN:"
    assert scenes[1].text == "Anna pours coffee."
    assert all(s.characters == [] for s in scenes)


@pytest.mark.parametrize(
    "line",
    [
        "INT. KITCHEN - NIGHT",
        "EXT. STREET - DAY",
        "INT./EXT. CAR - MOVING",
        "INT/EXT CAR",
        "I/E. CAR",
        "INT: CONVENIENCE STORE. DAY",
        "INT SISTINE CHAPEL NIGHT",
        "EXT ST. PETER'S SQUARE NIGHT",
        "INTERIOR - BRIDGE - DAY",
        "EXTERIOR - DAY",
        "   INT. KITCHEN - NIGHT",
    ],
)
def test_slugline_accepts(line):
    assert SLUGLINE.match(line)


@pytest.mark.parametrize(
    "line",
    [
        "INTO THE NIGHT",
        "EXTRA! EXTRA!",
        "INTERNAL AFFAIRS",
        "INT.",
        "EXTERIOR",
        "int. kitchen",
        "Interior design is hard.",
    ],
)
def test_slugline_rejects(line):
    assert not SLUGLINE.match(line)


def test_normalize_heading_collapses_whitespace():
    assert normalize_heading("  INT.  MIAMI AIRPORT,\tTERMINAL -- DAY ") == (
        "INT. MIAMI AIRPORT, TERMINAL -- DAY"
    )


def test_split_scenes_normalizes_heading():
    scenes = split_scenes("INT.  MIAMI AIRPORT -- DAY\nWelles waits.")
    assert scenes[0].heading == "INT. MIAMI AIRPORT -- DAY"


def test_split_scenes_whitespace_only_leading_text_makes_no_scene():
    scenes = split_scenes("\n   \n\nINT. KITCHEN - NIGHT\nAnna pours coffee.")
    assert [s.heading for s in scenes] == ["INT. KITCHEN - NIGHT"]
    assert scenes[0].index == 0


def test_split_scenes_without_slugline_is_one_headless_scene():
    scenes = split_scenes("Just some notes.\nNo headings here.")
    assert scenes == [Scene(index=0, heading="", text="Just some notes.\nNo headings here.")]


def test_split_scenes_keeps_scene_with_empty_body():
    scenes = split_scenes("INT. KITCHEN - NIGHT\nEXT. STREET - DAY\nA car passes.")
    assert [s.heading for s in scenes] == ["INT. KITCHEN - NIGHT", "EXT. STREET - DAY"]
    assert scenes[0].text == ""


@pytest.mark.parametrize("text", ["", "   \n\n  "])
def test_split_scenes_empty_input(text):
    assert split_scenes(text) == []


def test_scene_characters_default_is_empty_and_independent():
    a = Scene(index=0, heading="INT. A")
    b = Scene(index=1, heading="INT. B")
    a.characters.append("ANNA")
    a.speech_counts["ANNA"] = 1
    assert b.characters == []
    assert b.speech_counts == {}


DIALOGUE = """Title Page
WRITTEN BY
JOHN SMITH

INT. KITCHEN - NIGHT

Anna pours coffee.

ANNA
Morning.

BOB (V.O.)
It's midnight.

ANNA (CONT'D)
(beat)
Still.

CUT TO:

EXT. STREET - DAY

Rain.
"""


def test_split_scenes_detects_cues():
    scenes = split_scenes(DIALOGUE)
    assert [s.heading for s in scenes] == ["", "INT. KITCHEN - NIGHT", "EXT. STREET - DAY"]
    kitchen = scenes[1]
    assert kitchen.characters == ["ANNA", "BOB"]
    assert kitchen.speech_counts == {"ANNA": 2, "BOB": 1}
    assert "BOB (V.O.)\nIt's midnight." in kitchen.text


def test_split_scenes_front_matter_and_silent_scene_have_no_cues():
    scenes = split_scenes(DIALOGUE)
    assert scenes[0].characters == [] and scenes[0].speech_counts == {}
    assert scenes[2].characters == [] and scenes[2].speech_counts == {}


@pytest.mark.parametrize(
    "line",
    [
        "CUT TO:",
        "CONTINUED",
        "(CONTINUED)",
        "MORE",
        "(MORE)",
        "THE END",
        "FADE OUT",
        "BACK TO SCENE",
        "THE DOOR SLAMS.",
        "NO!",
        "WHAT?",
        "Anna",
        "ANNA walks in",
        "A VERY LONG NAME WITH TOO MANY WORDS",
        "X" * 41,
        "(beat)",
        "123",
    ],
)
def test_non_cue_lines(line):
    scene = split_scenes(f"INT. ROOM - DAY\n{line}\nSome words follow.")[0]
    assert scene.speech_counts == {}


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("ANNA", "ANNA"),
        ("  DR. SMITH  ", "DR. SMITH"),
        ("MARY-JANE", "MARY-JANE"),
        ("O'BRIEN (O.S.)", "O'BRIEN"),
        ("COP #2", "COP #2"),
        ("JOHN'S VOICE", "JOHN'S VOICE"),
        ("ANNA (into phone) (CONT'D)", "ANNA"),
    ],
)
def test_cue_names(line, name):
    scene = split_scenes(f"INT. ROOM - DAY\n{line}\nSome words follow.")[0]
    assert scene.speech_counts == {name: 1}


def test_cue_needs_dialogue_right_below():
    scene = split_scenes("INT. ROOM - DAY\nANNA\n\nShe leaves.\nBOB")[0]
    assert scene.speech_counts == {}


def test_very_long_capital_line_is_not_a_cue_and_stays_fast():
    scene = split_scenes("INT. ROOM - DAY\n" + "A" * 200_000 + "a\nWords.")[0]
    assert scene.speech_counts == {}


def test_indented_cue_with_extension():
    scene = split_scenes("INT. ROOM - DAY\n" + " " * 37 + "ANNA (V.O.) (CONT'D)\n" + " " * 25 + "Hello.")[0]
    assert scene.speech_counts == {"ANNA": 1}
