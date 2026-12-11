"""Local transformer emotion classifier (Feature 11a).

Scores a scene's emotion with a Hugging Face model that outputs the same 7 labels
as `Emotion` (Ekman 6 + neutral). The model reads at most 512 tokens, so a scene
is split into word chunks whose probabilities are averaged, weighted by length.
The model card declares no license: used for the local benchmark only.
transformers and torch are not in requirements.txt (the classifier did not beat
the LLM taggers); install them by hand to rerun the benchmark.
"""
from collections.abc import Callable
from typing import get_args

from src.schemas.screenplay import Emotion

EMOTION_MODEL = "j-hartmann/emotion-english-distilroberta-base"
CHUNK_WORDS = 300  # well under 512 tokens for screenplay English
# Texts in, per text a label -> probability dict out.
Classify = Callable[[list[str]], list[dict[str, float]]]
EMOTIONS: tuple[str, ...] = get_args(Emotion)
INSTALL_HINT = "pip install transformers torch"


def make_transformer_classify(model: str = EMOTION_MODEL) -> Classify:
    """The real pipeline; transformers (and torch) load only here."""
    try:
        from transformers import pipeline
    except ImportError as error:
        raise ModuleNotFoundError(
            f"The transformer backend needs transformers and torch, which are optional. Run `{INSTALL_HINT}`."
        ) from error

    classifier = pipeline("text-classification", model=model, top_k=None, truncation=True)

    def classify(texts: list[str]) -> list[dict[str, float]]:
        return [{item["label"]: float(item["score"]) for item in result} for result in classifier(texts)]

    return classify


def chunk_words(text: str, size: int = CHUNK_WORDS) -> list[list[str]]:
    words = text.split()
    return [words[i:i + size] for i in range(0, len(words), size)]


def classify_scene(text: str, classify: Classify) -> tuple[Emotion, float]:
    """(emotion, its length-weighted mean probability); empty text is ("neutral", 1.0) with no model call."""
    chunks = chunk_words(text)
    if not chunks:
        return "neutral", 1.0
    results = classify([" ".join(chunk) for chunk in chunks])
    total = sum(len(chunk) for chunk in chunks)
    averaged = dict.fromkeys(EMOTIONS, 0.0)
    for chunk, probabilities in zip(chunks, results, strict=True):
        for label, probability in probabilities.items():
            if label not in averaged:
                raise ValueError(f"The emotion model returned an unknown label {label!r}.")
            averaged[label] += probability * len(chunk) / total
    emotion = max(EMOTIONS, key=lambda label: averaged[label])  # ties go to the earlier label
    return emotion, min(averaged[emotion], 1.0)
