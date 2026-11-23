"""Create the files your team labels by hand.

    python eval/make_label_sheets.py triage profiles/bluefin_it.json     # -> eval/labels/triage_<profile>.csv
    python eval/make_label_sheets.py requirements NOTICE_ID              # -> eval/labels/requirements/<id>.csv

Triage sheet: ~50 notices per profile, mixing the agent's top candidates, notices the rules screened
out (to measure what the filter wrongly drops) and random notices. Fill `label_fit` with 1 or 0.

Requirements sheet: the notice's citable chunks; under them, list every requirement you find
(one row each, chunk_id + verbatim text) -- this is the gold standard for the compliance matrix.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bidscout import retrieval, sam, workflow  # noqa: E402

LABELS = Path(__file__).parent / "labels"


def triage_sheet(profile_path: str, n_top: int = 30, n_dropped: int = 10, n_random: int = 10, seed: int = 1):
    prof = workflow.load_profile(profile_path)
    df = workflow.rule_filter(sam.load_notices(), prof)
    df["similarity"] = retrieval.rank_notices_for_profile(df, prof.capabilities + " " + " ".join(prof.past_performance))
    top = df[df["passed_filter"]].nlargest(n_top, "similarity")
    # dropped notices that look relevant are the interesting ones for filter recall
    dropped = df[~df["passed_filter"]].nlargest(n_dropped, "similarity")
    rest = df.drop(top.index.union(dropped.index))
    rnd = rest.sample(min(n_random, len(rest)), random_state=seed)
    out = pd.concat([top.assign(bucket="agent_top"), dropped.assign(bucket="rule_dropped"),
                     rnd.assign(bucket="random")]).sample(frac=1, random_state=seed)  # shuffle to blind labelers
    out["description_start"] = out["description"].str[:600]
    out["label_fit"], out["labeler"], out["label_note"] = "", "", ""
    path = LABELS / f"triage_{Path(profile_path).stem}.csv"
    out[["notice_id", "title", "naics", "set_aside", "response_deadline", "pop_state", "link", "description_start",
         "bucket", "label_fit", "labeler", "label_note"]].to_csv(path, index=False)
    print(f"wrote {len(out)} rows -> {path}  (the `bucket` column is for analysis; hide it while labeling)")


def requirements_sheet(notice_id: str):
    n = sam.get_notice(notice_id)
    chunks = pd.DataFrame(sam.notice_chunks(n))
    d = LABELS / "requirements"
    d.mkdir(parents=True, exist_ok=True)
    chunks.to_csv(d / f"{notice_id}_chunks.csv", index=False)
    gold = d / f"{notice_id}.csv"
    if not gold.exists():
        pd.DataFrame(columns=["chunk_id", "requirement_text", "labeler"]).to_csv(gold, index=False)
    print(f"read {d / (notice_id + '_chunks.csv')} and fill {gold}")


if __name__ == "__main__":
    LABELS.mkdir(exist_ok=True)
    kind, arg = sys.argv[1], sys.argv[2]
    triage_sheet(arg) if kind == "triage" else requirements_sheet(arg)
