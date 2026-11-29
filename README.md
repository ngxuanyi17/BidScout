# BidScout: a bid/no-bid agent for small facilities services contractors

Small janitorial, landscaping and building-maintenance firms face 100+ new federal notices a week in their industry codes, and most awards are small (median about $33K). BidScout runs the weekly screening and research overnight. It drafts a cited bid memo and compliance matrix for the best few opportunities, and the owner makes every decision.

**Quick look, no model needed:** `pip install -r requirements.txt && streamlit run app.py`, then pick the committed example run in the sidebar's **Run** menu.

## Results (live run, Nov 23, 2026)
One weekly run for Custom Lawn Service, a real DC/MD/VA landscaping firm (profile built from public records). Full detail: [docs/results.md](docs/results.md); output: [examples/](examples/).

| Measure | Result |
|---|---|
| Funnel | 27,886 open notices → 45 pass the rules → 10 screened by the model (6 skipped as out of area) → 3 investigated |
| Recommendations | 1 bid, 2 needs human review |
| Memo citations | 24 of 26 claims cite a source the agent actually retrieved |
| Price check | Comparable recent awards $5K–$74K, which is realistic for the job |
| Time and cost | 28.7 min of model time on a laptop CPU, $0; about $0.008 on Claude Haiku 5.5 |
| Failures | 17 logged in testing, each with a root cause and fix status: [eval/failure_log.md](eval/failure_log.md) |

Not yet measured: triage precision/recall and compliance-matrix recall. The harness is built (see Evaluation), but the hand-label sheets are empty.

## Architecture
`monitor → filter (rules) → rank (TF-IDF) → triage (LLM facts + rules) → investigate (tool-using agent) → brief (structured output) → guardrails (code) → drafts / escalate to human`

| Module | Role |
|---|---|
| `bidscout/sam.py` | Ingest SAM.gov's public nightly bulk file (no key) into SQLite; de-duplicate; split notice text and attachments into citable chunks |
| `bidscout/awards.py` | USAspending.gov award search (no key): incumbents, winners, price ranges |
| `bidscout/llm.py` | The only code that calls a model: local Ollama (default) or Anthropic; structured outputs, tool loop, per-call ledger |
| `bidscout/agent.py` | Triage, the investigation agent (4 tools, 8-call budget), two-step memo, requirement extraction, citation and quote checks |
| `bidscout/workflow.py` | Fixed pipeline, set-aside and region rules, escalation rules |
| `app.py` · `run_pipeline.py` | Streamlit reviewer app with an approval gate · command line |

Design rationale and diagram: [docs/architecture.md](docs/architecture.md).

**Key choices:**
- The model answers narrow factual questions and code makes the decisions.
- Every memo claim must cite a chunk or award that was actually retrieved; a deterministic check enforces this.
- Every output is a draft.

**Model:** Qwen3 4B Instruct through Ollama by default: free, no API key, data stays local. `BIDSCOUT_BACKEND=anthropic` switches to Claude Haiku 5.5.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # Windows: copy
python -m pytest tests -q                               # rule unit tests + offline end-to-end test, no model needed
ollama pull qwen3:4b-instruct                           # after installing Ollama (ollama.com); ~2.5 GB, CPU is fine
```
It runs out of the box on `data/demo/` (520 real notices, with dates pinned to the snapshot). For live data: `python run_pipeline.py ingest` (about 200 MB). If the repository sits in OneDrive or Dropbox, keep the virtual environment and `BIDSCOUT_LOCAL_DATA` outside the synced folder.

## Usage
```bash
streamlit run app.py                                      # review runs, approve or reject, run a new week
python run_pipeline.py run profiles/custom_lawn_service.json    # headless run -> data/runs/<timestamp>/
```
A run takes about 30 minutes on a laptop processor. To see output immediately, open the committed run in [examples/](examples/) from the app's **Run** menu. Company profiles in `profiles/` are three real small facilities firms reconstructed from public USAspending records; they are not affiliated with this project.

## Evaluation
| Question | Command |
|---|---|
| Precision and recall of each funnel stage vs. hand labels (stage ablation) | `python eval/run_eval.py triage` |
| Compliance-matrix recall vs. gold requirements | `python eval/run_eval.py matrix` |
| Citation validity (code) and support (model judge) | `python eval/run_eval.py citations <run_dir>` |
| Time per opportunity and API-equivalent cost | `python eval/run_eval.py cost <run_dir>` |
| Agreement with the owner's decisions | `python eval/run_eval.py decisions <run_dir>` |

`citations`, `cost` and `decisions` run on any run folder. `triage` and `matrix` need hand labels: generate sheets with `eval/make_label_sheets.py`, fill `label_fit` (0/1), then run. Run results: [docs/results.md](docs/results.md). Hours-saved estimate: [docs/hours_estimate.md](docs/hours_estimate.md). Failures with root causes and fixes: [eval/failure_log.md](eval/failure_log.md).

## Limitations
- The bulk file has no attachments, so the agent sees only the synopsis and escalates when that matters.
- A 4-billion-parameter model fabricates citations and guesses blank locations. The checks catch the first; the second is still open.
- USAspending company names aren't normalized.
- TF-IDF misses synonyms.

All outputs are drafts for human review, not procurement advice.
