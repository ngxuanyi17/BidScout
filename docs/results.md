# Results so far

Development runs on a fictional profile, then live runs for three real firms. Each run is checked automatically: citation validity, quote verification, time and cost. Triage precision/recall needs ground-truth labels, which we don't have; the proposed pilot measures agreement with the owner's decisions instead. Every run used Qwen3 4B Instruct at $0 model cost: on a laptop processor (Intel Core 7 150U, 16 GB, no graphics card) up to Nov 23, then on a Google Colab T4 GPU.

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

## Three real firms (Custom Lawn, Nov 23; Brown Point and Unique Cleaning, Dec 1)
Same code and model; the Dec 1 runs ran on a Colab GPU, so their times aren't comparable with the laptop run. Output: `examples/`.

| | Custom Lawn (landscaping, DC/MD/VA) | Brown Point (facilities O&M, nationwide) | Unique Cleaning (janitorial, nationwide) |
|---|---|---|---|
| Funnel | 27,886 → 45 → 10 → 4 investigate → 3 | 28,071 → 166 → 10 → 6 → 3 | 28,071 → 72 → 10 → 8 → 3 |
| Recommendations | 1 bid, 2 needs human review | 3 bid (medium) | 3 bid (medium) |
| Claims passing the code citation check | 24 of 26 | 25 of 26 | 25 of 28 |
| Of those, supported per model judge (yes / partly / no) | 5 / 4 / 15 | 15 / 3 / 7 | 8 / 4 / 13 |
| Model time; API-equivalent cost on Claude Haiku 5.5 | 28.7 min; $0.008 | 5.2 min; $0.011 | 2.0 min; $0.008 |

**Citations.** 74 of 80 claims cite a source the agent actually retrieved, but a model judge (`python eval/run_eval.py citations`, Qwen3 4B) found only 28 of those 74 supported by the cited text, 11 partly and 35 not. We spot-checked 8 "not supported" verdicts and agreed with all 8. Most aren't false claims: notice fields such as the deadline or set-aside were cited to the description text, or a missing fact ("no incumbent found") was given a citation. Diagnosis and fix: failure #19.

**After the citation fix (failure #19).** We re-investigated the same notices with the fix (`examples/20261201-045*`). 6 of the 9 were still in SAM.gov's file, so this is a paired comparison on those 6, both judged by the same model judge:

| Same 6 notices, 62 claims each time | Before | After |
|---|---|---|
| Cites a real source and the judge says it supports the claim | 24 | 29 |
| Partly supported | 7 | 12 |
| **Cites a real source but doesn't support the claim: passes the code check unflagged** | **27** | **9** |
| Fails the code check, flagged to the owner | 4 | 12 |

The silent failures fell by two-thirds; 16 of the 62 claims now cite the notice fields (`NOTICE`). The flagged failures rose from 4 to 12: 8 are "missing information" statements (no incumbent, no attachments) that the model cited to its own research notes instead of moving them out of the claims, and the code rejects that, so the owner sees them. Caveats: 6 notices, one run each, judged by the same 4B model that wrote the memos; some notices may have been amended between runs.

**Rules alone vs. the agent** (`python eval/run_eval.py baseline <run_dir>`: the top 3 notices by rules and ranking alone, against the 3 the agent investigated). 2 of 3 picks overlap for every firm. Where they differ:
- Custom Lawn: rules alone would have investigated a grounds job in Klamath Falls, Oregon; the model skipped it as out of area.
- Unique Cleaning: rules alone would have investigated snow removal and landscaping, which the janitorial firm doesn't do; the model skipped it.
- Brown Point: the model swapped a current Huntsville, AL notice for a 2018 notice with no deadline (failure #18). The new stale-notice rule now drops that notice before triage.

**Other findings.** All 6 Dec 1 memos say "bid, medium confidence" (failure #20). Both nationwide profiles list no states, so the region rule had nothing to filter there; Custom Lawn is the only firm where the model's location check mattered.

## Company profiles
`profiles/` holds three real small facilities contractors, reconstructed from their public USAspending.gov award records: industry codes, places of performance, certifications as reported in USAspending, and past awards.
- Custom Lawn Service: landscaping in DC, Maryland and Virginia.
- Unique Cleaning Service: janitorial; service-disabled veteran-owned; nationwide.
- Brown Point Facility Management: maintenance; women-owned; nationwide.

The companies are not affiliated with this project and did not provide or review their profiles.

The hours-saved estimate used in the pitch is in [hours_estimate.md](hours_estimate.md). Every failure seen in testing, with its cause and fix, is in [../eval/failure_log.md](../eval/failure_log.md).
