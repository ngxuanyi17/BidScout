# BidScout: a bid/no-bid agent for small facilities services contractors

**Who it's for.** The owner of a small janitorial, landscaping or building-maintenance firm that sells to the federal government. Every week, 110–240 new notices in the firm's industry codes appear on SAM.gov, the site where federal agencies post contracts. Most awards are small (median about $33K), so the firm has to bid often, and we estimate that reviewing every notice properly takes about 15 hours a week.

**What it does.** BidScout is an agentic workflow that does that review overnight. Rules and a TF-IDF ranking cut about 28,000 open notices to 10. A local language model triages those 10, and a tool-using agent investigates the top 3, choosing its own tool calls and search queries. For each, it drafts a bid memo in which every claim must cite a source, and a compliance matrix listing every requirement the bid must meet. Code checks every citation. The owner makes every decision; nothing is submitted or emailed automatically.

**Quick look, no model needed:** `pip install -r requirements.txt && streamlit run app.py`, then pick a run from `examples/` in the sidebar. Or read [an example memo](examples/20261123-101903_custom_lawn_service/memo_19b8da99145f4800bd801edfd08b6fad.md) and the [deck](deck/BidScout_deck.pdf).

## Results
One weekly run for each of three real firms (profiles reconstructed from public USAspending records; the firms are not affiliated), Qwen3 4B, $0. Custom Lawn works in DC/MD/VA; the other two bid nationwide. Detail: [docs/results.md](docs/results.md); output: [examples/](examples/).

| | Custom Lawn (landscaping) | Brown Point (facilities O&M) | Unique Cleaning (janitorial) |
|---|---|---|---|
| Funnel: open → pass rules → triaged → investigated | 27,886 → 45 → 10 → 3 | 28,071 → 166 → 10 → 3 | 28,071 → 72 → 10 → 3 |
| Recommendations | 1 bid, 2 needs human review | 3 bid | 3 bid |
| Claims citing a source the agent retrieved (code check) | 24 of 26 | 25 of 26 | 25 of 28 |
| ...of which the cited text supports the claim (model judge: yes / partly) | 5 / 4 | 15 / 3 | 8 / 4 |
| Model time; same tokens on Claude Haiku 5.5 | 28.7 min laptop CPU; $0.008 | 5.2 min T4 GPU; $0.011 | 2.0 min T4 GPU; $0.008 |

- **Citations: diagnosed and partly fixed.** The code check proves a cited source exists, not that it says the claim: a model judge found 35 of 74 such claims unsupported. Most were true facts cited to the wrong place (a deadline cited to the scope text). We made the notice fields citable. Re-running the same 6 notices, unsupported claims that pass unflagged fell from **27 to 9**; flagged ones rose from 4 to 12, mostly "missing information" cited to the agent's own notes, which the check rejects.
- **Model vs. rules alone** (`eval/run_eval.py baseline`). In 2 of 3 firms the model removed a clearly wrong pick that rules alone would have investigated: a grounds job in Oregon (blank state field), and snow removal for a janitorial firm. In the third it chose a 2018 notice with no deadline; a new rule now drops such stale notices.
- **Estimated impact:** about 15 h → 4.5 h of weekly bid/no-bid work, worth about $25,000 a year at the BLS median manager wage. If the time saved adds one bid a week at a 10% win rate (our assumption) and the $33K median award, that is about $165,000 a year in contract revenue ($83K–$330K at 5–20%). Estimates, not measurements: [docs/hours_estimate.md](docs/hours_estimate.md).
- **Iteration:** 20 failures logged with root cause and fix: 16 fixed or contained, 3 partly, 1 open ([eval/failure_log.md](eval/failure_log.md)).
- **Not measured:** triage precision/recall and compliance-matrix recall need ground-truth labels we don't have. The pilot measures agreement with the owner's real decisions instead.

The three weekly runs predate the stale-notice rule and the citation fix.

## How it works
The order of steps is fixed, which bounds time and cost and leaves a file at every stage; inside step 5 the agent chooses its own tool calls. Diagram and rationale: [docs/architecture.md](docs/architecture.md).

| Step | Who decides | Module |
|---|---|---|
| 1. Monitor: ingest SAM.gov's nightly bulk file, de-duplicate, drop closed notices | code | `sam.py` |
| 2. Filter: industry code, set-aside, region, deadline, stale notices; every drop logged | rules | `workflow.py` |
| 3. Rank: TF-IDF similarity to the capability statement; keep the top 10 | statistics | `retrieval.py` |
| 4. Triage: the model answers 5 factual questions; rules turn them into skip or investigate | model + rules | `agent.py` |
| 5. Investigate the top 3 with tools: `read_notice`, `search_notice`, `award_history` (USAspending.gov), `company_profile`; 8 calls max | agent | `agent.py`, `awards.py` |
| 6. Brief: cited evidence first, then bid / no-bid / needs human review; requirements extracted as verbatim quotes | model | `agent.py` |
| 7. Check: citations must point to retrieved sources, quotes must match the text; failures flagged | code | `agent.py`, `workflow.py` |
| 8. Decide: the owner records the decision; memo, matrix, calendar file and email digest are drafts | owner | `app.py` |

**What the agent chose to do (step 5, Colonial Park memo).** `read_notice` → `search_notice("incumbent contractor Colonial National Historic Park invasive species treatment")` → `award_history(naics=561730, same_agency=true, keywords=["invasive species", ...])` → `company_profile`. No one scripted those queries. In another memo the agent ran a second `search_notice` after reading the award results. Every call is logged in the run's `run.json` (`tool_trace`), e.g. [this run](examples/20261123-101903_custom_lawn_service/run.json).

**Model:** Qwen3 4B Instruct through Ollama: free, no API key, data stays on the machine. All calls go through `bidscout/llm.py` (structured outputs, tool loop, per-call token/time/cost log); prompts are the `*_SYSTEM` strings in `bidscout/agent.py`. `BIDSCOUT_BACKEND=anthropic` switches to Claude Haiku 5.5 (needs `ANTHROPIC_API_KEY`; see `bidscout/config.py`).

## Setup and usage
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt && cp .env.example .env
python -m pytest tests -q                               # rule tests + offline end-to-end test; no model or internet
ollama pull qwen3:4b-instruct                           # after installing Ollama (ollama.com); ~2.5 GB
python run_pipeline.py ingest                           # live SAM.gov data (~200 MB); without it, runs use data/demo/
python run_pipeline.py run profiles/custom_lawn_service.json   # -> data/runs/<timestamp>_<profile>/, ~30 min on a laptop CPU
streamlit run app.py                                    # review runs, record decisions
```
**Evaluation** (`python eval/run_eval.py <command> <run_dir>`): `citations` (code check + model judge; needs a model), `cost` (time and API-equivalent cost), `baseline` (rules alone vs. the agent's picks), `decisions` (agreement with the owner's recorded decisions).

## Deployment and adoption
- **What it takes:** one computer with Ollama (or a Claude API key), a weekly scheduled run (cron or Task Scheduler), and a company profile the owner keeps current. A stale profile (new certification, new region) filters wrongly.
- **Adoption:** a six-week shadow pilot. The owner keeps the current process, reads BidScout's drafts alongside it and records each decision in the app; `decisions` scores agreement. Outputs arrive in tools the owner already uses: email digest, Excel matrix, calendar file.
- **Risks and who catches them:** a missed mandatory requirement (attachments aren't read; every solicitation memo says so, and the owner reads the solicitation before bidding); a wrongly skipped notice (every skip reason is in `triage.csv`; the pilot counts misses); a claim its source doesn't back (invented sources are caught by code, but about 1 in 7 claims still slip through, so key facts link to SAM.gov); over-trust in a "bid" (recommendations aren't calibrated yet, failure #20). Liability stays with the owner: everything is a draft.

## Limitations
- The bulk file has no attachments, so the agent sees only the synopsis. Only the top 3 triaged notices are investigated.
- Qwen3 4B cites the wrong source, guesses blank locations (flagged, not yet checked against place names) and said "bid" on all 6 memos in the Dec 1 runs.
- The judge is the same 4B model that writes the memos; each firm has a single run; the citation fix was tested on 6 notices.
- USAspending company names aren't normalized; TF-IDF misses synonyms.

All outputs are drafts for human review, not procurement advice.
