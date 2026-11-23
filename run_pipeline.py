"""Command-line entry point.

    python run_pipeline.py ingest                        # download SAM.gov bulk file -> data/notices.sqlite
    python run_pipeline.py make-demo                     # write the small committed sample from the ingested data
    python run_pipeline.py run profiles/bluefin_it.json  # weekly workflow for one company
    python run_pipeline.py run profiles/bluefin_it.json --notices ID1 ID2   # investigate specific notices
    python run_pipeline.py fetch-attachments NOTICE_ID   # optional, needs SAM_API_KEY (about 10 calls/day)
"""
from __future__ import annotations

import argparse
import json
import sqlite3

import pandas as pd

from bidscout import config, sam, workflow


def make_demo(per_profile: int = 120, other: int = 120, seed: int = 7) -> None:
    with sqlite3.connect(config.NOTICES_DB) as con:
        df = pd.read_sql("SELECT * FROM notices", con)
    parts = []
    for p in config.PROFILES_DIR.glob("*.json"):
        prof = json.loads(p.read_text())
        pref = {c[:4] for c in prof["naics_codes"]}
        hit = df[df["naics"].str[:4].isin(pref)]
        parts.append(hit.sample(min(per_profile, len(hit)), random_state=seed))
    rest = df.drop(pd.concat(parts).index, errors="ignore")
    parts.append(rest.sample(min(other, len(rest)), random_state=seed))
    # always include every notice the team labeled, so the evaluation reproduces from the demo sample
    labeled = set()
    for f in (config.ROOT / "eval" / "labels").rglob("*.csv"):
        if "notice_id" in (cols := pd.read_csv(f, nrows=0).columns):
            labeled |= set(pd.read_csv(f, dtype=str, usecols=["notice_id"])["notice_id"])
        elif not f.stem.endswith("_chunks"):
            labeled.add(f.stem)  # requirements/<notice_id>.csv
    parts.append(df[df["notice_id"].isin(labeled)])
    demo = pd.concat(parts).drop_duplicates("notice_id")
    demo = demo.drop(columns=["contact_name", "contact_email"])  # keep the public sample free of personal contacts
    out = config.DEMO_DIR / "notices_demo.csv"
    config.DEMO_DIR.mkdir(parents=True, exist_ok=True)
    demo.to_csv(out, index=False)
    (config.DEMO_DIR / "as_of.txt").write_text(f"{sam.today():%Y-%m-%d}")
    print(f"wrote {len(demo)} notices to {out} (snapshot date {sam.today():%Y-%m-%d})")


def main() -> None:
    ap = argparse.ArgumentParser(description="BidScout: federal bid/no-bid agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest")
    sub.add_parser("make-demo")
    r = sub.add_parser("run")
    r.add_argument("profile")
    r.add_argument("--notices", nargs="*")
    r.add_argument("--top", type=int, default=config.INVESTIGATE_TOP_N)
    f = sub.add_parser("fetch-attachments")
    f.add_argument("notice_id")
    a = ap.parse_args()

    if a.cmd == "ingest":
        print(f"stored {sam.ingest_bulk_csv():,} active notices in {config.NOTICES_DB}")
    elif a.cmd == "make-demo":
        make_demo()
    elif a.cmd == "run":
        workflow.run(a.profile, notice_ids=a.notices, top_n=a.top)
    elif a.cmd == "fetch-attachments":
        n = sam.get_notice(a.notice_id)
        print(sam.fetch_attachments_via_api(a.notice_id, n["posted_date"]))


if __name__ == "__main__":
    main()
