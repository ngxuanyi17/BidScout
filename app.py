"""BidScout reviewer app:  streamlit run app.py

The owner reviews what the agent prepared and records a decision. Nothing is sent or submitted from here.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from bidscout import awards, config, llm, workflow

st.set_page_config(page_title="BidScout", layout="wide")


def load_run(run_dir: Path) -> dict:
    return json.loads((run_dir / "run.json").read_text(encoding="utf-8"))


def decisions_path(run_dir: Path) -> Path:
    return run_dir / "decisions.json"


def load_decisions(run_dir: Path) -> dict:
    p = decisions_path(run_dir)
    return json.loads(p.read_text()) if p.exists() else {}


# ------------------------------------------------------------------ sidebar
st.sidebar.title("BidScout")
st.sidebar.caption("Weekly bid/no-bid agent for small federal contractors")
profiles = sorted(config.PROFILES_DIR.glob("*.json"))
profile_path = st.sidebar.selectbox("Company profile", profiles, format_func=lambda p: p.stem)
ready, backend_msg = llm.status()
st.sidebar.write(f"Model: `{config.CHEAP_MODEL}` ({'local, free' if config.BACKEND == 'ollama' else 'Anthropic API'})  \n"
                 f"Status: {backend_msg}  \n"
                 f"Data: {'ingested SAM.gov file' if config.NOTICES_DB.exists() else 'demo sample'}"
                 + (f"  \nAs-of date: {config.AS_OF}" if config.AS_OF else ""))
top_n = st.sidebar.slider("Opportunities to investigate", 1, 10, config.INVESTIGATE_TOP_N)
if config.BACKEND == "ollama":
    st.sidebar.caption("A local model on a laptop CPU takes a few minutes per opportunity. "
                       "In practice this runs overnight as a weekly batch.")
if st.sidebar.button("Run weekly workflow", type="primary", disabled=not ready):
    with st.status("Running monitor -> triage -> investigate -> brief ...", expanded=True) as status:
        run_dir = workflow.run(profile_path, top_n=top_n, log=st.write)
        status.update(label=f"Done: {run_dir.name}", state="complete")

# Your own runs (data/runs, not committed) plus the committed example run(s) in examples/
run_dirs = [d for base in (config.RUNS_DIR, config.ROOT / "examples") if base.exists()
            for d in base.iterdir() if (d / "run.json").exists()]
runs = sorted(run_dirs, key=lambda d: d.name, reverse=True)
if not runs:
    st.info(f"No runs yet. {'' if ready else backend_msg + '. '}Then click **Run weekly workflow**, "
            "or run `python run_pipeline.py run profiles/<profile>.json` from a terminal.")
    st.stop()
run_dir = st.sidebar.selectbox("Run", runs, format_func=lambda d: f"{d.name} (example)" if d.parent.name == "examples" else d.name)
data = load_run(run_dir)
summary, results = data["summary"], data["results"]
decisions = load_decisions(run_dir)

tab_digest, tab_memo, tab_matrix, tab_comp, tab_trace = st.tabs(
    ["Digest", "Bid memo", "Compliance matrix", "Competitors", "Agent trace & cost"])

# ------------------------------------------------------------------ digest
with tab_digest:
    st.header(summary["profile"]["name"])
    c = st.columns(4)
    c[0].metric("Active notices scanned", f"{summary['n_notices']:,}")
    c[1].metric("Shortlisted for triage", summary.get("n_shortlisted", 0))
    c[2].metric("Investigated", summary.get("n_investigated", 0))
    c[3].metric("Model cost", f"${summary.get('cost_usd', 0):.3f}",
                help=f"{summary.get('model', '')} on {summary.get('backend', '')}; "
                     f"model time {summary.get('model_seconds', 0) / 60:.1f} min; same tokens on "
                     f"{config.REFERENCE_MODEL} API ≈ ${summary.get('api_equiv_usd', 0):.3f}")
    if summary.get("filter_counts"):
        st.subheader("Why notices were screened out (rules, no AI)")
        st.bar_chart(pd.Series(summary["filter_counts"]).sort_values(ascending=False))
    st.subheader("Recommendations")
    rows = []
    for r in results:
        m = r.get("memo") or {}
        rows.append({"title": r["notice"]["title"], "due": r["notice"]["response_deadline"][:10],
                     "recommendation": m.get("recommendation", "error"), "confidence": m.get("confidence"),
                     "fit": m.get("fit_score"), "escalations": len(r.get("escalations", [])),
                     "your decision": decisions.get(r["notice"]["notice_id"], {}).get("decision", "pending")})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.subheader("Triage of the shortlist")
    st.dataframe(pd.DataFrame(data["triage"])[["title", "decision", "fit_score", "similarity", "reasons", "disqualifiers"]],
                 width="stretch", hide_index=True)
    st.subheader("Digest email (draft, not sent)")
    st.code(summary.get("digest", ""), language=None)
    for f in ("digest_draft.eml", "deadlines.ics"):
        if (run_dir / f).exists():
            st.download_button(f"Download {f}", (run_dir / f).read_bytes(), file_name=f)

# ------------------------------------------------------------------ memo + approval gate
ok = [r for r in results if r.get("memo")]
pick = None
if ok:
    pick = st.sidebar.selectbox("Opportunity", range(len(ok)), format_func=lambda i: ok[i]["notice"]["title"][:60])
with tab_memo:
    if pick is None:
        st.warning("No completed memos in this run.")
    else:
        r = ok[pick]
        nid = r["notice"]["notice_id"]
        for e in r.get("escalations", []):
            st.warning(e)
        memo_file = run_dir / f"memo_{nid}.md"
        st.markdown(memo_file.read_text(encoding="utf-8"))
        st.download_button("Download memo (.md)", memo_file.read_bytes(), file_name=memo_file.name)
        st.divider()
        st.subheader("Your decision")
        prev = decisions.get(nid, {})
        choice = st.radio("Decision", ["pending", "bid", "no_bid", "need_more_info"], horizontal=True,
                          index=["pending", "bid", "no_bid", "need_more_info"].index(prev.get("decision", "pending")))
        agree = st.radio("Was the agent's recommendation right?", ["not sure", "yes", "no"], horizontal=True,
                         index=["not sure", "yes", "no"].index(prev.get("agent_correct", "not sure")))
        note = st.text_area("Note (what the agent missed or got wrong)", prev.get("note", ""))
        if st.button("Save decision"):
            decisions[nid] = {"decision": choice, "agent_correct": agree, "note": note,
                              "agent_recommendation": r["memo"]["recommendation"]}
            decisions_path(run_dir).write_text(json.dumps(decisions, indent=1))
            st.success("Saved. Decisions feed the evaluation (eval/run_eval.py).")

# ------------------------------------------------------------------ compliance matrix
with tab_matrix:
    if pick is not None:
        r = ok[pick]
        df = pd.DataFrame(r.get("requirements", []))
        if df.empty:
            st.info("No requirements extracted (the notice text may be a short synopsis; add attachments).")
        else:
            v = df["verified"].mean()
            st.caption(f"{len(df)} requirements, {v:.0%} quote-verified against the source text. "
                       "Unverified rows need a human check.")
            st.dataframe(df[["req_id", "quote", "chunk_id", "category", "proposal_section", "mandatory", "verified"]],
                         width="stretch", hide_index=True)
            x = run_dir / f"compliance_{r['notice']['notice_id']}.xlsx"
            if x.exists():
                st.download_button("Download compliance matrix (.xlsx)", x.read_bytes(), file_name=x.name)
        with st.expander("Source chunks the agent could cite"):
            for c in r.get("chunks", []):
                st.markdown(f"**{c['chunk_id']}** ({c['source']}): {c['text']}")

# ------------------------------------------------------------------ competitors
with tab_comp:
    if pick is not None:
        r = ok[pick]
        aw = pd.DataFrame(r.get("awards", []))
        if aw.empty:
            st.info("The agent retrieved no comparable awards.")
        else:
            s = awards.summarize_awards(r["awards"])
            c = st.columns(3)
            c[0].metric("Comparable awards", s["n_awards"])
            c[1].metric("Median award", f"${s['median_award']:,.0f}")
            c[2].metric("Top winner's share", f"{s['share_top_winner']:.0%}")
            top = pd.DataFrame(s["top_recipients"]).set_index("recipient")["total"]
            st.bar_chart(top)
            st.dataframe(aw[["Award ID", "Recipient Name", "Award Amount", "Awarding Sub Agency", "Start Date",
                             "End Date", "Description", "url"]], width="stretch", hide_index=True,
                         column_config={"url": st.column_config.LinkColumn("USAspending")})

# ------------------------------------------------------------------ trace and cost
with tab_trace:
    if pick is not None:
        st.subheader("Tool calls made by the agent")
        st.dataframe(pd.DataFrame(ok[pick].get("tool_trace", [])), width="stretch", hide_index=True)
        with st.expander("Agent research notes"):
            st.markdown(ok[pick].get("notes", ""))
        cites = pd.DataFrame(ok[pick].get("citations", []))
        if not cites.empty:
            st.subheader("Citation check")
            st.dataframe(cites, width="stretch", hide_index=True)
    log = run_dir / "llm_calls.jsonl"
    if log.exists():
        calls = pd.read_json(log, lines=True)
        st.subheader("Model calls in this run")
        st.dataframe(calls.groupby("step")[["input_tokens", "output_tokens", "cost_usd", "api_equiv_usd", "seconds"]].sum(),
                     width="stretch")
    errs = [r for r in results if r.get("error")]
    for r in errs:
        st.error(f"{r['notice']['title']}: {r['error']}")
