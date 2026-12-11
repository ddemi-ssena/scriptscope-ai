import pytest

from src.analysis.emotion_classifier import CHUNK_WORDS, chunk_words, classify_scene


def fake(answers):
    """A Classify that returns `answers` in order and records each call's texts."""
    calls = []

    def classify(texts):
        calls.append(texts)
        return answers[:len(texts)]

    classify.calls = calls
    return classify


def test_chunk_words_splits_at_the_limit():
    text = " ".join(["w"] * (CHUNK_WORDS + 1))
    assert [len(chunk) for chunk in chunk_words(text)] == [CHUNK_WORDS, 1]
    assert [len(chunk) for chunk in chunk_words(" ".join(["w"] * CHUNK_WORDS))] == [CHUNK_WORDS]
    assert chunk_words("  \n ") == []


def test_single_chunk_takes_argmax_and_its_probability():
    classify = fake([{"joy": 0.7, "fear": 0.2, "neutral": 0.1}])
    assert classify_scene("She laughs.", classify) == ("joy", 0.7)
    assert classify.calls == [["She laughs."]]


def test_chunks_are_classified_in_one_call_and_weighted_by_length():
    text = " ".join(["a"] * CHUNK_WORDS + ["b"] * 100)
    classify = fake([{"fear": 1.0}, {"joy": 1.0}])
    emotion, score = classify_scene(text, classify)
    assert len(classify.calls) == 1 and len(classify.calls[0]) == 2
    assert emotion == "fear" and score == pytest.approx(300 / 400)


def test_short_strong_chunk_loses_to_long_weak_one():
    text = " ".join(["a"] * CHUNK_WORDS + ["b"] * 10)
    classify = fake([{"sadness": 0.6, "anger": 0.4}, {"anger": 1.0}])
    assert classify_scene(text, classify)[0] == "sadness"


def test_empty_text_is_neutral_without_a_model_call():
    classify = fake([])
    assert classify_scene("   ", classify) == ("neutral", 1.0)
    assert classify.calls == []


def test_unknown_label_raises():
    with pytest.raises(ValueError, match="unknown label 'LABEL_0'"):
        classify_scene("Words.", fake([{"LABEL_0": 1.0}]))


def test_missing_transformers_names_the_install_command(monkeypatch):
    import builtins

    from src.analysis import emotion_classifier

    real_import = builtins.__import__

    def no_transformers(name, *args, **kwargs):
        if name == "transformers":
            raise ImportError("No module named 'transformers'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_transformers)
    with pytest.raises(ModuleNotFoundError, match="pip install transformers torch"):
        emotion_classifier.make_transformer_classify()
