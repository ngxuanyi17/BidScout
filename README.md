# BidScout: a bid/no-bid agent for small facilities services contractors

**Who it's for.** The owner of a small janitorial, landscaping or building-maintenance firm that sells to the federal government. Every week, 110–240 new notices in the firm's industry codes appear on SAM.gov, the site where federal agencies post contracts. Most awards are small (median about $33K), so the firm has to bid often, and we estimate that reviewing every notice properly takes about 15 hours a week.

**What it does.** BidScout does that review overnight. Rules and a TF-IDF ranking cut about 28,000 open notices (all industries) to 10. A local language model triages those 10, and a tool-using agent investigates the top 3. For each, it drafts a bid memo, in which every claim must cite a source, and a compliance matrix: a table of every requirement the bid must meet. Code checks every citation. The owner makes every decision, and nothing is submitted or emailed automatically.

**Quick look, no model needed:** `pip install -r requirements.txt && streamlit run app.py`, then pick `20261123-101903_custom_lawn_service` in the sidebar's **Run** menu. Or just read [an example memo](examples/20261123-101903_custom_lawn_service/memo_19b8da99145f4800bd801edfd08b6fad.md) and the [deck](deck/BidScout_deck.pdf).

## Results (live run, Nov 23, 2026)
One weekly run for Custom Lawn Service, a real DC/MD/VA landscaping firm (profile reconstructed from public USAspending records), using Qwen3 4B on a laptop CPU. Output: [examples/](examples/); detail: [docs/results.md](docs/results.md).

| Measure | Result |
|---|---|
| Funnel | 27,886 open notices → 45 pass the rules → top 10 triaged by the model → 4 marked investigate → top 3 investigated |
| Model vs. rules alone | The model skipped 6 notices as out of area; all 6 had a blank state field, so the region rule couldn't drop them. Without the model, the #2 notice investigated would have been in Oregon. With it, all 3 are in DC/MD/VA. |
| Recommendations | 1 bid (invasive-plant treatment, Colonial National Historical Park); 2 marked needs human review |
| Citation check (code) | 24 of 26 memo claims cite a chunk of the notice, an award the agent's searches returned, or the company profile. 2 failed and were flagged. |
| Price context | The bid memo quotes $5K–$74K. The 12 Interior Department awards it retrieved actually span $5K–$182K (median about $26K), so the model dropped the largest. |
| Time and cost | 28.7 min of model time, $0 locally; the same tokens on Claude Haiku 5.5 would cost about $0.008 |
| Estimated impact | About 15 h → 4.5 h of weekly bid/no-bid work for this firm. An estimate, not a measurement: [docs/hours_estimate.md](docs/hours_estimate.md) |

This run predates two later fixes: citing the company profile now passes the check, and a guessed location is now flagged in the memo. That is why one of the 2 failed citations is "company profile", and why the dam-maintenance memo (blank state field) has no location flag.

**Iteration.** Valid citations went from 13 of 27 to 22 of 22 on a fictional test firm, then 24 of 26 on the first real firm. The fixes were catching fabricated citations, ranking near-empty notices lower, and filtering out notices that had already been awarded. We logged 17 failures in testing, each with a root cause and fix: 14 fixed or contained, 2 partly, 1 fixed but not yet re-tested ([eval/failure_log.md](eval/failure_log.md)).

**Not measured.** Triage precision/recall and compliance-matrix recall need ground-truth labels, which we don't have. The pilot below measures agreement with the owner's real decisions instead.

## How it works
The order of steps is fixed, and the model decides only inside a step. This bounds CPU time and cost, every stage writes a file you can trace, and the model is used only where rules fail, such as a blank location field.

| Step | Who decides | Module |
|---|---|---|
| 1. Monitor: ingest SAM.gov's public nightly bulk file, de-duplicate, drop closed notices | code | `bidscout/sam.py` |
| 2. Filter: industry code, set-aside (contracts reserved for small or certified businesses), region, deadline; every drop is logged | rules | `bidscout/workflow.py` |
| 3. Rank: TF-IDF similarity to the firm's capability statement; keep the top 10 | statistics | `bidscout/retrieval.py` |
| 4. Triage: the model answers 5 factual questions (in area? eligible? work matches?); rules turn the answers into skip or investigate | model + rules | `bidscout/agent.py` |
| 5. Investigate the top 3: the agent picks its own tool calls | agent | `bidscout/agent.py`, `bidscout/awards.py` |
| 6. Brief: one call writes cited evidence, a second recommends bid, no-bid or needs human review; requirements are extracted with verbatim quotes | model | `bidscout/agent.py` |
| 7. Check: citations must point to retrieved sources and quotes must match the text; failures are flagged for the owner | code | `bidscout/agent.py`, `bidscout/workflow.py` |
| 8. Decide: the owner records bid, no-bid or need more info in the app; memo, matrix, calendar file and email digest are drafts | owner | `app.py` |

**Agent tools:** `read_notice`, `search_notice` (TF-IDF over notice chunks), `award_history` (USAspending.gov, no key), `company_profile`. Budget: 8 tool calls on the local model, checked after each model turn.

**Model:** Qwen3 4B Instruct through Ollama by default: free, no API key, and the data stays on the machine. All model calls go through `bidscout/llm.py`, which handles structured outputs, the tool loop and a per-call log of tokens, time and cost. The prompts are the `*_SYSTEM` strings in `bidscout/agent.py`. `BIDSCOUT_BACKEND=anthropic` switches every step to Claude Haiku 5.5. It needs `ANTHROPIC_API_KEY` in `.env` and raises the defaults to 25 triaged, 5 investigated and 12 tool calls (`bidscout/config.py`).

Diagram and design rationale: [docs/architecture.md](docs/architecture.md).

## Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # Windows: copy
python -m pytest tests -q                               # rule unit tests + offline end-to-end test; no model or internet needed
ollama pull qwen3:4b-instruct                           # after installing Ollama (ollama.com); ~2.5 GB, CPU is fine
```
It runs out of the box on `data/demo/` (520 real notices, with dates pinned to the snapshot). For live data, run `python run_pipeline.py ingest` (about 200 MB).

## Usage
```bash
streamlit run app.py                                            # review runs, record decisions, run a new week
python run_pipeline.py run profiles/custom_lawn_service.json    # headless run -> data/runs/<timestamp>_<profile>/
```
A run takes about 30 minutes on a laptop CPU. `profiles/` holds three real small facilities firms reconstructed from public USAspending records (they are not affiliated with this project). `profiles/fictional/` holds three made-up firms we used during development.

## Evaluation
| Question | Command |
|---|---|
| Rule unit tests and offline end-to-end test | `python -m pytest tests -q` |
| Citation validity per memo claim (uses a model as judge, so needs Ollama or the Anthropic backend) | `python eval/run_eval.py citations <run_dir>` |
| Time and API-equivalent cost per opportunity (no model needed) | `python eval/run_eval.py cost <run_dir>` |
| Agreement with the owner's decisions recorded in the app | `python eval/run_eval.py decisions <run_dir>` |

**Next step: a six-week shadow pilot.** One firm runs BidScout next to its current process. The owner records each decision in the app (`decisions.json` in the run folder), and `decisions` scores the agent against those decisions.

## Limitations
- The bulk file has no attachments, so the agent sees only the synopsis and flags this when it matters.
- Only the top 3 triaged notices are investigated, to keep a run near 30 minutes on a CPU. In the live run, a 4th notice marked investigate (grounds maintenance and snow removal at Joint Base Anacostia-Bolling, DC) ranked just below the cutoff and got no memo.
- Qwen3 4B fabricates citations, guesses blank locations, and can misquote its own evidence (the price range above). The citation check catches the first. A guessed location is flagged for the owner to confirm, but it isn't yet checked against a list of place names.
- A memo can contradict itself. One live-run memo's summary recommends bidding while its decision is "needs human review" (the same failure type as #13 in the log).
- USAspending company names aren't normalized, so award history can split one company into several. TF-IDF misses synonyms.
- The results come from a single run for one real firm.

All outputs are drafts for human review, not procurement advice.
