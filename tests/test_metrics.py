import pytest

from src.benchmark.metrics import accuracy, cohen_kappa, confusion


def test_perfect_agreement():
    pairs = [("joy", "joy"), ("fear", "fear"), ("anger", "anger")]
    assert accuracy(pairs) == 1.0
    assert cohen_kappa(pairs) == pytest.approx(1.0)


def test_hand_computed_kappa():
    # observed 3/4; human a/b = 1/2 each, model a = 1/4, b = 3/4 -> expected 1/2
    pairs = [("a", "a"), ("a", "b"), ("b", "b"), ("b", "b")]
    assert accuracy(pairs) == 0.75
    assert cohen_kappa(pairs) == pytest.approx(0.5)


def test_kappa_can_be_negative():
    pairs = [("a", "b"), ("b", "a")]
    assert cohen_kappa(pairs) == pytest.approx(-1.0)


def test_kappa_undefined_when_one_label_dominates_both_sides():
    assert cohen_kappa([("neutral", "neutral")] * 4) is None


def test_confusion_rows_are_human_columns_are_model():
    table = confusion([("a", "b"), ("a", "b"), ("b", "b")], ["a", "b", "c"])
    assert table == {
        "a": {"a": 0, "b": 2, "c": 0},
        "b": {"a": 0, "b": 1, "c": 0},
        "c": {"a": 0, "b": 0, "c": 0},
    }


def test_confusion_rejects_unknown_label():
    with pytest.raises(ValueError, match="unknown label"):
        confusion([("a", "z")], ["a", "b"])


def test_empty_pairs_raise():
    with pytest.raises(ValueError):
        accuracy([])
    with pytest.raises(ValueError):
        cohen_kappa([])
