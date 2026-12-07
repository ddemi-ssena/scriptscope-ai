import pytest

from src.parser.moviesum_xml import normalize_character, parse_moviesum_xml


def script(*scenes: str) -> str:
    return "<script>" + "".join(f"<scene>{s}</scene>" for s in scenes) + "</script>"


TAXI = (
    "<stage_direction>INT.  TAXI -- DAY</stage_direction>"
    "<scene_description>Welles gets in .</scene_description>"
    "<character>CAB DRIVER</character>"
    "<dialogue>Where to?</dialogue>"
    "<character>WELLES (V.O.)</character>"
    "<parenthetical>( clears his throat . )</parenthetical>"
    "<dialogue>Follow that limousine.</dialogue>"
    "<character>Cab Driver (CONT'D)</character>"
    "<dialogue>You kidding?</dialogue>"
)


def test_parse_heading_body_and_characters():
    scenes, counts = parse_moviesum_xml(script(TAXI))
    assert len(scenes) == 1
    scene = scenes[0]
    assert scene.index == 0
    assert scene.heading == "INT. TAXI -- DAY"
    assert scene.text.split("\n") == [
        "Welles gets in .",
        "CAB DRIVER",
        "Where to?",
        "WELLES (V.O.)",
        "( clears his throat . )",
        "Follow that limousine.",
        "Cab Driver (CONT'D)",
        "You kidding?",
    ]
    assert scene.characters == ["CAB DRIVER", "WELLES"]
    assert scene.speech_counts == {"CAB DRIVER": 2, "WELLES": 1}
    assert counts == {
        "empty_scenes_skipped": 0,
        "headless_merged": 0,
        "leading_headless_kept": 0,
        "repaired_splits": 0,
    }


def test_parse_multiple_scenes_in_order():
    scenes, _ = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A - DAY</stage_direction><dialogue>one</dialogue>",
            "<stage_direction>EXT. B - NIGHT</stage_direction><dialogue>two</dialogue>",
        )
    )
    assert [(s.index, s.heading, s.text) for s in scenes] == [
        (0, "INT. A - DAY", "one"),
        (1, "EXT. B - NIGHT", "two"),
    ]


def test_parse_heading_not_first_child_keeps_body_order():
    scenes, _ = parse_moviesum_xml(
        script("<dialogue>before</dialogue><stage_direction>INT. A</stage_direction>"
               "<dialogue>after</dialogue>")
    )
    assert scenes[0].heading == "INT. A"
    assert scenes[0].text == "before\nafter"


def test_parse_skips_empty_text_elements_and_counts_empty_scenes():
    scenes, counts = parse_moviesum_xml(
        script(
            "",
            "<scene_description>   </scene_description><dialogue/>",
            "<stage_direction>INT. A</stage_direction><dialogue> </dialogue><dialogue>hi</dialogue>",
        )
    )
    assert [s.text for s in scenes] == ["hi"]
    assert scenes[0].index == 0
    assert counts["empty_scenes_skipped"] == 2


def test_parse_keeps_text_of_unknown_tags():
    scenes, _ = parse_moviesum_xml(
        script("<stage_direction>INT. A</stage_direction><transition>CUT TO:</transition>")
    )
    assert scenes[0].text == "CUT TO:"


def test_parse_unescapes_xml_entities():
    scenes, _ = parse_moviesum_xml(
        script("<stage_direction>INT. BARNES &amp; NOBLE</stage_direction>"
               "<dialogue>5 &lt; 6</dialogue>")
    )
    assert scenes[0].heading == "INT. BARNES & NOBLE"
    assert scenes[0].text == "5 < 6"


def test_parse_empty_script():
    assert parse_moviesum_xml("<script></script>") == ([], {
        "empty_scenes_skipped": 0,
        "headless_merged": 0,
        "leading_headless_kept": 0,
        "repaired_splits": 0,
    })


@pytest.mark.parametrize("bad", ["", "<script><scene>", "not xml at all", "<script></scene>"])
def test_parse_invalid_xml_raises_value_error(bad):
    with pytest.raises(ValueError, match="Not valid MovieSum XML") as info:
        parse_moviesum_xml(bad)
    assert info.value.__cause__ is not None


def test_parse_wrong_root_raises():
    with pytest.raises(ValueError, match="<script> root"):
        parse_moviesum_xml("<screenplay><scene/></screenplay>")


def test_parse_non_scene_child_raises():
    with pytest.raises(ValueError, match="only <scene>"):
        parse_moviesum_xml("<script><title>X</title></script>")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("WELLES", "WELLES"),
        ("  Tom  ", "TOM"),
        ("JOHN (V.O.)", "JOHN"),
        ("JOHN (V.O.) (CONT'D)", "JOHN"),
        ("JOHN(O.S.)", "JOHN"),
        ("MARY  JANE   (ON PHONE)", "MARY JANE"),
        ("(V.O.)", ""),
        ("   ", ""),
        ("DR. (EVIL) SMITH", "DR. (EVIL) SMITH"),
        ("JOHN (V.O.", "JOHN (V.O."),
    ],
)
def test_normalize_character(raw, expected):
    assert normalize_character(raw) == expected


def test_parse_ignores_character_names_that_normalize_to_empty():
    scenes, _ = parse_moviesum_xml(
        script("<stage_direction>INT. A</stage_direction><character>(V.O.)</character>"
               "<dialogue>Hello.</dialogue>")
    )
    assert scenes[0].characters == []
    assert scenes[0].text == "(V.O.)\nHello."


def heads(scenes):
    return [(s.index, s.heading) for s in scenes]


def test_headless_scene_merges_into_previous_scene():
    scenes, counts = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A</stage_direction><character>ANNA</character>"
            "<dialogue>Hi.</dialogue>",
            "<character>BOB (O.S.)</character><dialogue>Hey.</dialogue>"
            "<character>ANNA</character><dialogue>Bye.</dialogue>",
            "<stage_direction>EXT. B</stage_direction><dialogue>Later.</dialogue>",
        )
    )
    assert heads(scenes) == [(0, "INT. A"), (1, "EXT. B")]
    assert scenes[0].text.split("\n") == [
        "ANNA", "Hi.", "BOB (O.S.)", "Hey.", "ANNA", "Bye.",
    ]
    assert scenes[0].characters == ["ANNA", "BOB"]
    assert counts["headless_merged"] == 1
    assert counts["leading_headless_kept"] == 0


def test_leading_headless_scenes_become_one_scene_at_index_0():
    scenes, counts = parse_moviesum_xml(
        script(
            "<character>NAPOLEON</character><dialogue>By</dialogue>"
            "<scene_description>David Scarpa</scene_description>",
            "<scene_description>Draft date: 2023</scene_description>",
            "<stage_direction>EXT. TOULON - 1793</stage_direction><dialogue>Fire!</dialogue>",
        )
    )
    assert heads(scenes) == [(0, ""), (1, "EXT. TOULON - 1793")]
    assert scenes[0].text == "NAPOLEON\nBy\nDavid Scarpa\nDraft date: 2023"
    assert scenes[0].characters == ["NAPOLEON"]
    assert counts["leading_headless_kept"] == 1
    assert counts["headless_merged"] == 0


def test_script_without_any_heading_is_one_leading_scene():
    scenes, counts = parse_moviesum_xml(
        script("<dialogue>one</dialogue>", "<dialogue>two</dialogue>")
    )
    assert heads(scenes) == [(0, "")]
    assert scenes[0].text == "one\ntwo"
    assert counts["leading_headless_kept"] == 1


def test_empty_stage_direction_counts_as_headless():
    scenes, counts = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A</stage_direction><dialogue>one</dialogue>",
            "<stage_direction>  </stage_direction><dialogue>two</dialogue>",
        )
    )
    assert heads(scenes) == [(0, "INT. A")]
    assert scenes[0].text == "one\ntwo"
    assert counts["headless_merged"] == 1


@pytest.mark.parametrize("tag", ["character", "dialogue", "scene_description"])
def test_mistagged_slugline_starts_new_scene(tag):
    scenes, counts = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A</stage_direction><dialogue>before</dialogue>"
            f"<{tag}>EXT.  OCEAN - STORMY NIGHT</{tag}>"
            "<character>KUBO</character><dialogue>after</dialogue>"
        )
    )
    assert heads(scenes) == [(0, "INT. A"), (1, "EXT. OCEAN - STORMY NIGHT")]
    assert scenes[0].text == "before"
    assert scenes[1].text == "KUBO\nafter"
    assert scenes[0].characters == []
    assert scenes[1].characters == ["KUBO"]
    assert counts["repaired_splits"] == 1


def test_repair_limit_100_characters():
    at_limit = "EXT. " + "X" * 95
    over_limit = "EXT. " + "X" * 96
    scenes, counts = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A</stage_direction>"
            f"<scene_description>{over_limit}</scene_description>"
            f"<scene_description>{at_limit}</scene_description>"
        )
    )
    assert len(at_limit) == 100
    assert heads(scenes) == [(0, "INT. A"), (1, at_limit)]
    assert scenes[0].text == over_limit
    assert counts["repaired_splits"] == 1


def test_repair_ignores_parentheticals_and_non_sluglines():
    scenes, counts = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A</stage_direction>"
            "<parenthetical>INT. B</parenthetical>"
            "<dialogue>Into the night.</dialogue>"
        )
    )
    assert heads(scenes) == [(0, "INT. A")]
    assert counts["repaired_splits"] == 0


def test_repair_in_headless_scene_and_leading_content():
    scenes, counts = parse_moviesum_xml(
        script(
            "<scene_description>TITLE PAGE</scene_description>"
            "<character>INT. HOUSE - DAY</character><dialogue>inside</dialogue>",
            "<dialogue>still inside</dialogue>",
        )
    )
    assert heads(scenes) == [(0, ""), (1, "INT. HOUSE - DAY")]
    assert scenes[0].text == "TITLE PAGE"
    assert scenes[1].text == "inside\nstill inside"
    assert counts == {
        "empty_scenes_skipped": 0,
        "headless_merged": 1,
        "leading_headless_kept": 1,
        "repaired_splits": 1,
    }


def test_headless_scene_starting_with_slugline_is_not_counted_as_merged():
    scenes, counts = parse_moviesum_xml(
        script(
            "<stage_direction>INT. A</stage_direction><dialogue>one</dialogue>",
            "<character>EXT. B</character><dialogue>two</dialogue>",
        )
    )
    assert heads(scenes) == [(0, "INT. A"), (1, "EXT. B")]
    assert counts["headless_merged"] == 0
    assert counts["repaired_splits"] == 1


def test_indexes_are_continuous_after_skip_merge_and_split():
    scenes, counts = parse_moviesum_xml(
        script(
            "<dialogue>lead</dialogue>",
            "",
            "<stage_direction>INT. A</stage_direction><dialogue>a</dialogue>"
            "<dialogue>INT. B</dialogue><dialogue>b</dialogue>",
            "<dialogue>merged into b</dialogue>",
            "<stage_direction/>",
            "<stage_direction>EXT. C</stage_direction>",
        )
    )
    assert [s.index for s in scenes] == list(range(len(scenes)))
    assert heads(scenes) == [(0, ""), (1, "INT. A"), (2, "INT. B"), (3, "EXT. C")]
    assert scenes[2].text == "b\nmerged into b"
    assert scenes[3].text == ""
    assert counts == {
        "empty_scenes_skipped": 2,
        "headless_merged": 1,
        "leading_headless_kept": 1,
        "repaired_splits": 1,
    }


def test_speech_counts_cover_every_cue_and_match_characters():
    scenes, _ = parse_moviesum_xml(script(
        "<stage_direction>INT. A</stage_direction>"
        "<character>ANNA</character><dialogue>One.</dialogue>"
        "<character>BOB (O.S.)</character><dialogue>Two.</dialogue>"
        "<character>ANNA (CONT'D)</character><dialogue>Three.</dialogue>"
        "<character>anna</character><dialogue>Four.</dialogue>",
        "<stage_direction>EXT. B</stage_direction><scene_description>Wind.</scene_description>",
    ))
    assert scenes[0].speech_counts == {"ANNA": 3, "BOB": 1}
    assert set(scenes[0].speech_counts) == set(scenes[0].characters)
    assert scenes[1].speech_counts == {}


def test_speech_counts_follow_repaired_split():
    scenes, _ = parse_moviesum_xml(script(
        "<stage_direction>INT. A</stage_direction><character>ANNA</character><dialogue>Hi.</dialogue>"
        "<scene_description>EXT. B - NIGHT</scene_description>"
        "<character>BOB</character><dialogue>Bye.</dialogue>"
    ))
    assert [s.speech_counts for s in scenes] == [{"ANNA": 1}, {"BOB": 1}]
