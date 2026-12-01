"""Typed outputs. Every model output is parsed into one of these, so malformed output fails loudly."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CompanyProfile(BaseModel):
    name: str
    naics_codes: list[str]
    certifications: list[str] = Field(default_factory=list, description="SAM.gov set-aside codes the firm qualifies for, e.g. SBA, 8A, WOSB, SDVOSBC, HZC")
    states: list[str] = Field(default_factory=list, description="States where the firm can perform; empty = anywhere")
    capabilities: str
    past_performance: list[str] = Field(default_factory=list)
    max_contract_value: float | None = None
    keywords_exclude: list[str] = Field(default_factory=list)


# Decisions are never asked for in the same structured output as the evidence: Ollama's constrained
# decoding does not keep schema key order (it wrote fit_score before the reasons), so a "reason first,
# then decide" field order cannot be relied on. Evidence and decision are separate steps instead.

class TriageFacts(BaseModel):
    """What the model fills in. It answers narrow factual questions; code makes the decision
    (small models reason correctly in prose but then contradict themselves in a free-form decision field)."""
    work_location: str = Field(description="City/state or country where the work is performed, from any part of the notice; 'unknown' if not stated")
    location_in_company_area: Literal["yes", "no", "unknown"] = Field(description="Is work_location inside the company's listed states (any U.S. state if none listed)?")
    set_aside_eligible: Literal["yes", "no", "not_applicable"] = Field(description="Does the company hold the certification this set-aside requires? not_applicable if no set-aside")
    work_matches_capabilities: Literal["yes", "partly", "no", "unknown"] = Field(description="Does the actual work described match the company's capabilities?")
    sole_source_to_other_firm: bool = Field(description="True if the notice names a single intended source other than this company")
    reasons: list[str] = Field(max_length=3, description="Up to 3 short reasons tied to the notice text and the profile")


class TriageDecision(TriageFacts):
    """TriageFacts plus fit score and decision, which bidscout.agent.decide() computes with explicit rules."""
    fit_score: int
    disqualifiers: list[str]
    decision: Literal["investigate", "skip"]


class Requirement(BaseModel):
    req_id: str = Field(description="R1, R2, ...")
    quote: str = Field(max_length=300, description="Verbatim text copied from the cited chunk that states the requirement")
    chunk_id: str = Field(description="Chunk id the quote comes from, e.g. C3")
    category: Literal["technical", "management", "past_performance", "pricing", "submission", "eligibility", "compliance", "other"]
    proposal_section: str = Field(description="Proposal volume/section that should answer it")
    mandatory: bool


class RequirementList(BaseModel):
    requirements: list[Requirement]


# Length limits keep outputs short: on a laptop CPU the local model writes ~3-5 tokens/second,
# so an unbounded memo took 13 minutes. Grammar-constrained decoding enforces maxItems/maxLength.
class Claim(BaseModel):
    text: str = Field(max_length=240)
    citations: list[str] = Field(description="Chunk ids (C#), award ids (AWARD:<id>), NOTICE (the notice fields) or PROFILE (the company profile) supporting the claim; empty only for opinions labeled as such")


class MemoEvidence(BaseModel):
    """Step 1 of the memo: the evidence, with citations. No recommendation yet."""
    summary: str = Field(max_length=400, description="Two sentences: what the government is buying, and the bottom line")
    key_facts: list[Claim] = Field(max_length=4, description="Scope, set-aside, place of performance, deadline")
    reasons: list[Claim] = Field(max_length=3, description="Reasons for the recommendation, for or against bidding")
    risks: list[Claim] = Field(max_length=3)
    competitor_view: list[Claim] = Field(max_length=3, description="Likely competitors / incumbent and price range from award history")
    questions_for_contracting_officer: list[str] = Field(max_length=3)
    missing_information: list[str] = Field(max_length=3, description="What the agent could not verify (e.g. attachments not reviewed)")


class MemoDecision(BaseModel):
    """Step 2 of the memo: decided after reading the written evidence."""
    recommendation: Literal["bid", "no_bid", "needs_human_review"]
    confidence: Literal["low", "medium", "high"]
    fit_score: int = Field(ge=1, le=5, description="1 = clearly not a fit, 5 = strong fit")


class BidMemo(MemoEvidence, MemoDecision):
    """The full memo used downstream (outputs, app, evaluation)."""


class Verdict(BaseModel):
    supported: Literal["yes", "partial", "no"]
    explanation: str
