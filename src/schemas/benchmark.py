"""Records for the emotion benchmark (Feature 3b)."""
from typing import Self

from pydantic import BaseModel, Field, model_validator

from src.schemas.screenplay import Emotion, NarrativeFunction


class BenchmarkScene(BaseModel):
    """One sampled scene; its text is stored so labels and tags see identical input."""

    sample_id: int = Field(ge=1)
    imdb_id: str
    title: str
    scene_index: int
    heading: str = Field(min_length=1)
    text: str


class HandLabel(BaseModel):
    """A human's labels for one sample scene, or a skip."""

    sample_id: int
    emotion: Emotion | None = None
    narrative_function: NarrativeFunction | None = None
    skipped: bool = False

    @model_validator(mode="after")
    def _labels_match_skipped(self) -> Self:
        given = [self.emotion is not None, self.narrative_function is not None]
        if self.skipped and any(given):
            raise ValueError("a skipped label must not set emotion or narrative_function")
        if not self.skipped and not all(given):
            raise ValueError("a label needs both emotion and narrative_function unless skipped")
        return self


class ModelTag(BaseModel):
    """The 3a tagger's answer for one sample scene."""

    sample_id: int
    emotion: Emotion
    intensity: float = Field(ge=0.0, le=1.0, strict=True)
    narrative_function: NarrativeFunction


class EmotionTag(BaseModel):
    """An emotion-only answer for one sample scene (Feature 11a transformer classifier).

    `intensity` is the classifier's probability for its label, not an LLM's strength judgement.
    """

    sample_id: int
    emotion: Emotion
    intensity: float = Field(ge=0.0, le=1.0, strict=True)
