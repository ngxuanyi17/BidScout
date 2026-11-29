"""Evaluation harness. Results go to eval/results/.

    python eval/run_eval.py triage                 # precision/recall of each workflow stage vs. hand labels (+ ablation)
    python eval/run_eval.py matrix                 # compliance-matrix recall/precision vs. gold requirements
    python eval/run_eval.py citations RUN_DIR      # citation validity (rules) + support (model judge) for a run's memos
    python eval/run_eval.py cost RUN_DIR           # cost and latency per investigated opportunity
    python eval/run_eval.py decisions RUN_DIR      # agreement between agent recommendations and the owner's decisions

The model judge (citations) must itself be checked: label ~30 claims by hand in
eval/labels/judge_check.csv (claim, verdict_human) and report agreement before trusting it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bidscout import agent, config, llm, retrieval, sam, workflow  # noqa: E402
from bidscout.schemas import Verdict  # noqa: E402

HERE = Path(__file__).parent
LABELS, RESULTS = HERE / "labels", HERE / "results"
RESULTS.mkdir(exist_ok=True)


def prf(pred: pd.Series, gold: pd.Series) -> dict:
    tp = int((pred & gold).sum()); fp = int((pred & ~gold).sum()); fn = int((~pred & gold).sum())
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 3), "recall": round(r, 3),
            "f1": round(2 * p * r / (p + r), 3) if p == p and r == r and p + r else float("nan")}


def eval_triage():
    """Compares three variants on the same labeled notices -- this is the stage ablation."""
    rows = []
    for sheet in sorted(LABELS.glob("triage_*.csv")):
        lab = pd.read_csv(sheet, dtype=str)
        lab = lab[lab["label_fit"].isin(["0", "1"])]
        if lab.empty:
            print(f"skip {sheet.name}: no labels yet"); continue
        prof_path = config.PROFILES_DIR / (sheet.stem.removeprefix("triage_") + ".json")
        prof = workflow.load_profile(prof_path)
        notices = sam.load_notices()
        df = workflow.rule_filter(notices[notices["notice_id"].isin(lab["notice_id"])], prof)
        df["similarity"] = retrieval.rank_notices_for_profile(df, prof.capabilities + " " + " ".join(prof.past_performance))
        df = df.merge(lab[["notice_id", "label_fit"]], on="notice_id")
        gold = df["label_fit"] == "1"
        k = int(gold.sum()) or 1
        cutoff = df[df["passed_filter"]]["similarity"].nlargest(k).min() if df["passed_filter"].any() else 1
        variants = {"rules_only": df["passed_filter"],
                    "rules+similarity_topk": df["passed_filter"] & (df["similarity"] >= cutoff)}
        ledger = llm.Ledger(path=RESULTS / "triage_llm_calls.jsonl")
        llm_pred = []
        for _, n in df.iterrows():
            if not n["passed_filter"]:
                llm_pred.append(False); continue
            t = agent.triage(n.to_dict(), prof, ledger)
            llm_pred.append(t.decision == "investigate")
        variants["rules+llm_triage"] = pd.Series(llm_pred, index=df.index)
        for name, pred in variants.items():
            rows.append({"profile": prof_path.stem, "variant": name, "n": len(df), "positives": int(gold.sum()),
                         **prf(pred, gold)})
        df.assign(llm_investigate=llm_pred).to_csv(RESULTS / f"triage_detail_{prof_path.stem}.csv", index=False)
        print(f"{prof_path.stem}: triage cost ${ledger.total_cost:.4f}")
    out = pd.DataFrame(rows)
    out.to_csv(RESULTS / "triage_metrics.csv", index=False)
    print(out.to_string(index=False))


def eval_matrix(threshold: int = 80):
    rows, detail = [], []
    for gold_file in sorted((LABELS / "requirements").glob("*.csv")):
        if gold_file.stem.endswith("_chunks"):
            continue
        gold = pd.read_csv(gold_file).dropna(subset=["requirement_text"])
        if gold.empty:
            continue
        nid = gold_file.stem
        n = sam.get_notice(nid)
        inv = agent.Investigation(n, workflow.load_profile(next(config.PROFILES_DIR.glob("*.json"))))
        ledger = llm.Ledger(path=RESULTS / "matrix_llm_calls.jsonl")
        pred = agent.extract_requirements(inv, ledger)
        matched_gold = set()
        for p in pred:
            scores = [fuzz.token_set_ratio(p["quote"], g) for g in gold["requirement_text"]]
            best = max(range(len(scores)), key=scores.__getitem__) if scores else None
            hit = best is not None and scores[best] >= threshold
            if hit:
                matched_gold.add(best)
            detail.append({"notice_id": nid, "pred": p["quote"], "verified": p["verified"], "match": hit,
                           "best_gold": gold["requirement_text"].iloc[best] if best is not None else ""})
        tp = sum(d["match"] for d in detail if d["notice_id"] == nid)
        rows.append({"notice_id": nid, "gold": len(gold), "predicted": len(pred),
                     "precision": round(tp / len(pred), 3) if pred else float("nan"),
                     "recall": round(len(matched_gold) / len(gold), 3),
                     "quote_verified_rate": round(sum(p["verified"] for p in pred) / len(pred), 3) if pred else float("nan"),
                     "cost_usd": round(ledger.total_cost, 5)})
    pd.DataFrame(detail).to_csv(RESULTS / "matrix_detail.csv", index=False)
    out = pd.DataFrame(rows)
    out.to_csv(RESULTS / "matrix_metrics.csv", index=False)
    print(out.to_string(index=False) if not out.empty else "no gold requirement files yet")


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
                ev = [chunks.get(i) or (profile if i == "PROFILE" else None) or json.dumps({k: awards_by_id[i].get(k) for k in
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
    {"triage": lambda: eval_triage(), "matrix": lambda: eval_matrix(),
     "citations": lambda: eval_citations(sys.argv[2]), "cost": lambda: eval_cost(sys.argv[2]),
     "decisions": lambda: eval_decisions(sys.argv[2])}[cmd]()
