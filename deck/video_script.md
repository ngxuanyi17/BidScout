# BidScout: 2-minute pitch video script

**Audience:** the owner of a small facilities services company that sells to the federal government.
**Length:** about 285 spoken words, which is 2:00 at a relaxed 145 words a minute.
**Speakers:** Xuan opens, Zuhayer runs the demo, Luola closes. Swap freely.

| Time | Speaker | On screen | Script |
|---|---|---|---|
| 0:00–0:12 | Xuan | Slide 1 (cover) | If you run a small janitorial, landscaping or building-maintenance company that sells to the federal government, this is for you. |
| 0:12–0:32 | Xuan | Slide 2 (problem), then slide 3 (hours table) | Every week, over a hundred new contract notices land in your industry on SAM.gov. Most are small (the median award is about thirty-three thousand dollars), so you have to bid often. Screening them properly takes about fifteen hours a week. Most owners don’t have that time, so they skim, and good contracts slip by. |
| 0:32–0:52 | Zuhayer | App: **Digest** tab (funnel numbers, triage table) | So we built BidScout, an AI agent that does this work overnight. Here’s a real run for Custom Lawn Service, a Maryland landscaping firm. It read almost twenty-eight thousand open notices, kept forty-five the firm can bid on, had a language model screen the top ten, and dropped six outside its region. |
| 0:52–1:15 | Zuhayer | App: **Bid memo** tab, Colonial Park memo; scroll slowly. Then a 2-second glance at the **Compliance matrix** tab | For the top three, the agent researched each one: it read the notice, pulled past awards and checked the company profile. On Monday the owner gets this: an invasive-plant job at Colonial National Historical Park. Recommendation: bid. Scope, set-aside, deadline, a price check from recent similar awards, and a list of what still needs checking. |
| 1:15–1:37 | Luola | Slide 5 (design choices) | Why trust it? The model answers factual questions, and clear rules make the call. Every claim must cite a source the agent actually read, and our code checks that. Nothing is sent without your approval. And it runs on your own laptop, for free. |
| 1:37–2:00 | Luola | Slide 9 (impact), then slide 10 (pilot) | We estimate it gives a regional firm about ten hours a week back, worth about twenty-five thousand dollars a year, and enough to take two more bids to a decision. We want to prove that in a six-week pilot alongside your current process. BidScout does the reading, so you can spend your bid hours on contracts you can win. |

## Before you record
- **Don’t run the workflow live.** A run takes about 30 minutes on a laptop. Record from the existing run instead.
- Start the app: `streamlit run app.py` from the repository folder. In the sidebar:
  - **Run:** `20261123-101903_custom_lawn_service`
  - **Opportunity:** `F--19636 COLO INVASIVES TREATMENT`
- Zoom the browser to about 125% so the memo text is readable on video. Hide bookmarks and other tabs.
- Open the PDF (`deck/BidScout_deck.pdf`) in full-screen for the slide segments.
- Record the voice first, then lay the screen clips over it. That makes hitting 2:00 much easier.

## If you run long, cut in this order
1. "and dropped six outside its region" (0:45)
2. The compliance matrix glance (1:13)
3. "And it runs on your own laptop, for free." (1:35). Keep it if your audience cares about cost or data privacy.

## Facts behind each line (in case a grader asks)
| Line | Source |
|---|---|
| Over a hundred new notices a week | Measured: 112/week in Custom Lawn’s industry codes, Nov 16–22, 2026 (`docs/hours_estimate.md`) |
| Median award about $33,000 | USAspending: small-business facilities contracts, fiscal 2026 |
| About fifteen hours a week | Estimate (slide 3, `docs/hours_estimate.md`); task times from vendor guides plus our assumptions |
| 27,886 → 45 → 10 → 3 notices; 6 out of area | Run `data/runs/20261123-101903_custom_lawn_service` |
| Colonial Park memo, "bid" | Same run; the memo's price check: median about $26K, range $5K–$74K (it left out a $182K award it found) |
| About ten hours a week back | Estimate, not measured; the pilot measures it |
| About $25,000 a year | 10.4 h × 50 weeks × $48.69/h, the BLS median wage for general and operations managers (`docs/hours_estimate.md`) |
