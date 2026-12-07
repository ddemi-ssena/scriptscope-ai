"""Reception-tier estimate for one screenplay (Feature 5)."""
from typing import Literal

from pydantic import BaseModel

# Tertiles of TMDB vote_average (audience rating), never box office.
Tier = Literal["low", "medium", "high"]


class ShapContribution(BaseModel):
    feature: str
    contribution: float  # signed push toward the predicted tier (raw margin units)


class ReceptionPrediction(BaseModel):
    tier: Tier
    probabilities: dict[str, float]
    shap_top_features: list[ShapContribution]
    caveats: list[str]
