"""Script coverage report assembled by the Script Doctor pipeline (Feature 7)."""
from typing import Literal

from pydantic import BaseModel, Field

from src.schemas.character_graph import CharacterStats, FilmGraphMetrics
from src.schemas.rag import ReferenceFilm
from src.schemas.reception import ReceptionPrediction


class SceneLength(BaseModel):
    index: int
    heading: str
    words: int = Field(ge=0)


class PacingSummary(BaseModel):
    scene_count: int = Field(ge=0)
    total_words: int = Field(ge=0)
    median_scene_words: float = Field(ge=0.0)
    short_scene_share: float = Field(ge=0.0, le=1.0)
    long_scene_share: float = Field(ge=0.0, le=1.0)
    longest: list[SceneLength]


class EmotionSummary(BaseModel):
    tagged: int = Field(ge=0)
    total: int = Field(ge=0)
    emotions: dict[str, int]
    narrative_functions: dict[str, int]
    valence_thirds: list[float]  # beginning, middle, end; empty when fewer than 3 tagged scenes


class CharacterSummary(BaseModel):
    metrics: FilmGraphMetrics
    top: list[CharacterStats]


class FeatureComparison(BaseModel):
    """One script number against the same number for highly rated films."""

    feature: str
    value: float
    percentile: float = Field(ge=0.0, le=100.0)
    p25: float
    p75: float
    label: Literal["low", "typical", "high"]


class CoverageReport(BaseModel):
    report_id: str
    title: str
    year: int | None
    genres: list[str]
    imdb_id: str | None
    source: Literal["dataset", "file"]
    structural_note: str
    pacing: PacingSummary
    emotion: EmotionSummary | None
    characters: CharacterSummary | None
    reception: ReceptionPrediction | None
    reference_films: list[ReferenceFilm]
    assessment: str | None
    assessment_model: str | None
    skipped: dict[str, str]  # section -> reason
    caveats: list[str]
    comparisons: list[FeatureComparison] = Field(default_factory=list)  # empty in reports made before the fix
    arc_comparisons: list[FeatureComparison] = Field(default_factory=list)  # emotion arc (Feature 12a)
