"""Unit tests for the deterministic parts: the rules and checks that decide, so the model doesn't have to."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bidscout import agent, awards, workflow  # noqa: E402
from bidscout.schemas import Claim, CompanyProfile, TriageFacts  # noqa: E402

FACTS = dict(work_location="Bowie, MD", location_in_company_area="yes", set_aside_eligible="yes",
             work_matches_capabilities="yes", sole_source_to_other_firm=False, reasons=[])


def test_decide_investigates_a_clean_fit():
    d = agent.decide(TriageFacts(**FACTS))
    assert (d.decision, d.fit_score, d.disqualifiers) == ("investigate", 5, [])


def test_decide_skips_on_any_disqualifier():
    for change in ({"location_in_company_area": "no"}, {"set_aside_eligible": "no"},
                   {"work_matches_capabilities": "no"}, {"sole_source_to_other_firm": True}):
        d = agent.decide(TriageFacts(**{**FACTS, **change}))
        assert d.decision == "skip" and d.fit_score == 1 and len(d.disqualifiers) == 1, change


def test_rule_filter_reasons():
    profile = CompanyProfile(name="X", naics_codes=["561730"], certifications=["SDVOSBC"], states=["MD"],
                             capabilities="grounds", keywords_exclude=["snow"])
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    base = dict(notice_type="Solicitation", naics="561730", set_aside_code="", response_deadline="2026-12-30",
                pop_country="USA", pop_state="MD", title="Mowing", description="Grounds maintenance.")
    rows = [base,
            {**base, "naics": "541512"},                    # different industry
            {**base, "naics": "561790"},                    # same 4-digit group: passes
            {**base, "set_aside_code": "WOSB"},             # cert not held
            {**base, "set_aside_code": "SBA"},              # implied by SDVOSBC: passes
            {**base, "response_deadline": "2026-11-25"},    # too close
            {**base, "pop_state": "TX"},
            {**base, "pop_country": "KOR"},
            {**base, "title": "Snow removal"},
            {**base, "notice_type": "Award Notice"},
            {**base, "response_deadline": "", "posted_date": "2018-12-19 15:45:08"},  # no deadline, years old
            {**base, "response_deadline": "", "posted_date": "2026-11-20 09:00:00"}]  # no deadline, recent: passes
    got = workflow.rule_filter(pd.DataFrame(rows), profile, now=now)["filter_reason"].tolist()
    assert got == ["", "naics_mismatch", "", "set_aside_WOSB", "", "deadline_too_close", "outside_states",
                   "outside_us", "excluded_keyword", "not_open", "stale_no_deadline", ""]


def test_normalize_citation_fixes_format_not_source():
    assert [agent.normalize_citation(c) for c in ["C#3", "[c12]", "AWARD: 47Q", "company profile", "notice fields",
                                                  "RESEARCH NOTES"]] \
        == ["C3", "C12", "AWARD:47Q", "PROFILE", "NOTICE", "RESEARCH NOTES"]


def test_check_citations_accepts_only_retrieved_sources():
    inv = SimpleNamespace(chunks=[{"chunk_id": "C1"}], awards_seen={"47Q": {}})
    memo = SimpleNamespace(key_facts=[Claim(text="Due Dec 4", citations=["NOTICE"]), Claim(text="Scope", citations=["C1"])],
                           reasons=[Claim(text="Fit", citations=["PROFILE", "AWARD:47Q"])],
                           risks=[Claim(text="Made up", citations=["C9"]), Claim(text="Notes", citations=["RESEARCH NOTES"])],
                           competitor_view=[])
    assert [r["status"] for r in agent.check_citations(memo, inv)] == ["ok", "ok", "ok", "invalid_citation", "invalid_citation"]


def test_verify_requirements_rejects_invented_quote():
    chunks = [{"chunk_id": "C1", "text": "The contractor shall mow all lawns weekly between April and October."}]
    reqs = [{"quote": "shall mow all lawns weekly", "chunk_id": "C1"},
            {"quote": "The offeror shall juggle.", "chunk_id": "C1"},
            {"quote": "shall mow all lawns weekly", "chunk_id": "C9"}]  # real text, wrong chunk
    assert [r["verified"] for r in agent.verify_requirements(reqs, chunks)] == [True, False, False]


def test_summarize_awards():
    rows = [{"Recipient Name": n, "Award Amount": a} for n, a in
            [("A", 10_000), ("a ", 30_000), ("B", 20_000), ("C", 40_000)]]
    s = awards.summarize_awards(rows)
    assert s["n_awards"] == 4 and s["median_award"] == 25_000
    assert s["top_recipients"][0]["recipient"] == "A" and s["share_top_winner"] == 0.4
    assert awards.summarize_awards([])["median_award"] is None
