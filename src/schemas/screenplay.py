"""Core data models for screenplays."""
from pydantic import BaseModel, Field


class Scene(BaseModel):
    index: int
    heading: str
    text: str = ""
    characters: list[str] = Field(default_factory=list)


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
