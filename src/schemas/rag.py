"""Reference films retrieved from the similar-film RAG store (Feature 6)."""
from typing import Literal

from pydantic import BaseModel


class ReferenceFilm(BaseModel):
    imdb_id: str
    title: str
    year: int  # 0 when unknown
    vote_average: float
    matched_on: Literal["summary", "structure", "arc"]
    distance: float  # cosine distance; lower is closer
    excerpt: str  # first 200 characters of the matched document
