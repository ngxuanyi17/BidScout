# Example run

`20261123-101903_custom_lawn_service/` is one complete weekly run, committed so you can inspect real output without spending about 30 minutes running the model.

- **Profile:** `profiles/custom_lawn_service.json`
- **Data:** live SAM.gov data from Nov 23, 2026
- **Model:** Qwen3 4B Instruct via Ollama, on a laptop processor with no graphics card
- **Model time:** 28.7 minutes, at $0

| File | Contents |
|---|---|
| `run.json` | Everything the app shows: summary, triage of the shortlist, and per opportunity the memo, citation check, extracted requirements, agent tool trace, cited notice chunks and retrieved awards |
| `triage.csv` | The model's factual answers for the 10 shortlisted notices, plus the rule-based decision |
| `memo_<notice_id>.md` | The three bid/no-bid memos (drafts for human review) |
| `compliance_<notice_id>.xlsx` | Draft compliance matrices |
| `llm_calls.jsonl` | One line per model call: step, tokens, seconds, cost, and the equivalent cost on Claude Haiku |
| `deadlines.ics`, `digest_draft.eml` | Calendar reminders and the weekly digest email (drafts, never sent) |

The run's 3.8 MB `filter_log.csv` is left out. The app lists this run in its **Run** menu alongside your own runs in `data/runs/`.
