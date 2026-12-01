"""Evaluation harness. Results go to eval/results/.

    python eval/run_eval.py citations RUN_DIR      # citation validity (code) + support (model judge) for a run's memos
    python eval/run_eval.py cost RUN_DIR           # cost and latency per investigated opportunity
    python eval/run_eval.py baseline RUN_DIR       # rules + ranking alone vs. the agent's picks (no model needed)
    python eval/run_eval.py decisions RUN_DIR      # agreement between agent recommendations and the owner's decisions
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bidscout import agent, config, llm  # noqa: E402
from bidscout.schemas import Verdict  # noqa: E402

HERE = Path(__file__).parent
RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)


JUDGE_SYSTEM = """You check whether cited evidence supports a claim in a bid memo.
Answer yes if the evidence clearly states it, partial if it supports only part, no otherwise. Judge only from the evidence."""


def eval_citations(run_dir: str):
    run = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))
    ledger = llm.Ledger(path=RESULTS / "judge_llm_calls.jsonl")
    rows = []
    for r in run["results"]:
        if not r.get("memo"):
            continue
        chunks = {c["chunk_id"]: c["text"] for c in r["chunks"]}
        awards_by_id = {f"AWARD:{a['Award ID']}": a for a in r.get("awards", [])}
        profile = json.dumps(run["summary"]["profile"])
        for c in r["citations"]:
            row = {"notice_id": r["notice"]["notice_id"], **c}
            if c["status"] == "ok":
                ev = [chunks.get(i) or (profile if i == "PROFILE" else None) or
                      (json.dumps(agent.notice_fields(r["notice"]), default=str) if i == "NOTICE" else None) or json.dumps({k: awards_by_id[i].get(k) for k in
                      ("Recipient Name", "Award Amount", "Awarding Sub Agency", "Start Date", "End Date", "Description")})
                      for i in c["citations"]]
                v = llm.parse(Verdict, JUDGE_SYSTEM, f"CLAIM: {c['claim']}\n\nEVIDENCE:\n" + "\n---\n".join(ev),
                              model=config.JUDGE_MODEL, ledger=ledger, step="judge", max_tokens=2000)
                row.update(judge=v.supported, judge_explanation=v.explanation)
            rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(RESULTS / "citation_detail.csv", index=False)
    print("citation status:\n", df["status"].value_counts(normalize=True).round(3).to_string())
    if "judge" in df:
        print("judge verdicts (valid citations only):\n", df["judge"].value_counts(normalize=True).round(3).to_string())
    print(f"judge cost ${ledger.total_cost:.4f}")


def eval_cost(run_dir: str):
    calls = pd.read_json(Path(run_dir) / "llm_calls.jsonl", lines=True)
    if "api_equiv_usd" not in calls:
        calls["api_equiv_usd"] = 0.0
    per = calls.groupby("notice_id").agg(cost_usd=("cost_usd", "sum"), api_equiv_usd=("api_equiv_usd", "sum"),
                                         seconds=("seconds", "sum"),
                                         calls=("step", "count"))
    inv_ids = calls[calls["step"] == "investigate"]["notice_id"].unique()
    print("per investigated opportunity:\n", per.loc[per.index.isin(inv_ids)].describe().round(4).to_string())
    print("\nby step:\n", calls.groupby("step")[["cost_usd", "api_equiv_usd", "seconds"]].sum().round(4).to_string())
    per.to_csv(RESULTS / "cost_per_notice.csv")


def eval_baseline(run_dir: str):
    """Rules + ranking alone vs. the agent: which notices would get the investigation slots without model triage."""
    run = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))
    t = pd.DataFrame(run["triage"])
    agent_ids = [r["notice"]["notice_id"] for r in run["results"]]
    rules = t.sort_values("similarity", ascending=False).head(len(agent_ids))
    rules["agent_investigated"] = rules["notice_id"].isin(agent_ids)
    print(rules[["title", "agent_investigated", "decision", "work_location", "disqualifiers"]].to_string(index=False))
    print(f"\n{rules['agent_investigated'].sum()} of {len(rules)} rules-only picks also investigated by the agent")


def eval_decisions(run_dir: str):
    p = Path(run_dir) / "decisions.json"
    if not p.exists():
        print("no decisions recorded in the app yet"); return
    d = pd.DataFrame(json.loads(p.read_text())).T
    d = d[d["decision"] != "pending"]
    print(pd.crosstab(d["agent_recommendation"], d["decision"]).to_string())
    print("\nowner says agent was right:\n", d["agent_correct"].value_counts().to_string())


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"citations": lambda: eval_citations(sys.argv[2]), "cost": lambda: eval_cost(sys.argv[2]),
     "baseline": lambda: eval_baseline(sys.argv[2]), "decisions": lambda: eval_decisions(sys.argv[2])}[cmd]()
