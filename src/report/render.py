"""Render a CoverageReport as markdown (Feature 7)."""
from src.report.norms import LABELS, format_range, format_value
from src.schemas.coverage import CoverageReport, FeatureComparison

CURVES_PNG = "curves.png"
GRAPH_PNG = "graph.png"


def _percent(share: float) -> str:
    return f"{round(share * 100)}%"


def _skipped(report: CoverageReport, section: str) -> list[str]:
    return [f"_Not available: {report.skipped[section]}_"] if section in report.skipped else []


def _comparison_table(comparisons: list[FeatureComparison]) -> list[str]:
    lines = ["Percentile among films rated at or above the reception high-tier cut; "
             "the typical range is their middle half (25th-75th percentile).", "",
             "| Number | This script | Percentile | Typical range | Label |",
             "|---|---|---|---|---|"]
    lines += [f"| {LABELS[c.feature]} | {format_value(c.feature, c.value)} | {c.percentile:.0f} | "
              f"{format_range(c.feature, c.p25, c.p75)} | {c.label} |"
              for c in comparisons]
    return lines


def render_markdown(report: CoverageReport, charts: set[str]) -> str:
    """`charts` holds the chart file names written next to the report."""
    year = f" ({report.year})" if report.year else ""
    lines = [f"# Coverage: {report.title}{year}", ""]

    lines += ["## Overview", ""]
    source = f"dataset film {report.imdb_id}" if report.source == "dataset" else "plain-text file"
    lines.append(f"- Source: {source}")
    if report.genres:
        lines.append(f"- Genres: {', '.join(report.genres)}")
    lines += ["", report.structural_note, ""]

    lines += ["## Compared with highly rated films", ""]
    if report.comparisons:
        lines += _comparison_table(report.comparisons)
    elif "comparisons" not in report.skipped:
        lines.append("_Not available: this report was made before comparisons existed. Run it again._")
    lines += _skipped(report, "comparisons") + [""]

    p = report.pacing
    lines += ["## Pacing", "",
              f"- {p.scene_count} scenes, {p.total_words:,} words; median scene {p.median_scene_words:.0f} words",
              f"- Short scenes (under 50 words): {_percent(p.short_scene_share)}; "
              f"long scenes (over 500 words): {_percent(p.long_scene_share)}",
              "- Longest scenes:"]
    lines += [f"  - Scene {s.index}: {s.heading} ({s.words:,} words)" for s in p.longest]
    if CURVES_PNG in charts:
        lines += ["", f"![Emotion and pacing curves]({CURVES_PNG})"]
    lines.append("")

    lines += ["## Emotion", ""]
    if report.emotion:
        e = report.emotion
        lines.append(f"- Tagged scenes: {e.tagged} of {e.total}")
        if e.tagged:
            lines.append("- Emotions: " + ", ".join(f"{n} {c}" for n, c in e.emotions.items()))
            lines.append("- Narrative functions: " + ", ".join(f"{n} {c}" for n, c in e.narrative_functions.items()))
        if e.valence_thirds:
            lines.append("- Mean valence by third (beginning, middle, end): "
                         + ", ".join(f"{v:+.2f}" for v in e.valence_thirds))
    lines += _skipped(report, "emotion") + [""]
    if report.arc_comparisons:
        lines += ["### Emotion arc compared with highly rated films", ""]
        lines += _comparison_table(report.arc_comparisons) + [""]
    elif "arc" in report.skipped and "emotion" not in report.skipped:
        lines += ["### Emotion arc compared with highly rated films", ""] + _skipped(report, "arc") + [""]

    lines += ["## Characters", ""]
    if report.characters:
        m = report.characters.metrics
        lines.append(f"- {m.character_count} speaking characters, {m.edge_count} pairs, density {m.density:.2f}, "
                     f"{m.components} groups")
        lines += [f"- {c.name}: {c.speeches} speeches ({_percent(c.speech_share)}), {c.scenes} scenes"
                  for c in report.characters.top]
        if GRAPH_PNG in charts:
            lines += ["", f"![Character network]({GRAPH_PNG})"]
    lines += _skipped(report, "characters") + [""]

    lines += ["## Reception (secondary estimate)", ""]
    if report.reception:
        r = report.reception
        lines.append(f"- Tier: **{r.tier}** ("
                     + ", ".join(f"{t} {prob:.2f}" for t, prob in r.probabilities.items()) + ")")
        lines.append("- Top contributions: " + ", ".join(
            f"{s.feature} {s.contribution:+.3f}" for s in r.shap_top_features))
    lines += _skipped(report, "reception") + [""]

    lines += ["## Reference films", ""]
    lines += [f"{rank}. {f.title} ({f.year or '?'}) - rating {f.vote_average:.1f}, matched on {f.matched_on}, "
              f"distance {f.distance:.3f}" for rank, f in enumerate(report.reference_films, start=1)]
    lines += _skipped(report, "reference_films") + [""]

    if report.assessment is not None:
        lines += [f"## Assessment (written by local model `{report.assessment_model}`; "
                  "check it against the numbers above)", "", report.assessment, ""]
    else:
        lines += ["## Assessment", ""] + _skipped(report, "assessment") + [""]

    lines += ["## Caveats", ""]
    lines += [f"- {caveat}" for caveat in report.caveats] or ["- None."]
    return "\n".join(lines) + "\n"
