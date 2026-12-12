"""Written assessment of a coverage report by a local Ollama model (Feature 7).

The model sees only computed numbers, never scene text, the title or the plot
summary, so it judges a dataset film the way it would an unseen draft. Its
answer is untrusted prose: it goes into the markdown file only, with headings
demoted so it can't break the report's structure.
"""
import re

from src.analysis.scene_tagger import Generate
from src.llm import ollama
from src.llm.ollama import OLLAMA_MODEL
from src.report.norms import LABELS, format_range, format_value
from src.schemas.coverage import CoverageReport, FeatureComparison

INSTRUCTIONS = """You are a script consultant writing screenplay coverage from numbers only.
Below are facts computed from one screenplay by analysis tools. You have not read the script.
Write three short sections titled Strengths, Concerns and Suggestions, at most 300 words in total, as bullet points.
Every bullet must cite at least one fact from the list with its number, for example "44% of scenes are short".
Only make claims those facts support. Do not judge plot, twists, themes, dialogue quality or how well
characters are developed: the facts cannot show these. Do not use anything you may know about this film.
Numbers marked low, typical or high are compared with highly rated films. Call a number high or low
only when its label says so, and a typical value is not a weakness. A single lead with a large share
of speeches is normal for many genres.
The reception tier is a weak secondary estimate; mention it at most once and never as a verdict.
Answer in plain markdown."""


def _percent(share: float) -> str:
    return f"{round(share * 100)}%"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def comparison_line(c: FeatureComparison) -> str:
    """For example "short scenes (under 50 words) 44% (65th percentile; typical 30%-52%; typical)"."""
    return (f"{LABELS[c.feature]} {format_value(c.feature, c.value)} ({_ordinal(round(c.percentile))} "
            f"percentile; typical {format_range(c.feature, c.p25, c.p75)}; {c.label})")


def facts_text(report: CoverageReport) -> str:
    """The computed facts as compact lines for the prompt; no title, summary or scene text."""
    lines = []
    if report.genres:
        lines.append("Genres: " + ", ".join(report.genres))
    lines.append(f"Structure: {report.structural_note}")
    if report.comparisons:
        lines.append("Compared with highly rated films (percentile among them; typical = their middle half):")
        lines += [f"- {comparison_line(c)}" for c in report.comparisons]
    p = report.pacing
    lines.append(f"Pacing: {p.scene_count} scenes, {p.total_words} words, median scene {p.median_scene_words:.0f} "
                 f"words, {_percent(p.short_scene_share)} short, {_percent(p.long_scene_share)} long; longest: "
                 + "; ".join(f"scene {s.index} {s.heading} ({s.words} words)" for s in p.longest))
    if report.emotion and report.emotion.tagged:
        e = report.emotion
        partial = e.tagged * 2 < e.total
        scope = (f"a sample of only {e.tagged} of {e.total} scenes; the rest are not analysed yet, which says "
                 "nothing about the script" if partial else f"{e.tagged} of {e.total} scenes")
        lines.append(f"Emotion tags ({scope}): "
                     + ", ".join(f"{name} {count}" for name, count in e.emotions.items()))
        lines.append("Narrative functions in those scenes: "
                     + ", ".join(f"{n} {c}" for n, c in e.narrative_functions.items()))
        if e.valence_thirds and not partial:  # thirds of a small sample would read as the film's arc
            lines.append("Mean valence (-1 negative to +1 positive) by third: "
                         + ", ".join(f"{v:+.2f}" for v in e.valence_thirds))
    if report.arc_comparisons:
        lines.append("Emotion arc compared with highly rated films (from the scene tags; valence -1 negative "
                     "to +1 positive):")
        lines += [f"- {comparison_line(c)}" for c in report.arc_comparisons]
    if report.characters:
        m = report.characters.metrics
        lines.append(f"Characters: {m.character_count} speaking, network density {m.density:.2f} "
                     "(0 = no pair of characters shares a scene, 1 = every pair does), "
                     f"{m.components} groups; top: "
                     + ", ".join(f"{c.name} ({_percent(c.speech_share)} of speeches, {c.scenes} scenes)"
                                 for c in report.characters.top))
    if report.reception:
        r = report.reception
        lines.append(f"Reception tier estimate (audience-rating tertile, weak model): {r.tier}; probabilities "
                     + ", ".join(f"{tier} {p:.2f}" for tier, p in r.probabilities.items()))
    if report.reference_films:
        lines.append("Similar successful films: " + "; ".join(
            f"{f.title} ({f.year or '?'}, matched on {f.matched_on})" for f in report.reference_films))
    for section, reason in report.skipped.items():
        lines.append(f"Not available - {section}: {reason}")
    return "\n".join(lines)


def build_prompt(report: CoverageReport) -> str:
    return f"{INSTRUCTIONS}\n\nFACTS:\n{facts_text(report)}\n"


def clean_assessment(text: str) -> str:
    """Strip the answer and demote its headings to level 4; an empty answer is an error."""
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("The local model returned an empty assessment.")
    return re.sub(r"(?m)^#{1,6}\s+", "#### ", cleaned)


def make_ollama_generate(model: str = OLLAMA_MODEL) -> Generate:
    """A `generate` function backed by the local Ollama server."""
    return ollama.make_ollama_generate(model, alternative=", or use --no-llm")
