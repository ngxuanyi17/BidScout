# Results so far

Development runs on a fictional profile, then one live run for a real firm. Each run is checked automatically: citation validity, quote verification, time and cost. Triage precision/recall needs ground-truth labels, which we don't have; the proposed pilot measures agreement with the owner's decisions instead. Every run used Qwen3 4B Instruct on a laptop processor (Intel Core 7 150U, 16 GB, no graphics card), at $0 model cost.

## Development runs (fictional profile `profiles/fictional/keystone_facilities.json`, data from Nov 17, 2026)
| Run | Change | Result |
|---|---|---|
| `20261117-182728` | Baseline | All 10 triaged notices scored fit 1 and were skipped (key-order bug, failure #9) |
| `20261117-191501` | Model answers facts and code decides triage; two-step memo; compact-JSON fix | 3 memos in 28.7 min. Only 13 of 27 memo claims had valid citations (near-empty notices, #14); one contract investigated was already awarded (#12) |
| `20261117-194501` | Filter on the latest notice version; stub notices down-weighted | 3 memos in 34.2 min; 22 of 22 claims had valid citations; 11 of 13 requirements were quote-verified |

## Real-firm run (`examples/20261123-101903_custom_lawn_service`, data from Nov 23, 2026)
After the fix that summarizes the most recent awards rather than the largest (#17):
- **Funnel:** 27,886 open notices → 45 pass the rules → 10 screened by the model (6 skipped as out of area) → 3 investigated.
- **Recommendations:** 1 bid (invasive-plant treatment, Colonial National Historical Park), 2 needs human review.
- **Citations:** 24 of 26 memo claims cite a retrieved source. The other 2 cite "company profile" or "research notes". The citation check now accepts `PROFILE` as a source, because the profile is in the memo prompt, so the first would pass today. The agent's own research notes are still rejected: they aren't a source.
- **Price check:** the memo quotes $5,000–$74,000, but the 12 Interior Department awards it retrieved span $5,000–$182,272 (median $26,362). The model dropped the largest award.
- **Time and cost:** 28.7 minutes of model time; about $0.008 if the same tokens ran on Claude Haiku 5.5.

## Company profiles
`profiles/` holds three real small facilities contractors, reconstructed from their public USAspending.gov award records: industry codes, places of performance, certifications as reported in USAspending, and past awards.
- Custom Lawn Service: landscaping in DC, Maryland and Virginia.
- Unique Cleaning Service: janitorial; service-disabled veteran-owned; nationwide.
- Brown Point Facility Management: maintenance; women-owned; nationwide.

The companies are not affiliated with this project and did not provide or review their profiles.

The hours-saved estimate used in the pitch is in [hours_estimate.md](hours_estimate.md). Every failure seen in testing, with its cause and fix, is in [../eval/failure_log.md](../eval/failure_log.md).
