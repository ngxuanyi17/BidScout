"""USAspending.gov award history: who wins similar work, and at what price. No API key needed."""
from __future__ import annotations

import hashlib
import json
import statistics
import requests

from . import config, sam

CONTRACT_TYPES = ["A", "B", "C", "D"]  # definitive contracts, purchase orders, delivery orders, BPA calls
FIELDS = ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Awarding Sub Agency",
          "Start Date", "End Date", "Description", "generated_internal_id"]


def _cached_post(path: str, body: dict) -> dict:
    key = hashlib.sha256((path + json.dumps(body, sort_keys=True)).encode()).hexdigest()[:20]
    f = config.CACHE_DIR / f"usaspending_{key}.json"
    if f.exists():
        return json.loads(f.read_text())
    r = requests.post(f"{config.USASPENDING}{path}", json=body, timeout=60)
    r.raise_for_status()
    data = r.json()
    f.write_text(json.dumps(data))
    return data


def toptier_agency_name(cgac: str) -> str | None:
    """Map SAM.gov's CGAC code (e.g. '036') to USAspending's agency name (e.g. 'Department of Veterans Affairs')."""
    f = config.CACHE_DIR / "toptier_agencies.json"
    if f.exists():
        agencies = json.loads(f.read_text())
    else:
        agencies = requests.get(f"{config.USASPENDING}/references/toptier_agencies/", timeout=60).json()["results"]
        f.write_text(json.dumps(agencies))
    for a in agencies:
        if a.get("toptier_code") == cgac:
            return a["agency_name"]
    return None


def search_awards(naics: str | None = None, agency: str | None = None,
                  keywords: list[str] | None = None, years: int = config.AWARD_LOOKBACK_YEARS,
                  limit: int = 100) -> list[dict]:
    end = sam.today().date()  # pinned as-of date in demo mode, so the window and the cache key stay reproducible
    filters: dict = {
        "award_type_codes": CONTRACT_TYPES,
        "time_period": [{"start_date": f"{end.year - years}-{end.month:02d}-01", "end_date": end.isoformat()}],
    }
    if naics:
        filters["naics_codes"] = [naics]
    if agency:
        filters["agencies"] = [{"type": "awarding", "tier": "toptier", "name": agency}]
    if keywords:
        filters["keywords"] = [k for k in keywords if len(k) >= 3][:5]
    # Most RECENT comparable awards, not the largest: sorting by amount made the "median award" the median of
    # the 50 biggest contracts, which overstated typical price and upside several-fold (see failure log #17).
    body = {"filters": filters, "fields": FIELDS, "sort": "Start Date", "order": "desc", "limit": limit}
    rows = _cached_post("/search/spending_by_award/", body).get("results", [])
    for r in rows:
        r["url"] = f"https://www.usaspending.gov/award/{r.get('generated_internal_id', '')}"
    return rows


def summarize_awards(rows: list[dict]) -> dict:
    """Competitive landscape: top winners, award size distribution."""
    if not rows:
        return {"n_awards": 0, "top_recipients": [], "median_award": None, "p25_award": None, "p75_award": None,
                "share_top_winner": None}
    by_recipient: dict[str, dict] = {}
    for r in rows:
        name = (r.get("Recipient Name") or "UNKNOWN").upper().strip()
        d = by_recipient.setdefault(name, {"recipient": name, "n_awards": 0, "total": 0.0})
        d["n_awards"] += 1
        d["total"] += float(r.get("Award Amount") or 0)
    amounts = sorted(float(r.get("Award Amount") or 0) for r in rows)
    q = statistics.quantiles(amounts, n=4) if len(amounts) >= 4 else [amounts[0], statistics.median(amounts), amounts[-1]]
    top = sorted(by_recipient.values(), key=lambda d: d["total"], reverse=True)[:8]
    return {
        "n_awards": len(rows),
        "top_recipients": top,
        "median_award": statistics.median(amounts),
        "p25_award": q[0],
        "p75_award": q[2],
        "share_top_winner": top[0]["total"] / max(sum(amounts), 1.0),
    }
