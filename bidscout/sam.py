"""SAM.gov contract opportunities: ingestion, storage and document access.

Primary feed is SAM.gov's public nightly bulk file (no API key, ~200 MB).
The rate-limited SAM.gov API (about 10 calls/day without a SAM role) is used only
optionally, to fetch solicitation attachments for a handful of shortlisted notices.
"""
from __future__ import annotations

import re
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from . import config

# Bulk-file column -> our column name
COLUMNS = {
    "NoticeId": "notice_id",
    "Title": "title",
    "Sol#": "solicitation_number",
    "Department/Ind.Agency": "department",
    "CGAC": "cgac",
    "Sub-Tier": "sub_tier",
    "Office": "office",
    "PostedDate": "posted_date",
    "Type": "notice_type",
    "BaseType": "base_type",
    "SetASideCode": "set_aside_code",
    "SetASide": "set_aside",
    "ResponseDeadLine": "response_deadline",
    "NaicsCode": "naics",
    "ClassificationCode": "psc",
    "PopCity": "pop_city",
    "PopState": "pop_state",
    "PopCountry": "pop_country",
    "Active": "active",
    "PrimaryContactFullname": "contact_name",
    "PrimaryContactEmail": "contact_email",
    "Link": "link",
    "Description": "description",
}

# Notice types a contractor can still act on. Award notices, justifications etc. are dropped.
ACTIONABLE_TYPES = {
    "Solicitation",
    "Combined Synopsis/Solicitation",
    "Presolicitation",
    "Sources Sought",
}
# The latest version of a still-open notice may also be an amendment (which escalates via n_versions).
OPEN_LATEST_TYPES = ACTIONABLE_TYPES | {"Modification/Amendment/Cancel"}


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=COLUMNS)[list(COLUMNS.values())]
    df = df[(df["active"] == "Yes") & (df["base_type"].isin(ACTIONABLE_TYPES))].copy()
    df["naics"] = df["naics"].fillna("").astype(str).str.replace(r"\.0$", "", regex=True)
    df["cgac"] = df["cgac"].fillna("").astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(3)
    df["description"] = df["description"].fillna("").astype(str)
    return df


def _dedupe(df: pd.DataFrame) -> pd.DataFrame:
    """Amendments and re-posts appear as separate notices. Keep the latest version, count the versions."""
    key = df["solicitation_number"].fillna("").str.strip().str.upper()
    key = key.where(key != "", df["notice_id"])  # no solicitation number -> treat as unique
    df = df.assign(_key=key + "|" + df["department"].fillna("")).sort_values("posted_date")
    df["n_versions"] = df.groupby("_key")["notice_id"].transform("count")
    df = df.drop_duplicates("_key", keep="last").drop(columns="_key")
    # The *latest* version decides whether a notice is still open (base_type is the original type)
    return df[df["notice_type"].isin(OPEN_LATEST_TYPES)]


def ingest_bulk_csv(csv_path: Path | None = None, db_path: Path = config.NOTICES_DB) -> int:
    """Download (or read) the bulk file, keep active actionable notices, store in SQLite.

    The raw ~200 MB file is streamed to a temp file and deleted afterwards so it
    does not land in a synced folder.
    """
    tmp = None
    if csv_path is None:
        tmp = Path(tempfile.gettempdir()) / "ContractOpportunitiesFullCSV.csv"
        with requests.get(config.SAM_BULK_CSV_URL, stream=True, timeout=600) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for block in r.iter_content(chunk_size=1 << 20):
                    f.write(block)
        csv_path = tmp

    frames = []
    for chunk in pd.read_csv(csv_path, dtype=str, chunksize=50_000,
                             encoding="utf-8", encoding_errors="replace"):
        frames.append(_clean(chunk))
    df = _dedupe(pd.concat(frames, ignore_index=True))
    with sqlite3.connect(db_path) as con:
        df.to_sql("notices", con, if_exists="replace", index=False)
        con.execute("CREATE INDEX IF NOT EXISTS ix_naics ON notices(naics)")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_id ON notices(notice_id)")
    if tmp is not None:
        tmp.unlink(missing_ok=True)
    return len(df)


def load_notices() -> pd.DataFrame:
    """All stored notices. Falls back to the committed demo sample when no bulk ingest has run."""
    if config.NOTICES_DB.exists():
        with sqlite3.connect(config.NOTICES_DB) as con:
            return pd.read_sql("SELECT * FROM notices", con).fillna("")
    return pd.read_csv(config.DEMO_DIR / "notices_demo.csv", dtype=str).fillna("")


def get_notice(notice_id: str, notices: pd.DataFrame | None = None) -> dict | None:
    df = notices if notices is not None else load_notices()
    hit = df[df["notice_id"] == notice_id]
    return None if hit.empty else hit.iloc[0].to_dict()


def parse_deadline(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def today() -> datetime:
    """Current time, or the pinned BIDSCOUT_AS_OF date for reproducible demo runs."""
    as_of = config.AS_OF
    snapshot = config.DEMO_DIR / "as_of.txt"
    if not as_of and not config.NOTICES_DB.exists() and snapshot.exists():
        as_of = snapshot.read_text().strip()  # demo mode: freeze time at the sample's snapshot date
    if as_of:
        return datetime.fromisoformat(as_of).replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def days_to_deadline(value: str, now: datetime | None = None) -> float | None:
    dt = parse_deadline(value)
    if dt is None:
        return None
    now = now or today()
    return (dt - now).total_seconds() / 86400


# --- Documents and citation chunks -----------------------------------------

def _attachment_text(notice_id: str) -> list[tuple[str, str]]:
    """Text of any files placed in data/attachments/<notice_id>/ (PDF, DOCX, TXT)."""
    folder = config.ATTACH_DIR / notice_id
    docs = []
    if not folder.exists():
        return docs
    for p in sorted(folder.iterdir()):
        try:
            if p.suffix.lower() == ".pdf":
                from pypdf import PdfReader
                pages = PdfReader(str(p)).pages
                for i, page in enumerate(pages, 1):
                    docs.append((f"{p.name} p.{i}", page.extract_text() or ""))
            elif p.suffix.lower() == ".docx":
                import docx
                docs.append((p.name, "\n".join(par.text for par in docx.Document(str(p)).paragraphs)))
            elif p.suffix.lower() in (".txt", ".md"):
                docs.append((p.name, p.read_text(encoding="utf-8", errors="replace")))
        except Exception as e:  # unreadable scans are a known failure mode: record, don't crash
            docs.append((p.name, f"[UNREADABLE FILE: {type(e).__name__}]"))
    return docs


def chunk_text(text: str, max_chars: int = 900) -> list[str]:
    """Split on sentence boundaries into chunks of about max_chars."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    sentences = re.split(r"(?<=[.;:!?])\s+", text)
    chunks, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > max_chars:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def notice_chunks(notice: dict) -> list[dict]:
    """Citable chunks for one notice: the posted description plus any attachments.

    Chunk ids (C1, C2, ...) are what the memo and compliance matrix cite.
    """
    sources = [("SAM.gov notice description", notice.get("description", ""))]
    sources += _attachment_text(notice["notice_id"])
    out, n = [], 0
    for source, text in sources:
        for c in chunk_text(text):
            n += 1
            out.append({"chunk_id": f"C{n}", "source": source, "text": c})
    return out


def has_attachments(notice_id: str) -> bool:
    folder = config.ATTACH_DIR / notice_id
    return folder.exists() and any(folder.iterdir())


def fetch_attachments_via_api(notice_id: str, posted_date: str) -> list[Path]:
    """Optional: download attachments with a SAM.gov public API key (costs 1+ of ~10 daily calls).

    Without a key, download files by hand from the notice's SAM.gov page into
    data/attachments/<notice_id>/ -- the pipeline picks them up either way.
    """
    if not config.SAM_API_KEY:
        raise RuntimeError("SAM_API_KEY not set; place attachment files manually instead.")
    day = datetime.fromisoformat(posted_date[:10]).strftime("%m/%d/%Y")
    r = requests.get(
        "https://api.sam.gov/opportunities/v2/search",
        params={"api_key": config.SAM_API_KEY, "noticeid": notice_id,
                "postedFrom": day, "postedTo": day, "limit": 1},
        timeout=60,
    )
    r.raise_for_status()
    opps = r.json().get("opportunitiesData", [])
    links = opps[0].get("resourceLinks") or [] if opps else []
    folder = config.ATTACH_DIR / notice_id
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for i, url in enumerate(links, 1):
        f = requests.get(url, params={"api_key": config.SAM_API_KEY}, timeout=120)
        if not f.ok:
            continue
        name = re.findall(r'filename="?([^";]+)', f.headers.get("Content-Disposition", ""))
        path = folder / (Path(name[0]).name if name else f"attachment_{i}")
        path.write_bytes(f.content)
        saved.append(path)
    return saved
