"""The model-driven steps: triage, investigation (tool-using agent), memo, compliance matrix.

Design choice: the *order* of steps is fixed in workflow.py; the model only makes
decisions inside a step (which award searches are comparable, what to read, what
to ask the contracting officer). This keeps behavior bounded and debuggable.
"""
from __future__ import annotations

import json
import re

from rapidfuzz import fuzz

from . import awards, config, llm, retrieval, sam
from .schemas import (BidMemo, CompanyProfile, MemoDecision, MemoEvidence, RequirementList, TriageDecision,
                      TriageFacts)

# Structured notice fields: shown to the agent and the memo writer, and citable as NOTICE (failure log #19)
NOTICE_FIELDS = ("title", "solicitation_number", "notice_type", "posted_date", "department", "office", "naics", "psc",
                 "set_aside", "response_deadline", "pop_city", "pop_state", "link")


def notice_fields(notice: dict) -> dict:
    return {k: notice.get(k) for k in NOTICE_FIELDS}


# ---------------------------------------------------------------- triage

TRIAGE_SYSTEM = """You screen U.S. federal contract notices for a small business. Answer each field factually
from the notice text and the company profile only.
- work_location: the structured place-of-performance field is often blank, so read the title and text
  (facility, base or city names) and use what you know about where that place is.
- The NAICS code on a notice is sometimes wrong: judge the actual work described, not the code.
- If the notice text is empty or too vague, answer "unknown" rather than guessing."""


def triage(notice: dict, profile: CompanyProfile, ledger: llm.Ledger) -> TriageDecision:
    user = (
        f"COMPANY PROFILE\n{profile.model_dump_json(indent=1)}\n\n"
        f"NOTICE\nTitle: {notice['title']}\nType: {notice['notice_type']}\nAgency: {notice['department']} / {notice['office']}\n"
        f"NAICS: {notice['naics']}  Set-aside: {notice['set_aside'] or 'none'}\n"
        f"Place of performance: {notice['pop_city']} {notice['pop_state']}\nDeadline: {notice['response_deadline']}\n"
        f"Description (first {config.TRIAGE_DESC_CHARS} chars):\n{notice['description'][:config.TRIAGE_DESC_CHARS] or '(empty)'}"
    )
    facts = llm.parse(TriageFacts, TRIAGE_SYSTEM, user, model=config.TRIAGE_MODEL,
                      ledger=ledger, step="triage", notice_id=notice["notice_id"], max_tokens=600)
    return decide(facts)


def decide(f: TriageFacts) -> TriageDecision:
    """Explicit, auditable decision rules over the model's factual answers."""
    disq = []
    if f.location_in_company_area == "no":
        disq.append(f"work location outside company area ({f.work_location})")
    if f.set_aside_eligible == "no":
        disq.append("company lacks the required set-aside certification")
    if f.work_matches_capabilities == "no":
        disq.append("work does not match company capabilities")
    if f.sole_source_to_other_firm:
        disq.append("sole source to another firm")
    score = {"yes": 4, "partly": 3, "unknown": 3, "no": 1}[f.work_matches_capabilities]
    score += 1 if f.location_in_company_area == "yes" else 0
    score = 1 if disq else min(score, 5)
    decision = "skip" if disq or score <= 2 else "investigate"
    return TriageDecision(**f.model_dump(), fit_score=score, disqualifiers=disq, decision=decision)


# ---------------------------------------------------------------- investigation agent

INVESTIGATE_SYSTEM = """You are a federal capture analyst preparing a bid/no-bid recommendation for a small business.
Work like an analyst: read the notice, look up comparable past awards, identify the likely incumbent or
strongest competitors and the typical award size, and note anything that blocks or weakens a bid.

Rules:
- Use the tools. Every factual statement in your notes must cite a chunk id exactly as shown (C1, C2, ...)
  or an award id exactly as shown (AWARD:<Award ID>).
- If something cannot be verified from the tools (for example the attachments were not available), say so explicitly.
- You have a budget of {budget} tool calls. Stop when you have enough; do not repeat searches.
- Finish with terse research notes, at most 12 bullets, covering: scope, eligibility, deadlines, evaluation
  factors, competitive landscape, price range, risks, open questions for the contracting officer."""

READ_PAGE = 8  # chunks per read_notice call; keeps each step inside a small model's context

TOOLS = [
    {
        "name": "read_notice",
        "description": "Return notice metadata and a page of its citable text chunks (ids C1, C2, ...). Call with start=1 first.",
        "input_schema": {"type": "object", "properties": {
            "start": {"type": "integer", "description": "first chunk number to return (1-based)"},
            "count": {"type": "integer", "description": "number of chunks to return (max 8)"}},
            "required": ["start", "count"], "additionalProperties": False},
    },
    {
        "name": "search_notice",
        "description": "Keyword search within this notice's chunks (description plus any attachments). Returns top matching chunks.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}},
                         "required": ["query"], "additionalProperties": False},
    },
    {
        "name": "award_history",
        "description": ("Search USAspending.gov for past federal contract awards. Use same_agency=true to restrict to the "
                        "notice's agency. keywords narrow to award descriptions containing those words (useful to find "
                        "an incumbent). Returns a summary of the 100 most recent matching awards plus the latest ones."),
        "input_schema": {"type": "object", "properties": {
            "naics": {"type": "string", "description": "6-digit NAICS code, or empty string for any"},
            "same_agency": {"type": "boolean"},
            "keywords": {"type": "array", "items": {"type": "string"}}},
            "required": ["naics", "same_agency", "keywords"], "additionalProperties": False},
    },
    {
        "name": "company_profile",
        "description": "Return the company's profile: NAICS codes, certifications, capabilities, past performance.",
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
]


class Investigation:
    """State for one notice: the agent's tool calls, what it read, the awards it saw."""

    def __init__(self, notice: dict, profile: CompanyProfile):
        self.notice, self.profile = notice, profile
        self.chunks = sam.notice_chunks(notice)
        self.agency = awards.toptier_agency_name(notice.get("cgac", ""))
        self.awards_seen: dict[str, dict] = {}
        self.trace: list[dict] = []

    # each tool returns a JSON string
    def read_notice(self, start: int, count: int) -> str:
        start, count = max(1, int(start)), min(max(1, int(count)), READ_PAGE)
        meta = notice_fields(self.notice)
        meta["usaspending_agency_name"] = self.agency
        meta["total_chunks"] = len(self.chunks)
        meta["attachments_available"] = sam.has_attachments(self.notice["notice_id"])
        return json.dumps({"notice": meta, "chunks": self.chunks[start - 1:start - 1 + count]})

    def search_notice(self, query: str) -> str:
        return json.dumps(retrieval.search_chunks(self.chunks, query, k=5))

    def award_history(self, naics: str, same_agency: bool, keywords: list[str]) -> str:
        rows = awards.search_awards(naics=naics or None, agency=self.agency if same_agency else None,
                                    keywords=keywords or None)
        for r in rows:
            self.awards_seen[str(r["Award ID"])] = r
        top = [{"award_id": f"AWARD:{r['Award ID']}", "recipient": r["Recipient Name"], "amount": r["Award Amount"],
                "agency": r["Awarding Sub Agency"], "start": r["Start Date"], "end": r["End Date"],
                "description": (r.get("Description") or "")[:200]} for r in rows[:10]]
        return json.dumps({"filters": {"naics": naics, "agency": self.agency if same_agency else "any",
                                        "keywords": keywords},
                           "summary": awards.summarize_awards(rows), "most_recent_awards": top}, default=str)

    def company_profile(self) -> str:
        return self.profile.model_dump_json()

    def call(self, name: str, args: dict) -> tuple[str, bool]:
        if name not in {t["name"] for t in TOOLS}:
            return f"Tool error: unknown tool {name!r}", True
        try:
            return getattr(self, name)(**args), False
        except Exception as e:  # tool failures go back to the model as errors, never crash the run
            return f"Tool error: {type(e).__name__}: {e}", True


def investigate(inv: Investigation, ledger: llm.Ledger) -> str:
    """The agent loop: the model chooses which tools to call (within a hard budget), then writes research notes."""
    nid = inv.notice["notice_id"]

    def execute(name: str, args: dict) -> tuple[str, bool]:
        out, is_err = inv.call(name, args)
        inv.trace.append({"tool": name, "input": args, "error": is_err, "chars": len(out)})
        return out, is_err

    user = (f"Investigate notice {nid}: \"{inv.notice['title']}\". "
            f"Start with read_notice(start=1, count={READ_PAGE}), then look up award history.")
    notes = llm.run_tool_loop(INVESTIGATE_SYSTEM.format(budget=config.AGENT_MAX_TOOL_CALLS), user, TOOLS, execute,
                              budget=config.AGENT_MAX_TOOL_CALLS, model=config.INVESTIGATE_MODEL,
                              ledger=ledger, step="investigate", notice_id=nid)
    if not inv.trace:
        # Small local models sometimes answer without using any tool. Record it (a failure mode to report)
        # and make sure the memo writer still sees the notice and award evidence.
        inv.trace.append({"tool": "(none: model skipped tools; evidence gathered by workflow)", "input": {},
                          "error": True, "chars": 0})
        inv.award_history(inv.notice.get("naics", ""), True, [])
    return notes


# ---------------------------------------------------------------- memo

MEMO_SYSTEM = """You write the evidence section of a bid/no-bid memo for the owner of a small federal contractor.
Use ONLY the research notes, notice chunks and awards provided. Cite chunk ids exactly as shown (C1, C2, ...) or award ids exactly as shown (AWARD:<id>)
for every key fact, reason, risk and competitor statement. Cite PROFILE for facts about the company itself.
Cite NOTICE for facts from the notice fields (deadline, set-aside, NAICS, agency, notice type, place of performance, posted date).
Cite a chunk or award only if its text states the claim. Never invent a citation; your research notes are not a source.
What you could not find or verify (no attachments, no incumbent found) goes in missing_information, not in a claim:
an absence cannot be cited.
Include eligibility and location problems among the reasons and risks.
Write plainly and briefly for a busy business owner. A notice with no text cannot be cited: say so instead. A missing deadline means unknown, not 'no deadline'."""


DECIDE_SYSTEM = """You make the bid/no-bid call for a small federal contractor from a memo's written evidence.
bid: clear fit, eligible, evidence is solid. no_bid: a blocker or poor fit. needs_human_review: evidence is thin
or uncited, key information (attachments, deadline, location) is missing, or the call is close.
A Sources Sought or Presolicitation notice is not a bid yet: answering it with a capability statement is how a small
firm gets on the buyer's radar and can steer the work toward a small-business set-aside. If the work fits,
recommend bid (meaning: respond), not no_bid."""


def write_memo(inv: Investigation, notes: str, ledger: llm.Ledger) -> BidMemo:
    """Two calls: write the cited evidence first, then decide from that evidence."""
    award_lines = [f"AWARD:{k} | {v['Recipient Name']} | ${float(v['Award Amount'] or 0):,.0f} | {v['Awarding Sub Agency']} | "
                   f"{v['Start Date']}..{v['End Date']} | {(v.get('Description') or '')[:120]}"
                   for k, v in list(inv.awards_seen.items())[:20]]
    chunk_lines = [f"[{c['chunk_id']}] ({c['source']}) {c['text']}" for c in inv.chunks[:config.MEMO_MAX_CHUNKS]]
    user = (f"COMPANY PROFILE\n{inv.profile.model_dump_json()}\n\n"
            f"NOTICE FIELDS (cite as NOTICE)\n{json.dumps(notice_fields(inv.notice), default=str)}\n"
            f"attachments reviewed: {sam.has_attachments(inv.notice['notice_id'])}\n\n"
            "NOTICE CHUNKS\n" + ("\n".join(chunk_lines) or "(the notice has no text: nothing can be cited as C#)") +
            "\n\nAWARDS RETRIEVED\n" + ("\n".join(award_lines) or "(none)") +
            f"\n\nRESEARCH NOTES\n{notes}")
    nid = inv.notice["notice_id"]
    ev = llm.parse(MemoEvidence, MEMO_SYSTEM, user, model=config.INVESTIGATE_MODEL, ledger=ledger,
                   step="memo", notice_id=nid)
    dec = llm.parse(MemoDecision, DECIDE_SYSTEM,
                    f"COMPANY: {inv.profile.name}\nNOTICE TYPE: {inv.notice.get('base_type') or inv.notice['notice_type']}\nMEMO EVIDENCE\n{ev.model_dump_json(indent=1)}",
                    model=config.INVESTIGATE_MODEL, ledger=ledger, step="decide", notice_id=nid, max_tokens=200)
    return BidMemo(**ev.model_dump(), **dec.model_dump())


# ---------------------------------------------------------------- compliance matrix

EXTRACT_SYSTEM = """Extract every requirement an offeror must satisfy from the solicitation chunks:
statements with shall / must / will be required / is required / offerors are to, submission instructions
(format, page limits, deadlines, delivery method), eligibility conditions and evaluation criteria.
Copy the requirement text VERBATIM from the chunk into `quote` (no paraphrase) and give its chunk id.
Do not include general background. If there are no requirements, return an empty list."""


def extract_requirements(inv: Investigation, ledger: llm.Ledger, batch: int = 12) -> list[dict]:
    out: list[dict] = []
    for i in range(0, len(inv.chunks), batch):
        part = inv.chunks[i:i + batch]
        user = "\n".join(f"[{c['chunk_id']}] {c['text']}" for c in part)
        res = llm.parse(RequirementList, EXTRACT_SYSTEM, user, model=config.EXTRACT_MODEL, ledger=ledger,
                        step="extract", notice_id=inv.notice["notice_id"])
        out += [r.model_dump() for r in res.requirements]
    for n, r in enumerate(out, 1):
        r["req_id"] = f"R{n}"
    return verify_requirements(out, inv.chunks)


# ---------------------------------------------------------------- deterministic guardrails

def verify_requirements(reqs: list[dict], chunks: list[dict]) -> list[dict]:
    """A requirement is 'verified' only if its quote is actually found in the cited chunk."""
    by_id = {c["chunk_id"]: c["text"] for c in chunks}
    for r in reqs:
        r["chunk_id"] = normalize_citation(r["chunk_id"])
        src = by_id.get(r["chunk_id"], "")
        r["match_score"] = fuzz.partial_ratio(r["quote"].lower(), src.lower()) if src else 0
        r["verified"] = r["match_score"] >= 90
    return reqs


def normalize_citation(c: str) -> str:
    """Accept harmless format slips ('C#3', '[c3]', 'AWARD: X') but never change which source is cited."""
    c = c.strip().strip("[]()")
    if re.fullmatch(r"(?i)(company[\s_]*)?profile", c):
        return "PROFILE"
    if re.fullmatch(r"(?i)notice([\s_]*fields?)?", c):
        return "NOTICE"
    m = re.fullmatch(r"(?i)c#?\s*(\d+)", c)
    if m:
        return f"C{m.group(1)}"
    m = re.fullmatch(r"(?i)award\s*:\s*(\S+)", c)
    return f"AWARD:{m.group(1)}" if m else c


def check_citations(memo: BidMemo, inv: Investigation) -> list[dict]:
    """Every cited id must exist in what the agent actually retrieved. Returns one row per claim."""
    chunk_ids = {c["chunk_id"] for c in inv.chunks}
    award_ids = {f"AWARD:{k}" for k in inv.awards_seen} | {"PROFILE", "NOTICE"}  # both are always in the memo prompt
    rows = []
    for section in ("key_facts", "reasons", "risks", "competitor_view"):
        for claim in getattr(memo, section):
            claim.citations = [normalize_citation(c) for c in claim.citations]
            bad = [c for c in claim.citations if c not in chunk_ids and c not in award_ids]
            rows.append({"section": section, "claim": claim.text, "citations": claim.citations,
                         "status": "uncited" if not claim.citations else ("invalid_citation" if bad else "ok"),
                         "invalid": bad})
    return rows
