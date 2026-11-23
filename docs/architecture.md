# BidScout architecture

```mermaid
flowchart LR
    subgraph Data["Public data (no login)"]
        S[SAM.gov nightly bulk file<br/>active notices + full description]
        U[USAspending.gov API<br/>past contract awards]
        A[(Optional attachments<br/>SAM.gov API key or manual)]
    end
    S --> M[1 Monitor<br/>ingest to SQLite]
    M --> F[2 Filter<br/>rules: NAICS, set-aside,<br/>deadline, state]
    F --> R[3 Rank<br/>TF-IDF vs capability text]
    R --> T[4 Triage<br/>local LLM, 1 call/notice<br/>structured output]
    T --> I[5 Investigate<br/>tool-using agent<br/>budget 8 calls]
    A --> I
    U --> I
    I --> B[6 Brief<br/>bid memo + compliance matrix<br/>structured outputs]
    B --> G{{Guardrails<br/>citation check, quote check}}
    G --> E[7 Escalate<br/>rules -> human]
    G --> O[Act: drafts only<br/>memo .md, matrix .xlsx,<br/>deadlines .ics, digest .eml]
    E --> H[Owner reviews in app<br/>approve / no-bid / note]
    O --> H
    H -. decisions .-> V[Evaluation]
```

## Why a fixed workflow and not a fully autonomous agent
The order of steps never changes. The model decides only *within* a step: is this notice a fit (triage),
what to read and which award searches are comparable (investigate), and how to word the memo.
Results:
- **Bounded cost and time.** Rules and TF-IDF cut thousands of notices to 10 before any model call.
- **Debuggable.** Every stage writes an artifact (`filter_log.csv`, `triage.csv`, `llm_calls.jsonl`, `run.json`), so a failure can be traced to the stage that caused it.
- **Testable stage by stage.** The evaluation measures each stage separately (see `eval/run_eval.py`).

## Agent tools (step 5)
| Tool | Backing system | Purpose |
|---|---|---|
| `read_notice(start, count)` | SQLite + attachment parser | Notice metadata and citable chunks C1..Cn |
| `search_notice(query)` | TF-IDF over chunks | Find specific requirements, such as evaluation factors or page limits |
| `award_history(naics, same_agency, keywords)` | USAspending `spending_by_award` | Incumbent, top winners, award size distribution |
| `company_profile()` | profile JSON | Eligibility and capability match |

## Guardrails
- **Structured outputs.** Each model output is validated against a Pydantic schema (`bidscout/schemas.py`).
- **Citation check (deterministic).** Every memo claim must cite a chunk or award the agent actually retrieved. Uncited claims and invalid citations are flagged in the memo and escalated.
- **Quote check (deterministic).** A compliance-matrix row counts as `verified` only if its verbatim quote fuzzy-matches (≥90) the cited chunk.
- **Escalation rules.** A human decides when the deadline is under 10 days, attachments weren't reviewed, the agent's confidence is low, or either check fails.
- **No autonomous actions.** The email, calendar file and memo are drafts. Nothing is sent or submitted.

## Model choice
The default is **Qwen3 4B Instruct running locally through Ollama**: free, no API key, and data never leaves the machine. All model access goes through `bidscout/llm.py`, which exposes two operations:
- `parse()`: a structured output, validated against a Pydantic schema, with one automatic retry.
- `run_tool_loop()`: the agent loop, with a hard tool budget.

Setting `BIDSCOUT_BACKEND=anthropic` runs every step on Claude Haiku 5.5 instead. Every call is logged with tokens and time, plus what the same tokens would cost on Claude Haiku, so the run log answers both "how long?" and "what would a hosted model cost?".

**Small-model adjustments.** Smaller context per step: 8 chunks per read, 20 in the memo, 3,000 characters for triage. Lower defaults: 10 triaged and 3 investigated per run. Grammar-constrained JSON for every structured output. A fallback for when the model skips tools: the workflow still gathers award evidence and logs the skip as a failure.

## Known limitations
- The bulk file contains only the notice *description*. Full solicitations (performance work statement, Section L/M) are usually attachments, so without them the compliance matrix covers the synopsis only. The system escalates this case instead of hiding it.
- USAspending recipient names aren't normalized (for example, "ACME INC" vs "ACME, INC."), so the incumbent analysis can split one company into several.
- TF-IDF misses synonyms (for example, "service desk" vs "help desk"). Embeddings are the natural upgrade.
- The SAM.gov API limit (about 10 calls/day without a SAM role) makes automated attachment download impractical at scale without a registered entity account.
