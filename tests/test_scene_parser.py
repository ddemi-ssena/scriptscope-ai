from src.data_prep.merge import normalize_title
from src.parser.scene_parser import split_scenes

SAMPLE = """FADE IN:

INT. KITCHEN - NIGHT
Anna pours coffee.

EXT. STREET - DAY
A car passes.
"""


def test_split_scenes():
    scenes = split_scenes(SAMPLE)
    assert [s.heading for s in scenes] == ["INT. KITCHEN - NIGHT", "EXT. STREET - DAY"]
    assert scenes[0].text == "Anna pours coffee."


def test_normalize_title():
    assert normalize_title("The Matrix: Reloaded ") == "the matrix reloaded"
