"""Character interaction graph results for one film (Feature 4)."""
from pydantic import BaseModel, Field


class CharacterStats(BaseModel):
    name: str
    speeches: int = Field(ge=0)
    scenes: int = Field(ge=0)
    speech_share: float = Field(ge=0.0, le=1.0)
    degree: int = Field(ge=0)  # distinct scene partners
    weighted_degree: int = Field(ge=0)  # sum of shared-scene counts
    first_scene: int
    last_scene: int


class CharacterEdge(BaseModel):
    source: str
    target: str
    weight: int = Field(ge=1)  # scenes in which both speak


class FilmGraphMetrics(BaseModel):
    character_count: int = Field(ge=0)
    edge_count: int = Field(ge=0)
    density: float = Field(ge=0.0, le=1.0)
    total_speeches: int = Field(ge=0)
    scenes_with_dialogue: int = Field(ge=0)
    components: int = Field(ge=0)
    top_character: str | None
    top_speech_share: float = Field(ge=0.0, le=1.0)


class CharacterGraph(BaseModel):
    imdb_id: str
    title: str
    merged_names: dict[str, str] = Field(default_factory=dict)  # alias -> name
    film: FilmGraphMetrics
    characters: list[CharacterStats] = Field(default_factory=list)
    edges: list[CharacterEdge] = Field(default_factory=list)
