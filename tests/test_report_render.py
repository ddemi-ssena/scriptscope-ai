from src.report.render import CURVES_PNG, GRAPH_PNG, render_markdown
from src.schemas.character_graph import CharacterStats, FilmGraphMetrics
from src.schemas.coverage import (CharacterSummary, CoverageReport, EmotionSummary, FeatureComparison,
                                  PacingSummary, SceneLength)
from src.schemas.rag import ReferenceFilm
from src.schemas.reception import ReceptionPrediction, ShapContribution


def sample_report(**overrides) -> CoverageReport:
    fields = dict(
        report_id="tt1", title="Hunt", year=2001, genres=["Crime"], imdb_id="tt1", source="dataset",
        structural_note="3 scenes and about 650 words.",
        pacing=PacingSummary(scene_count=3, total_words=650, median_scene_words=40, short_scene_share=2 / 3,
                             long_scene_share=1 / 3,
                             longest=[SceneLength(index=2, heading="EXT. ROOF - NIGHT", words=600)]),
        emotion=EmotionSummary(tagged=3, total=3, emotions={"fear": 2, "joy": 1},
                               narrative_functions={"conflict": 3}, valence_thirds=[0.5, -0.25, -1.0]),
        characters=CharacterSummary(
            metrics=FilmGraphMetrics(character_count=2, edge_count=1, density=1.0, total_speeches=4,
                                     scenes_with_dialogue=2, components=1, top_character="ANNA",
                                     top_speech_share=0.75),
            top=[CharacterStats(name="ANNA", speeches=3, scenes=2, speech_share=0.75, degree=1,
                                weighted_degree=1, first_scene=1, last_scene=3)]),
        reception=ReceptionPrediction(tier="high", probabilities={"low": 0.2, "medium": 0.3, "high": 0.5},
                                      shap_top_features=[ShapContribution(feature="scene_count",
                                                                          contribution=0.12)],
                                      caveats=["Secondary estimate."]),
        reference_films=[ReferenceFilm(imdb_id="tt2", title="Stalk", year=2010, vote_average=7.9,
                                       matched_on="summary", distance=0.41, excerpt="a killer")],
        assessment="#### Strengths\nTight.", assessment_model="llama3.1:8b",
        skipped={}, caveats=["Secondary estimate."],
        comparisons=[FeatureComparison(feature="short_scene_share", value=0.444, percentile=65.2, p25=0.3,
                                       p75=0.52, label="typical"),
                     FeatureComparison(feature="graph_density", value=0.13, percentile=9.0, p25=0.2, p75=0.35,
                                       label="low")],
    )
    fields.update(overrides)
    return CoverageReport(**fields)


def test_sections_in_order_with_charts():
    markdown = render_markdown(sample_report(), {CURVES_PNG, GRAPH_PNG})
    headings = [line for line in markdown.splitlines() if line.startswith("## ")]
    assert [h.split(" (")[0] for h in headings] == [
        "## Overview", "## Compared with highly rated films", "## Pacing", "## Emotion", "## Characters", "## Reception",
        "## Reference films", "## Assessment", "## Caveats"]
    assert markdown.startswith("# Coverage: Hunt (2001)\n")
    assert f"![Emotion and pacing curves]({CURVES_PNG})" in markdown
    assert f"![Character network]({GRAPH_PNG})" in markdown
    assert "- Scene 2: EXT. ROOF - NIGHT (600 words)" in markdown
    assert "1. Stalk (2010) - rating 7.9, matched on summary, distance 0.410" in markdown
    assert "- Mean valence by third (beginning, middle, end): +0.50, -0.25, -1.00" in markdown


def test_assessment_heading_names_the_model():
    markdown = render_markdown(sample_report(), set())
    assert ("## Assessment (written by local model `llama3.1:8b`; check it against the numbers above)"
            in markdown)
    assert "#### Strengths\nTight." in markdown


def test_skipped_sections_show_their_reason():
    report = sample_report(
        characters=None, reception=None, reference_films=[], assessment=None, assessment_model=None,
        skipped={"characters": "plain-text scripts have no character cues.",
                 "reception": "no model. Run `python -m src.reception.baseline train`.",
                 "reference_films": "no store. Run `python -m src.rag.store build`.",
                 "assessment": "skipped with --no-llm."})
    markdown = render_markdown(report, {CURVES_PNG})
    assert "## Assessment\n\n_Not available: skipped with --no-llm._" in markdown
    assert "## Characters\n\n_Not available: plain-text scripts have no character cues._" in markdown
    assert "_Not available: no store. Run `python -m src.rag.store build`._" in markdown
    assert "Character network" not in markdown


def test_file_source_and_no_year():
    markdown = render_markdown(sample_report(source="file", imdb_id=None, year=None, genres=[]), set())
    assert markdown.startswith("# Coverage: Hunt\n") and "- Source: plain-text file" in markdown


def test_comparison_table_or_its_skip_reason():
    markdown = render_markdown(sample_report(), set())
    assert "| Number | This script | Percentile | Typical range | Label |" in markdown
    assert "| short scenes (under 50 words) | 44% | 65 | 30%-52% | typical |" in markdown
    assert "| character network density | 0.13 | 9 | 0.20-0.35 | low |" in markdown
    skipped = render_markdown(sample_report(comparisons=[], skipped={"comparisons": "no reference values."}), set())
    assert "## Compared with highly rated films\n\n_Not available: no reference values._" in skipped
    assert "| Number |" not in skipped
    old = render_markdown(sample_report(comparisons=[]), set())
    assert "_Not available: this report was made before comparisons existed. Run it again._" in old
