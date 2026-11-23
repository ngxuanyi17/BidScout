"""Act step: drafts only. Nothing is sent or submitted; a human approves every output."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

from . import sam
from .schemas import BidMemo


def _cite(c: list[str]) -> str:
    return f" [{', '.join(c)}]" if c else " [uncited]"


def memo_markdown(notice: dict, memo: BidMemo, citation_rows: list[dict], escalations: list[str]) -> str:
    lines = [
        f"# {notice['title']}",
        f"**Recommendation:** {memo.recommendation.replace('_', ' ').upper()} (confidence: {memo.confidence}, fit {memo.fit_score}/5)  ",
        f"**Agency:** {notice['department']} / {notice['office']}  ",
        f"**Solicitation:** {notice['solicitation_number']} | **Type:** {notice['notice_type']} | **NAICS:** {notice['naics']} | "
        f"**Set-aside:** {notice['set_aside'] or 'none'}  ",
        f"**Response deadline:** {notice['response_deadline']}  ",
        f"**SAM.gov:** {notice['link']}",
        "", "> DRAFT prepared by BidScout for human review. Verify against the solicitation before deciding.", "",
        "## Summary", memo.summary, "",
    ]
    if escalations:
        lines += ["## Needs your attention"] + [f"- {e}" for e in escalations] + [""]
    for title, items in (("Key facts", memo.key_facts), ("Why", memo.reasons), ("Risks", memo.risks),
                         ("Competitive landscape", memo.competitor_view)):
        lines += [f"## {title}"] + [f"- {c.text}{_cite(c.citations)}" for c in items] + [""]
    lines += ["## Draft questions for the contracting officer"] + \
             [f"{i}. {q}" for i, q in enumerate(memo.questions_for_contracting_officer, 1)] + [""]
    lines += ["## Not verified"] + [f"- {m}" for m in memo.missing_information] + [""]
    bad = [r for r in citation_rows if r["status"] != "ok"]
    if bad:
        lines += ["## Citation check failures"] + [f"- ({r['status']}) {r['claim']}" for r in bad]
    return "\n".join(lines)


def compliance_matrix_xlsx(reqs: list[dict], path: Path) -> None:
    cols = ["req_id", "quote", "chunk_id", "category", "proposal_section", "mandatory", "verified", "owner", "status"]
    df = pd.DataFrame(reqs or [], columns=[c for c in cols if c not in ("owner", "status")])
    df["owner"], df["status"] = "", "open"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        df[cols].to_excel(xw, index=False, sheet_name="Compliance matrix")
        ws = xw.sheets["Compliance matrix"]
        for col, width in zip("ABCDEFGHI", (7, 90, 9, 16, 30, 10, 9, 14, 10)):
            ws.column_dimensions[col].width = width


def deadline_ics(notices: list[dict], path: Path) -> None:
    """Calendar file with each response deadline plus a reminder 3 days before."""
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ev = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//BidScout//EN"]
    for n in notices:
        dt = sam.parse_deadline(n["response_deadline"])
        if not dt:
            continue
        for label, when in (("DUE", dt), ("3 days to deadline", dt - timedelta(days=3))):
            stamp = when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            ev += ["BEGIN:VEVENT", f"UID:{n['notice_id']}-{label.replace(' ', '')}@bidscout", f"DTSTAMP:{now}",
                   f"DTSTART:{stamp}", f"SUMMARY:[{label}] {n['title'][:120]}", f"URL:{n['link']}", "END:VEVENT"]
    ev.append("END:VCALENDAR")
    path.write_text("\r\n".join(ev), encoding="utf-8")


def digest_email(profile_name: str, results: list[dict], run_cost: float, path: Path) -> str:
    """Weekly digest saved as an .eml draft for the owner. Never sent automatically."""
    lines = [f"BidScout weekly digest for {profile_name}", ""]
    for r in results:
        m = r.get("memo")
        rec = m["recommendation"].replace("_", " ").upper() if m else "ERROR"
        lines.append(f"- [{rec}] {r['notice']['title']} (due {r['notice']['response_deadline'][:10]})")
        for e in r.get("escalations", []):
            lines.append(f"    ! {e}")
    lines += ["", f"Model cost for this run: ${run_cost:.3f} (a local model costs $0)", "Open the BidScout app to review memos and approve decisions."]
    body = "\n".join(lines)
    msg = EmailMessage()
    msg["Subject"] = f"BidScout: {len(results)} opportunities reviewed"
    msg["To"] = "owner@example.com"
    msg["X-Unsent"] = "1"
    msg.set_content(body)
    path.write_bytes(bytes(msg))
    return body
