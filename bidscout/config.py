"""Central settings. Everything a reviewer might want to change lives here."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
DEMO_DIR = DATA_DIR / "demo"            # small committed sample so the repo runs offline
ATTACH_DIR = DATA_DIR / "attachments"   # optional solicitation files: data/attachments/<notice_id>/*.pdf|docx|txt
RUNS_DIR = DATA_DIR / "runs"            # one folder per pipeline run: memos, matrices, logs
# Bulky, regenerable data (the ~200 MB notice database and API caches) can live outside a
# cloud-synced folder: set BIDSCOUT_LOCAL_DATA (OneDrive/Dropbox syncing makes it very slow).
LOCAL_DATA = Path(os.getenv("BIDSCOUT_LOCAL_DATA") or DATA_DIR)
CACHE_DIR = LOCAL_DATA / "cache"        # cached USAspending responses (gitignored)
NOTICES_DB = LOCAL_DATA / "notices.sqlite"
PROFILES_DIR = ROOT / "profiles"

for d in (DATA_DIR, LOCAL_DATA, CACHE_DIR, ATTACH_DIR, RUNS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# --- Models -----------------------------------------------------------------
# BACKEND "ollama" (default): a free open-weight model running locally through Ollama.
#   No API key, no cost, notice data never leaves the machine. Slower on a laptop CPU.
# BACKEND "anthropic": Claude through the Anthropic API (needs ANTHROPIC_API_KEY).
BACKEND = os.getenv("BIDSCOUT_BACKEND", "ollama").lower()
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_NUM_CTX = int(os.getenv("BIDSCOUT_NUM_CTX", "12288"))   # context window requested from Ollama
# qwen3:4b-instruct, not qwen3:4b: the plain tag is a thinking-only edition that writes long hidden
# reasoning even with thinking switched off (300 tokens / 71 s to say "hi" on this laptop).
_DEFAULT_MODEL = "qwen3:4b-instruct" if BACKEND == "ollama" else "claude-haiku-5-5"

# Each step can be pointed at a different model to run the model-choice ablation.
CHEAP_MODEL = os.getenv("BIDSCOUT_MODEL", _DEFAULT_MODEL)
TRIAGE_MODEL = os.getenv("BIDSCOUT_TRIAGE_MODEL", CHEAP_MODEL)
INVESTIGATE_MODEL = os.getenv("BIDSCOUT_INVESTIGATE_MODEL", CHEAP_MODEL)
EXTRACT_MODEL = os.getenv("BIDSCOUT_EXTRACT_MODEL", CHEAP_MODEL)
JUDGE_MODEL = os.getenv("BIDSCOUT_JUDGE_MODEL", CHEAP_MODEL)

# USD per million tokens (input, output). Local models cost $0; for the business case each run
# also reports what the same tokens would cost on REFERENCE_MODEL through an API.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
REFERENCE_MODEL = "claude-haiku-5-5"

# --- Workflow knobs ---------------------------------------------------------
# Defaults are smaller for a local model on a laptop CPU (each call takes seconds to minutes).
_LOCAL = BACKEND == "ollama"
MIN_DAYS_TO_DEADLINE = 5        # skip notices due sooner than this (too little time to bid)
MAX_AGE_NO_DEADLINE_DAYS = 365  # no deadline and posted longer ago than this: stale (failure log #18)
TRIAGE_SHORTLIST = int(os.getenv("BIDSCOUT_TRIAGE_SHORTLIST", 10 if _LOCAL else 25))  # notices sent to model triage
INVESTIGATE_TOP_N = int(os.getenv("BIDSCOUT_TOP_N", 3 if _LOCAL else 5))  # notices investigated in depth
AGENT_MAX_TOOL_CALLS = 8 if _LOCAL else 12   # hard budget per investigation, keeps behavior bounded
MEMO_MAX_CHUNKS = 20 if _LOCAL else 60        # notice chunks passed to the memo writer
TRIAGE_DESC_CHARS = 3000 if _LOCAL else 6000  # notice text shown to triage
URGENT_DAYS = 10                # deadline inside this window -> escalate to a human
AWARD_LOOKBACK_YEARS = 5

# Pin "today" (YYYY-MM-DD) so the committed demo sample stays reproducible after its deadlines pass.
# Leave empty to use the real date (normal use with freshly ingested data).
AS_OF = os.getenv("BIDSCOUT_AS_OF", "")

SAM_API_KEY = os.getenv("SAM_API_KEY", "")
SAM_BULK_CSV_URL = (
    "https://sam.gov/api/prod/fileextractservices/v1/api/download/"
    "Contract%20Opportunities/datagov/ContractOpportunitiesFullCSV.csv?privacy=Public"
)
USASPENDING = "https://api.usaspending.gov/api/v2"
