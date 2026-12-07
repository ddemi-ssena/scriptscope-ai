import pytest

from src.analysis.scene_tagger import (
    MAX_SCENE_CHARS,
    NARRATIVE_FUNCTIONS,
    TRUNCATION_MARKER,
    build_prompt,
)
from src.benchmark.labeler import RESUME_HINT, run_labeler, scene_text
from src.schemas.benchmark import BenchmarkScene, HandLabel
from src.schemas.screenplay import Scene


def make_scene(sample_id, text="Some action."):
    return BenchmarkScene(
        sample_id=sample_id, imdb_id=f"tt{sample_id}", title=f"Film {sample_id}",
        scene_index=sample_id * 10, heading=f"INT. ROOM {sample_id} - DAY", text=text,
    )


class Session:
    """Scripted answers for `ask`, captured output for `show`, saved labels for `save`."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []
        self.output = []
        self.saved = []

    def ask(self, prompt):
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def show(self, text):
        self.output.append(text)

    def run(self, scenes, labeled=()):
        return run_labeler(scenes, set(labeled), self.saved.append, ask=self.ask, show=self.show)

    @property
    def text(self):
        return "\n".join(self.output)


def test_full_label_saved():
    session = Session("3", "2")  # fear, conflict
    counts = session.run([make_scene(1)])
    assert session.saved == [HandLabel(sample_id=1, emotion="fear", narrative_function="conflict")]
    assert counts == {"labeled": 1, "skipped": 0, "remaining": 0}
    assert "Scene 1/1 - Film 1 (tt1) #10" in session.text
    assert "INT. ROOM 1 - DAY" in session.text and "Some action." in session.text


def test_invalid_input_is_asked_again():
    session = Session("9", "fear", "", "7", " 1 ")  # neutral, setup
    session.run([make_scene(1)])
    assert session.saved == [HandLabel(sample_id=1, emotion="neutral", narrative_function="setup")]
    assert session.text.count("Please type a number 1-7") == 3


def test_question_mark_shows_definitions():
    session = Session("?", "4", "?", "5")
    session.run([make_scene(1)])
    assert "  joy: happiness, amusement, love, relief, pride" in session.output
    assert f"  action: {NARRATIVE_FUNCTIONS['action']}" in session.output
    assert session.saved[0].emotion == "joy" and session.saved[0].narrative_function == "action"


def test_labeler_function_definitions_match_the_prompt():
    scene = make_scene(1)
    session = Session("4", "?", "5")
    session.run([scene])
    prompt = build_prompt(Scene(index=scene.scene_index, heading=scene.heading, text=scene.text))
    for label, meaning in NARRATIVE_FUNCTIONS.items():
        assert f"  {label}: {meaning}" in session.output
        assert f"- {label}: {meaning}\n" in prompt


@pytest.mark.parametrize("answers", [("s",), ("1", "s")])
def test_skip_is_saved_as_skipped(answers):
    session = Session(*answers, "4", "1")
    counts = session.run([make_scene(1), make_scene(2)])
    assert session.saved[0] == HandLabel(sample_id=1, skipped=True)
    assert session.saved[1].sample_id == 2
    assert counts == {"labeled": 1, "skipped": 1, "remaining": 0}


@pytest.mark.parametrize("stop", ["q", EOFError(), KeyboardInterrupt()])
def test_stopping_mid_scene_saves_nothing_for_it(stop):
    session = Session("4", "1", "2", stop)  # scene 1 done; scene 2 stopped at function
    counts = session.run([make_scene(1), make_scene(2), make_scene(3)])
    assert [label.sample_id for label in session.saved] == [1]
    assert counts == {"labeled": 1, "skipped": 0, "remaining": 2}
    assert RESUME_HINT in session.output


def test_resume_asks_only_remaining_scenes():
    session = Session("4", "1")
    counts = session.run([make_scene(1), make_scene(2), make_scene(3)], labeled={1, 3})
    assert [label.sample_id for label in session.saved] == [2]
    assert "Scene 2/3" in session.text and "Scene 1/3" not in session.text
    assert counts["remaining"] == 0


def test_long_text_is_cut_like_the_tagger():
    scene = make_scene(1, text="x" * (MAX_SCENE_CHARS + 10))
    assert scene_text(scene) == "x" * MAX_SCENE_CHARS + "\n" + TRUNCATION_MARKER
    assert scene_text(make_scene(1, text="y" * MAX_SCENE_CHARS)) == "y" * MAX_SCENE_CHARS


@pytest.mark.parametrize(
    "fields",
    [
        {"skipped": True, "emotion": "joy"},
        {"emotion": "joy"},
        {"narrative_function": "setup"},
        {},
    ],
)
def test_hand_label_requires_both_labels_or_skip(fields):
    with pytest.raises(ValueError):
        HandLabel(sample_id=1, **fields)


@pytest.mark.parametrize("length", [40, MAX_SCENE_CHARS + 500])
def test_labeler_text_matches_what_the_tagger_sends(length):
    scene = make_scene(1, text=("Line of action. " * (length // 16 + 1))[:length])
    prompt = build_prompt(Scene(index=scene.scene_index, heading=scene.heading, text=scene.text))
    assert f"SCENE TEXT:\n{scene_text(scene)}\n" in prompt
