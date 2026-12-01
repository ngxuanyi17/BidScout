"""The fixed weekly workflow: monitor -> filter -> rank -> triage -> investigate -> brief -> act -> escalate."""
from __future__ import annotations

import json
import traceback
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import agent, config, llm, outputs, retrieval, sam
from .schemas import CompanyProfile

# Set-aside code on the notice -> certification the firm must hold (codes as used in SAM.gov's bulk file)
SET_ASIDE_REQUIRES = {
    "SBA": "SBA", "SBP": "SBA", "8A": "8A", "8AN": "8A", "HZC": "HZC", "HZS": "HZC",
    "SDVOSBC": "SDVOSBC", "SDVOSBS": "SDVOSBC", "WOSB": "WOSB", "WOSBSS": "WOSB",
    "EDWOSB": "EDWOSB", "EDWOSBSS": "EDWOSB", "VSA": "VSA", "VSS": "VSA", "ISBEE": "ISBEE",
    "IEE": "ISBEE", "BICIV": "BICIV",
}
# Holding a narrower certification also satisfies broader small-business set-asides.
STUB_CHARS, STUB_WEIGHT = 300, 0.5  # description shorter than this counts as a stub
IMPLIED = {"8A": {"SBA"}, "HZC": {"SBA"}, "SDVOSBC": {"SBA", "VSA"}, "WOSB": {"SBA"}, "EDWOSB": {"SBA", "WOSB"},
           "VSA": {"SBA"}}


def load_profile(path: str | Path) -> CompanyProfile:
    return CompanyProfile.model_validate_json(Path(path).read_text(encoding="utf-8"))


def eligible_certs(profile: CompanyProfile) -> set[str]:
    certs = {c.upper() for c in profile.certifications}
    for c in list(certs):
        certs |= IMPLIED.get(c, set())
    return certs


def rule_filter(notices: pd.DataFrame, profile: CompanyProfile, now: datetime | None = None) -> pd.DataFrame:
    """Cheap deterministic screen. Every dropped notice keeps a reason (auditable, and evaluated for recall)."""
    now = now or sam.today()
    certs = eligible_certs(profile)
    naics6 = set(profile.naics_codes)
    naics4 = {n[:4] for n in profile.naics_codes}
    reasons = []
    for _, n in notices.iterrows():
        why = []
        if n.get("notice_type") and n["notice_type"] not in sam.OPEN_LATEST_TYPES:
            why.append("not_open")  # e.g. latest version is an Award Notice: the contract is already awarded
        if n["naics"] not in naics6 and n["naics"][:4] not in naics4:
            why.append("naics_mismatch")
        code = (n.get("set_aside_code") or "").upper().strip()
        need = SET_ASIDE_REQUIRES.get(code)
        if need and need not in certs:
            why.append(f"set_aside_{code}")
        d = sam.days_to_deadline(n.get("response_deadline", ""), now)
        if d is not None and d < config.MIN_DAYS_TO_DEADLINE:
            why.append("deadline_too_close")
        if d is None:  # e.g. a 2018 presolicitation still flagged active in SAM.gov's file
            posted = sam.parse_deadline(str(n.get("posted_date") or ""))
            if posted and (now - posted).days > config.MAX_AGE_NO_DEADLINE_DAYS:
                why.append("stale_no_deadline")
        country = (n.get("pop_country") or "").upper()
        if country and country not in ("USA", "US", "UNITED STATES"):
            why.append("outside_us")
        elif profile.states and n.get("pop_state") and n["pop_state"] not in profile.states:
            why.append("outside_states")
        text = f"{n['title']} {n['description'][:3000]}".lower()
        if any(k.lower() in text for k in profile.keywords_exclude):
            why.append("excluded_keyword")
        reasons.append(";".join(why))
    out = notices.copy()
    out["filter_reason"] = reasons
    out["passed_filter"] = out["filter_reason"] == ""
    return out


def escalations_for(notice: dict, memo, citation_rows: list[dict], reqs: list[dict],
                    inferred_location: str = "") -> list[str]:
    """Rules for handing a decision back to a human. Deliberately conservative."""
    esc = []
    if not notice.get("pop_state"):
        # The data has no place of performance, so triage's location came from the model's world knowledge,
        # which can be confidently wrong (failure log #16).
        esc.append(f"Place of performance is blank in the data; the model inferred '{inferred_location or 'unknown'}': "
                   "confirm the location on SAM.gov")
    d = sam.days_to_deadline(notice.get("response_deadline", ""))
    if d is not None and d < config.URGENT_DAYS:
        esc.append(f"Deadline in {d:.0f} days")
    elif d is None:
        esc.append("No response deadline in the data: confirm it on SAM.gov (missing does not mean none)")
    if len(notice.get("description", "")) < STUB_CHARS and not sam.has_attachments(notice["notice_id"]):
        esc.append("Notice text is only a stub (e.g. 'see attached'): the memo rests on the title and metadata")
    elif notice["base_type"] in ("Solicitation", "Combined Synopsis/Solicitation") and not sam.has_attachments(notice["notice_id"]):
        esc.append("Solicitation attachments not reviewed: requirements list may be incomplete")
    if memo.recommendation == "needs_human_review" or memo.confidence == "low":
        esc.append(f"Agent is unsure ({memo.recommendation}, confidence {memo.confidence})")
    if int(notice.get("n_versions") or 1) > 1:
        esc.append(f"Notice was posted/amended {notice['n_versions']} times: confirm scope and deadline on the latest version")
    bad = [r for r in citation_rows if r["status"] != "ok"]
    if bad:
        esc.append(f"{len(bad)} memo statements failed the citation check")
    unv = [r for r in reqs if not r["verified"]]
    if unv:
        esc.append(f"{len(unv)} requirements could not be matched to the source text")
    return esc


def run(profile_path: str | Path, notice_ids: list[str] | None = None, top_n: int = config.INVESTIGATE_TOP_N,
        log=print) -> Path:
    """Run the full workflow. Pass notice_ids to skip discovery and investigate specific notices (used by eval)."""
    profile = load_profile(profile_path)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = config.RUNS_DIR / f"{stamp}_{Path(profile_path).stem}"
    run_dir.mkdir(parents=True)
    ledger = llm.Ledger(path=run_dir / "llm_calls.jsonl")
    notices = sam.load_notices()
    summary: dict = {"profile": profile.model_dump(), "profile_file": str(profile_path), "started": stamp,
                     "n_notices": len(notices)}

    # 1-3. monitor, filter, rank (no model calls)
    if notice_ids:
        shortlist = notices[notices["notice_id"].isin(notice_ids)].copy()
        shortlist["similarity"] = retrieval.rank_notices_for_profile(shortlist, profile.capabilities)
        summary["mode"] = "fixed_notices"
    else:
        filt = rule_filter(notices, profile)
        passed = filt[filt["passed_filter"]].copy()
        passed["similarity"] = retrieval.rank_notices_for_profile(passed, profile.capabilities + " " + " ".join(profile.past_performance))
        # Stub notices (no real text) score deceptively high on title overlap but give the agent nothing to read
        # or cite; down-weight them so investigation slots go to notices it can actually analyze.
        passed["similarity"] *= passed["description"].str.len().ge(STUB_CHARS).map({True: 1.0, False: STUB_WEIGHT})
        # Same title + agency under different solicitation numbers (e.g. one contract split by region)
        # would otherwise take several of the few model slots; keep the most similar one.
        passed["_title_key"] = passed["title"].str.upper().str.replace(r"\W+", " ", regex=True).str.strip() + "|" + passed["department"]
        shortlist = (passed.sort_values("similarity", ascending=False).drop_duplicates("_title_key")
                     .drop(columns="_title_key").head(config.TRIAGE_SHORTLIST))
        summary["mode"] = "discovery"
        summary["filter_counts"] = filt["filter_reason"].replace("", "passed").str.split(";").explode().value_counts().to_dict()
        filt[["notice_id", "title", "naics", "set_aside_code", "response_deadline", "filter_reason"]].to_csv(
            run_dir / "filter_log.csv", index=False)
    log(f"{len(notices)} notices -> {len(shortlist)} shortlisted for triage")

    # 4. triage (cheap model, one call per notice)
    triaged = []
    for _, n in shortlist.iterrows():
        n = n.to_dict()
        try:
            t = agent.triage(n, profile, ledger)
            triaged.append({"notice_id": n["notice_id"], "title": n["title"], "similarity": n["similarity"], **t.model_dump()})
        except Exception as e:
            triaged.append({"notice_id": n["notice_id"], "title": n["title"], "similarity": n["similarity"],
                            "decision": "error", "fit_score": 0, "reasons": [str(e)], "disqualifiers": []})
        log(f"triage {triaged[-1]['decision']:<11} {triaged[-1]['fit_score']} {n['title'][:70]}")
    pd.DataFrame(triaged).to_csv(run_dir / "triage.csv", index=False)
    if notice_ids:  # evaluation mode: investigate every requested notice, whatever triage said
        chosen = [t for t in triaged if t["decision"] != "error"]
    else:
        chosen = sorted([t for t in triaged if t["decision"] == "investigate"],
                        key=lambda t: (t["fit_score"], t["similarity"]), reverse=True)[:top_n]

    # 5-7. investigate, brief, extract, act
    results = []
    for t in chosen:
        n = sam.get_notice(t["notice_id"], notices)
        rec: dict = {"notice": n, "triage": t}
        try:
            inv = agent.Investigation(n, profile)
            notes = agent.investigate(inv, ledger)
            memo = agent.write_memo(inv, notes, ledger)
            cites = agent.check_citations(memo, inv)
            reqs = agent.extract_requirements(inv, ledger)
            esc = escalations_for(n, memo, cites, reqs, t.get("work_location", ""))
            nid = n["notice_id"]
            (run_dir / f"memo_{nid}.md").write_text(outputs.memo_markdown(n, memo, cites, esc), encoding="utf-8")
            outputs.compliance_matrix_xlsx(reqs, run_dir / f"compliance_{nid}.xlsx")
            rec.update(notes=notes, memo=memo.model_dump(), citations=cites, requirements=reqs, escalations=esc,
                       tool_trace=inv.trace, chunks=inv.chunks,
                       awards=list(inv.awards_seen.values())[:40])
            log(f"memo {memo.recommendation:<19} {n['title'][:70]}")
        except Exception as e:
            rec.update(error=f"{type(e).__name__}: {e}", traceback=traceback.format_exc(), escalations=["Pipeline error"])
            log(f"ERROR {n['title'][:60]}: {e}")
        results.append(rec)

    outputs.deadline_ics([r["notice"] for r in results], run_dir / "deadlines.ics")
    summary["digest"] = outputs.digest_email(profile.name, results, ledger.total_cost, run_dir / "digest_draft.eml")
    summary.update(n_shortlisted=len(shortlist), n_investigated=len(results), cost_usd=ledger.total_cost,
                   model_seconds=round(ledger.total_seconds, 1), backend=config.BACKEND, model=config.CHEAP_MODEL,
                   api_equiv_usd=round(sum(r['api_equiv_usd'] for r in ledger.rows), 4),
                   finished=datetime.now().strftime("%Y%m%d-%H%M%S"))
    (run_dir / "run.json").write_text(json.dumps({"summary": summary, "triage": triaged, "results": results},
                                                 default=str, indent=1), encoding="utf-8")
    log(f"done: {run_dir}  model time {ledger.total_seconds/60:.1f} min, cost ${ledger.total_cost:.4f}")
    return run_dir
