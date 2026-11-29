"""Offline integration test: the whole workflow and the app, with the model replaced by a scripted stub
(no Ollama, no API key, no internet: USAspending lookups are stubbed too).

    python -m pytest tests -q        (or: python tests/test_offline.py)

Checks the wiring (tool loop, guardrails, outputs, run.json, every app tab), not answer quality.
Answer quality is measured with real model calls in eval/.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bidscout import agent, awards, config, llm, workflow  # noqa: E402
from bidscout.schemas import Claim, MemoDecision, MemoEvidence, Requirement, RequirementList, TriageFacts  # noqa: E402

def stub_tool_loop(system, user, tools, execute, *, budget, model, ledger, step, notice_id=None):
    """Scripted agent: read the notice, search awards, then write notes."""
    ledger.add(step, notice_id, model, 1000, 200, 0.01)
    execute("read_notice", {"start": 1, "count": 8})
    execute("award_history", {"naics": "", "same_agency": True, "keywords": []})
    ledger.add(step, notice_id, model, 1000, 200, 0.01)
    return "- Scope per C1."


def stub_parse(output_model, system, user, *, model, ledger, step, notice_id=None, max_tokens=16000):
    ledger.add(step, notice_id, model, 1000, 200, 0.01)
    if output_model is TriageFacts:
        return TriageFacts(work_location="unknown", location_in_company_area="unknown", set_aside_eligible="yes",
                           work_matches_capabilities="yes", sole_source_to_other_firm=False, reasons=["stub"])
    if output_model is RequirementList:
        first = user.split("] ", 1)[1][:60] if "] " in user else "x"
        return RequirementList(requirements=[
            Requirement(req_id="R1", quote=first, chunk_id="C1", category="technical", proposal_section="Technical", mandatory=True),
            Requirement(req_id="R2", quote="The offeror shall juggle.", chunk_id="C1", category="other", proposal_section="?", mandatory=True)])
    if output_model is MemoDecision:
        return MemoDecision(recommendation="needs_human_review", confidence="low", fit_score=3)
    if output_model is MemoEvidence:
        return MemoEvidence(summary="Stub memo.",
                       key_facts=[Claim(text="Scope", citations=["C1"])], reasons=[Claim(text="Fit", citations=["C404"])],
                       risks=[Claim(text="Uncited risk", citations=[])], competitor_view=[],
                       questions_for_contracting_officer=["Is there an incumbent?"], missing_information=["attachments"])
    raise AssertionError(output_model)


def test_workflow_and_app(tmp_path=None):
    orig = llm.parse, llm.run_tool_loop, llm.status, awards.search_awards, awards.toptier_agency_name
    llm.parse, llm.run_tool_loop, llm.status = stub_parse, stub_tool_loop, lambda: (True, "stub")
    awards.search_awards, awards.toptier_agency_name = lambda **kw: [], lambda cgac: None
    try:
        run_dir = workflow.run(config.PROFILES_DIR / "custom_lawn_service.json", top_n=2, log=lambda *a: None)
    finally:
        llm.parse, llm.run_tool_loop, llm.status, awards.search_awards, awards.toptier_agency_name = orig
    try:
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        res = [r for r in run["results"] if r.get("memo")]
        assert res, run["results"][0].get("traceback")
        r = res[0]
        assert [t["tool"] for t in r["tool_trace"]] == ["read_notice", "award_history"]
        statuses = {c["status"] for c in r["citations"]}
        assert {"invalid_citation", "uncited"} <= statuses  # C404 never exists; [] is uncited
        assert ("ok" in statuses) == bool(r["chunks"])     # C1 is valid only if the notice has text
        if r["chunks"]:
            assert [q["verified"] for q in r["requirements"]][-1] is False  # the invented "juggle" requirement
        assert any("citation check" in e for e in r["escalations"])
        for f in ("deadlines.ics", "digest_draft.eml", "llm_calls.jsonl", "triage.csv", "filter_log.csv"):
            assert (run_dir / f).exists(), f
        assert (run_dir / f"compliance_{r['notice']['notice_id']}.xlsx").exists()

        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(Path(config.ROOT) / "app.py"), default_timeout=120).run()
        assert not at.exception, [e.value for e in at.exception]
        assert len(at.tabs) == 5
        print("OK:", run_dir.name, "| app tabs:", [t.label for t in at.tabs])
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


if __name__ == "__main__":
    test_workflow_and_app()
