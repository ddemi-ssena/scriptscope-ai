"""Core data models for screenplays."""
from pydantic import BaseModel, Field


class Scene(BaseModel):
    index: int
    heading: str
    text: str = ""


class MovieMeta(BaseModel):
    title: str
    year: int | None = None
    tmdb_id: int | None = None
    genres: list[str] = Field(default_factory=list)


class Screenplay(BaseModel):
    meta: MovieMeta
    scenes: list[Scene] = Field(default_factory=list)
