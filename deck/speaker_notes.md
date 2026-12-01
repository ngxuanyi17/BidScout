# BidScout Pitch Deck: speaker notes

## 1. BidScout

BidScout is built for one customer: the owner of a small facilities services company that sells to the federal government, such as a janitorial, landscaping or building-maintenance firm. Every week that owner decides which government contracts are worth bidding on. The agent does the reading and research overnight, so the owner spends time only on bids they can win.

## 2. Small facilities firms must chase many small, fast-moving contracts

Facilities services is a volume business in federal contracting. Small businesses won over sixteen thousand janitorial, landscaping and facilities-support contracts in fiscal 2026, and the median award was only about thirty-three thousand dollars. So a small firm has to bid often. For the three real firms we profiled, 110 to 240 new notices a week fall in their industry codes, and one in seven notices has no description at all. Doing this properly by hand would take 15 to 30 hours a week; in practice owners skim and miss things.

## 3. About 15 hours a week today, about 4.5 with BidScout

This is our estimate of weekly bid/no-bid work for a regional landscaping firm, Custom Lawn Service, using the notice volume we measured for its industry codes. By hand, finding, screening and researching two serious opportunities takes about fifteen hours a week. With BidScout the owner reads a digest and two memos and checks the compliance matrices, about four and a half hours. The per-task times come from published guides, which are written by tool vendors, so the pilot needs to measure the real numbers.

## 4. One weekly run, eight steps

This is the agentic workflow. The order of steps is fixed; the model only makes decisions inside a step. Cheap rules and statistics cut thirty thousand notices to about ten before any model runs. In the investigate step the agent chooses its own tool calls: reading and searching the notice, pulling past awards from USAspending, and checking the company profile, with a hard budget of eight calls. Code checks the output, and the owner makes every final decision.

## 5. Built so you can trust a small model

Four design choices make a small, free model usable for a decision that matters. First, we never ask the model for a judgment we can compute: it answers narrow factual questions and rules make the call. Second, every claim in a memo must cite a passage or award the agent actually retrieved, and code checks that. Third, everything is a draft that the owner approves. Fourth, it runs on the owner’s own laptop for free, so their data never leaves the machine.

## 6. 27,886 notices to 3 memos in 29 minutes, for $0

This is a live run for a real small landscaping firm, Custom Lawn Service in Bowie, Maryland, using a profile we built from its public federal award history. Rules cut almost 28,000 open notices to 45 it could bid on; the model screened the top 10 and skipped six outside its region, all with a blank location field the rules could not use; of the four that fit, the agent investigated the top three. It recommended bidding on one and flagged two for human review. It took 29 minutes on a laptop and cost nothing. Across this firm and two more we ran on December 1, 74 of 80 memo claims cited a source the agent really read. But a second check found many cited the wrong passage, for example a deadline cited to the scope text. We made the notice’s own fields citable, and on the same six notices, claims whose source doesn’t back them dropped from 27 to 9.

## 7. Example memo: invasive plant treatment, Colonial National Historical Park

Here is what the owner receives. For an invasive-plant treatment job at Colonial National Historical Park, the memo recommends bidding: the scope fits, it is a small-business set-aside, and the deadline is two weeks out. It gives a price check from recent comparable Interior Department awards, a median of about twenty-six thousand dollars, and flags what to verify. It even worked out that “COLO” in the title meant the park in Yorktown. But it has gaps. Every claim cites a real source, yet only three of the ten sources clearly say the claim, and its price range drops the largest award it found. It also could not identify the incumbent or read the attachments, so the owner still needs to check the park’s cultural-resource rules.

## 8. Where it fails, and what we did

We logged every failure we saw: twenty in all. Five matter most to an owner. The model invented citations when a notice had no text; our code check caught all nine and escalated them. More subtly, it often cited a real passage that doesn’t say the claim, such as a deadline cited to the scope text; we made the notice’s own fields citable, and on the same six notices those unbacked claims fell from 27 to 9. The agent researched a contract that had already been awarded, and another from 2018 with no deadline; the filter now drops both kinds. Our competitor price statistics were inflated because they used the largest past awards; they now use the most recent ones. And the model can guess the wrong location when the field is blank; every memo with a blank location now flags the model’s guess for the owner to confirm. One failure is still open: in our latest runs it recommended bidding on all six notices, so its recommendations are not yet calibrated.

## 9. What it’s worth to you

For a regional firm like Custom Lawn Service, we estimate about ten hours a week back. Firms that bid nationwide see two to four times more eligible notices, so the savings are larger, fifteen to twenty-five hours, although in reality those firms simply cannot screen everything today. The time saved is enough to take about two more opportunities a week to a full bid decision, which matters in a market where the median award is small and firms win by bidding often. And it costs nothing to run.

## 10. Run a six-week shadow pilot with one small facilities contractor

We recommend a six-week shadow pilot with one small facilities contractor. BidScout runs alongside the current process; the owner records every decision and the hours spent, and we log every miss. At week six we decide on three measures: at least eight hours back per week, zero missed mandatory requirements, and agreement with eight in ten recommendations. Before scaling, we would add attachment reading, check guessed locations against a list of place names, and fix the agent’s habit of recommending bid on everything. The main risk is an owner trusting a draft too much, so unchecked facts stay flagged, every memo links to the notice on SAM.gov, and nothing is submitted without the owner.
