import urllib.error

import pytest

from src.llm import ollama
from src.report import assessment
from src.report.assessment import build_prompt, clean_assessment, make_ollama_generate
from tests.test_report_render import sample_report


def test_prompt_carries_facts_and_instructions():
    prompt = build_prompt(sample_report(skipped={"reception": "no model."}))
    assert "Every bullet must cite at least one fact" in prompt
    assert "Do not use anything you may know about this film" in prompt
    assert "Hunt" not in prompt and "2001" not in prompt  # no title or year to recognize
    assert "Genres: Crime" in prompt
    assert "Pacing: 3 scenes, 650 words" in prompt and "scene 2 EXT. ROOF - NIGHT (600 words)" in prompt
    assert "ANNA (75% of speeches, 2 scenes)" in prompt
    assert "network density 1.00 (0 = no pair of characters shares a scene, 1 = every pair does)" in prompt
    assert "Mean valence (-1 negative to +1 positive) by third: +0.50, -0.25, -1.00" in prompt
    assert ("Reception tier estimate (audience-rating tertile, weak model): high; "
            "probabilities low 0.20, medium 0.30, high 0.50") in prompt
    assert "Stalk (2010, matched on summary)" in prompt
    assert "Not available - reception: no model." in prompt
    assert "a killer" not in prompt  # reference excerpts are document text, not facts


def test_partial_tags_are_labelled_and_hide_valence_thirds():
    report = sample_report()
    report.emotion.total = 282
    report.emotion.tagged = 5
    prompt = build_prompt(report)
    assert ("Emotion tags (a sample of only 5 of 282 scenes; the rest are not analysed yet, "
            "which says nothing about the script)") in prompt
    assert "Mean valence" not in prompt


def test_clean_assessment_demotes_headings_and_rejects_empty():
    assert clean_assessment("\n# Strengths\n## Concerns\ntext ##\n") == "#### Strengths\n#### Concerns\ntext ##"
    with pytest.raises(ValueError, match="empty"):
        clean_assessment("  \n")


def test_assessment_errors_point_to_no_llm(monkeypatch):
    def refuse(request, timeout):
        raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))

    monkeypatch.setattr(ollama.urllib.request, "urlopen", refuse)
    with pytest.raises(RuntimeError, match="Ollama isn't running at http://localhost:11434/api/generate. "
                                           "Start it, or use --no-llm."):
        make_ollama_generate()("x")


def test_prompt_compares_numbers_with_highly_rated_films():
    prompt = build_prompt(sample_report())
    assert "Call a number high or low\nonly when its label says so, and a typical value is not a weakness." in prompt
    assert "A single lead with a large share\nof speeches is normal for many genres." in prompt
    assert "- short scenes (under 50 words) 44% (65th percentile; typical 30%-52%; typical)" in prompt
    assert "- character network density 0.13 (9th percentile; typical 0.20-0.35; low)" in prompt
    assert "Hunt" not in prompt and "2001" not in prompt


def test_ordinals():
    assert [assessment._ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 100)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "100th"]
