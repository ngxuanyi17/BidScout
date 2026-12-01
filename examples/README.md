# Example runs

Three complete weekly runs, one per real firm in `profiles/`, plus three re-runs of the same notices after the citation fix (failure log #19). Committed so you can inspect real output without running the model. All use Qwen3 4B Instruct via Ollama, at $0.

| Run | Data | Hardware | Model time |
|---|---|---|---|
| `20261123-101903_custom_lawn_service` | live SAM.gov data, Nov 23, 2026 | laptop processor, no graphics card | 28.7 min |
| `20261201-035723_brown_point_facility_management` | live SAM.gov data, Dec 1, 2026 | Google Colab, T4 GPU | 5.2 min |
| `20261201-040246_unique_cleaning_service` | live SAM.gov data, Dec 1, 2026 | Google Colab, T4 GPU | 2.0 min |
| `20261201-045020_custom_lawn_service`, `-045312_brown_point_…`, `-045620_unique_cleaning_…` | after the citation fix: the same notices re-investigated (`run_pipeline.py run --notices`), 6 of the 9 still in SAM.gov's file | Google Colab, T4 GPU | 7.3 min in total |

| File | Contents |
|---|---|
| `run.json` | Everything the app shows: summary, triage of the shortlist, and per opportunity the memo, citation check, extracted requirements, agent tool trace, cited notice chunks and retrieved awards |
| `triage.csv` | The model's factual answers for the 10 shortlisted notices, plus the rule-based decision |
| `memo_<notice_id>.md` | The bid/no-bid memos (drafts for human review) |
| `compliance_<notice_id>.xlsx` | Draft compliance matrices |
| `llm_calls.jsonl` | One line per model call: step, tokens, seconds, cost, and the equivalent cost on Claude Haiku |
| `deadlines.ics`, `digest_draft.eml` | Calendar reminders and the weekly digest email (drafts, never sent) |
| `citation_judge.csv` | Per memo claim: the code citation check, then a model judge's verdict on whether the cited source supports the claim (`python eval/run_eval.py citations <run_dir>`) |

Each run's 3.8 MB `filter_log.csv` is left out, and so are the contracting officers' contact fields. The app lists these runs in its **Run** menu alongside your own runs in `data/runs/`.
