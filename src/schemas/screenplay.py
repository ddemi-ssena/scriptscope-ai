"""Core data models for screenplays."""
from typing import Literal

from pydantic import BaseModel, Field

# GoEmotions Ekman grouping.
Emotion = Literal["anger", "disgust", "fear", "joy", "sadness", "surprise", "neutral"]
# What a scene does for the story.
NarrativeFunction = Literal[
    "setup", "conflict", "revelation", "decision", "action", "transition", "resolution"
]


class Scene(BaseModel):
    index: int
    heading: str
    text: str = ""
    characters: list[str] = Field(default_factory=list)
    # Speeches (character cues) per character in this scene; MovieSum XML only.
    speech_counts: dict[str, int] = Field(default_factory=dict)


class MovieMeta(BaseModel):
    title: str
    year: int | None = None
    tmdb_id: int | None = None
    genres: list[str] = Field(default_factory=list)
    imdb_id: str | None = None
    budget: int | None = None
    revenue: int | None = None
    vote_average: float | None = None
    vote_count: int | None = None


class Screenplay(BaseModel):
    meta: MovieMeta
    scenes: list[Scene] = Field(default_factory=list)


class SceneAnalysis(BaseModel):
    """LLM tags for one scene (Feature 3a)."""

    scene_index: int
    emotion: Emotion
    # strict: the model's answer is untrusted; no "0.5" strings or true -> 1.0
    intensity: float = Field(ge=0.0, le=1.0, strict=True)
    narrative_function: NarrativeFunction
