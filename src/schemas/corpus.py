"""Records for the tagged sample corpus (Feature 11b)."""
from pydantic import BaseModel, Field

from src.schemas.reception import Tier


class CorpusFilm(BaseModel):
    """One sampled dataset film and the reception tier it was drawn for."""

    imdb_id: str
    title: str
    split: str
    tier: Tier
    vote_average: float


class CorpusSample(BaseModel):
    """The drawn sample, stored once; `films` is the tagging order."""

    seed: int
    per_tier: int = Field(ge=1)
    scenes_per_film: int = Field(ge=1)
    cuts: tuple[float, float]
    films: list[CorpusFilm]
