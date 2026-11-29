# BidScout: a bid/no-bid agent for small facilities services contractors

**Who it's for.** The owner of a small janitorial, landscaping or building-maintenance firm that sells to the federal government. Every week 110–240 new SAM.gov notices land in the firm's industry codes. Most awards are small (median about $33K), so the firm has to bid often, and we estimate that screening properly takes about 15 hours a week. Most owners skim.

**What it does.** BidScout runs that screening overnight. Rules and statistics cut about 28,000 open notices to 10, a local language model screens those 10, and a tool-using agent researches the top 3. For each of those 3 it drafts a bid memo and compliance matrix in which every claim cites its source. Code checks every citation, the owner makes every decision, and nothing is sent.

**Quick look, no model needed:** `pip install -r requirements.txt && streamlit run app.py`, then pick `20261123-101903_custom_lawn_service` in the sidebar's **Run** menu.

## Results (live run, Nov 23, 2026)
One weekly run for Custom Lawn Service, a real DC/MD/VA landscaping firm (profile reconstructed from public USAspending records), on Qwen3 4B on a laptop CPU. Output: [examples/](examples/); detail: [docs/results.md](docs/results.md).

| Measure | Result |
|---|---|
| Funnel | 27,886 open notices → 45 pass the rules → top 10 screened by the model → 4 fit → top 3 investigated |
| Model vs. rules alone | The model skipped 6 of the 10 as out of area (Oregon, Rhode Island, South Dakota, Massachusetts, Kentucky, California). All 6 had a blank state field, so the region rule could not drop them. Rules alone would have sent 10 notices to research, not 4. |
| Recommendations | 1 bid (invasive-plant treatment, Colonial National Historical Park), 2 needs human review |
| Citation check (code) | 24 of 26 memo claims cite a notice passage or award the agent actually retrieved. The other 2 cite "company profile" and "research notes". |
| Price check | Recent comparable National Park Service awards: $5K–$74K, median about $26K |
| Time and cost | 28.7 min of model time, $0 locally; the same tokens on Claude Haiku 5.5 would cost about $0.008 |
| Estimated impact | About 14.9 h → 4.5 h of weekly bid/no-bid work for this firm. This is an estimate, not a measurement: [docs/hours_estimate.md](docs/hours_estimate.md) |

**Iteration.** Across development runs, valid citations went from 13 of 27 to 22 of 22, then 24 of 26 on the real firm, as we fixed fabricated citations, the ranking of near-empty notices and the stale-notice filter. We logged 17 failures in testing, each with a root cause and fix: 14 fixed or contained, 2 partly, 1 fixed but not yet re-tested ([eval/failure_log.md](eval/failure_log.md)).

**Not measured.** Triage precision/recall and compliance-matrix recall need ground-truth labels we don't have. The proposed six-week shadow pilot collects them from the owner's real bid/no-bid decisions.

## How it works
The order of steps is fixed. The model decides only inside a step.

| Step | Who decides | Module |
|---|---|---|
| 1. Monitor: ingest SAM.gov's public nightly bulk file, de-duplicate, drop closed notices | code | `bidscout/sam.py` |
| 2. Filter: industry code, set-aside, region, deadline; every drop is logged | rules | `bidscout/workflow.py` |
| 3. Rank: TF-IDF similarity to the firm's capability statement; keep the top 10 | statistics | `bidscout/retrieval.py` |
| 4. Triage: the model answers 5 factual questions (in area? eligible? work matches?); rules turn the answers into skip or investigate | model + rules | `bidscout/agent.py` |
| 5. Investigate the top 3: the agent picks its own tool calls (8-call budget) | agent | `bidscout/agent.py`, `bidscout/awards.py` |
| 6. Brief: one call writes cited evidence, a second makes the bid call; requirements are extracted with verbatim quotes | model | `bidscout/agent.py` |
| 7. Check: citations must point to retrieved sources and quotes must match the text; failures escalate | code | `bidscout/agent.py`, `bidscout/workflow.py` |
| 8. Decide: approve or reject in the app; memo, matrix, calendar file and email digest are drafts | owner | `app.py` |

**Agent tools:** `read_notice`, `search_notice` (TF-IDF over notice chunks), `award_history` (USAspending.gov, no key), `company_profile`.
**Model:** Qwen3 4B Instruct through Ollama by default: free, no API key, and the data stays on the machine. All model calls go through `bidscout/llm.py`, which handles structured outputs, the tool loop and a per-call log of tokens, time and cost. Setting `BIDSCOUT_BACKEND=anthropic` switches every step to Claude Haiku 5.5.
Diagram and design rationale: [docs/architecture.md](docs/architecture.md).

## Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # Windows: copy
python -m pytest tests -q                               # rule unit tests + offline end-to-end test, no model needed
ollama pull qwen3:4b-instruct                           # after installing Ollama (ollama.com); ~2.5 GB, CPU is fine
```
It runs out of the box on `data/demo/` (520 real notices, with dates pinned to the snapshot). For live data, run `python run_pipeline.py ingest` (about 200 MB).

## Usage
```bash
streamlit run app.py                                            # review runs, approve or reject, run a new week
python run_pipeline.py run profiles/custom_lawn_service.json    # headless run -> data/runs/<timestamp>/
```
A run takes about 30 minutes on a laptop CPU. `profiles/` holds three real small facilities firms reconstructed from public USAspending records (they are not affiliated with this project). `profiles/fictional/` holds three made-up firms we used during development.

## Evaluation
| Question | Command |
|---|---|
| Rule unit tests and offline end-to-end test | `python -m pytest tests -q` |
| Citation validity (code) and support (model judge) | `python eval/run_eval.py citations <run_dir>` |
| Time per opportunity and API-equivalent cost | `python eval/run_eval.py cost <run_dir>` |

Both commands run on any run folder, including `examples/20261123-101903_custom_lawn_service`. `citations` calls a model as judge, so it needs Ollama, or the Anthropic backend. `eval/run_eval.py` also has `triage`, `matrix` and `decisions` modes, which score against labels or owner decisions. Those are what the pilot will produce.

## Limitations
- The bulk file has no attachments, so the agent sees only the synopsis and escalates when that matters.
- Only the top 3 triaged notices are investigated, to keep a run near 30 minutes on a CPU. In the live run, a 4th fit (grounds maintenance and snow removal at Joint Base Anacostia-Bolling, DC) ranked just below the cutoff and got no memo.
- A 4-billion-parameter model fabricates citations and guesses blank locations. The citation check catches the first. A guessed location is flagged in the memo for the owner to confirm, but it isn't checked against a list of place names yet.
- A memo can contradict itself. The RSFMS memo's summary says bidding is recommended while its decision is "needs human review" (failure #13).
- USAspending company names aren't normalized, and TF-IDF misses synonyms.
- The results come from a single run for one real firm.

All outputs are drafts for human review, not procurement advice.
