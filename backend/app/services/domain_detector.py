"""
Domain auto-detection service.
Inspects a sample of account descriptions and column headers to classify the data domain.
Uses OpenRouter LLM if available (free-form label — no fixed list); falls back to keyword heuristics.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional
import pandas as pd

from app.config import settings

_DETECT_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="domain_detect")

# ── Keyword heuristics (fast, no API call needed) ────────────────────
# These cover well-known domains; unknown domains fall through to LLM free-form detection.

_DOMAIN_KEYWORDS = {
    "Finance": [
        "balance sheet", "profit & loss", "p&l", "chart of accounts", "ledger",
        "creditor", "debtor", "turnover", "receivable", "payable", "equity",
        "liability", "asset", "revenue", "expense", "retained", "accrual",
        "provision", "depreciation", "amortisation", "ebitda", "working capital",
    ],
    "SupplyChain": [
        "purchase order", "sku", "grn", "bom", "procurement", "supplier",
        "vendor", "warehouse", "warehousing", "logistics", "inventory", "freight", "3pl",
        "goods receipt", "shipping", "distribution", "mro", "spare parts",
        "spend_type", "spend_classification", "spend classification", "spend type",
        "cost_type", "ariba", "scm", "supply chain", "inbound", "outbound",
        "contract manufacturing", "cmo", "raw materials", "packaging materials",
        "freight forwarding", "last mile", "pick and pack", "fulfilment",
        "direct materials", "indirect materials", "direct spend", "indirect spend",
        "capex", "opex", "warehousin",
    ],
    "Pharma": [
        "clinical trial", "api", "active pharmaceutical", "cro", "cmo",
        "regulatory", "gmp", "phase i", "phase ii", "phase iii", "nda",
        "drug", "compound", "formulation", "r&d", "therapeutic",
    ],
    "HR": [
        "headcount", "fte", "payroll", "salary", "bonus", "benefits",
        "esop", "rsu", "pension", "gratuity", "leave", "recruitment",
        "training", "l&d", "compensation",
    ],
    "IT": [
        "saas", "cloud", "azure", "aws", "gcp", "software licence",
        "infrastructure", "helpdesk", "itsm", "sdlc", "cybersecurity",
        "server", "network", "application", "erp", "crm",
    ],
    "Healthcare": [
        "patient", "clinical", "ward", "hospital", "drg", "icu", "opd",
        "ipd", "medical", "surgical", "nursing", "pharmacy", "lab",
    ],
}

DEFAULT_DOMAIN = "Finance"


def _heuristic_detect(texts: List[str]) -> tuple[str, float]:
    """
    Score each domain by keyword matches in the sample texts.
    Returns (domain, confidence) where confidence is hits / total_hits.
    """
    combined = " ".join(texts).lower()
    scores = {domain: 0 for domain in _DOMAIN_KEYWORDS}
    for domain, keywords in _DOMAIN_KEYWORDS.items():
        for kw in keywords:
            if kw in combined:
                scores[domain] += 1
    best_domain = max(scores, key=lambda d: scores[d])
    best_score = scores[best_domain]
    if best_score == 0:
        return DEFAULT_DOMAIN, 0.0
    total_hits = sum(scores.values()) or 1
    confidence = best_score / total_hits
    return best_domain, confidence


def _openrouter_detect_sync(sample_text: str) -> Optional[str]:
    """
    Synchronous OpenRouter call — runs in thread pool.
    Returns a free-form domain label (2-4 words, no fixed list constraint).
    """
    try:
        from openai import OpenAI
        import json as _json

        client = OpenAI(
            api_key=settings.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
        )
        prompt = (
            "Identify the specific business domain of the following account data sample. "
            "Be concise and specific (2-4 words max). "
            "Examples: Finance, Supply Chain, Pharma, Healthcare, HR, IT, "
            "Mining Operations, Agriculture, Legal Services, Real Estate, "
            "Retail, Education, Insurance, Oil & Gas, etc.\n\n"
            f"Sample account descriptions and column headers:\n{sample_text}\n\n"
            'Respond with ONLY a JSON object: {"domain": "your domain label here"}'
        )
        response = client.chat.completions.create(
            model=settings.OPENROUTER_FALLBACK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=50,
        )
        result = _json.loads(response.choices[0].message.content)
        domain = result.get("domain", "").strip()
        return domain if domain else None
    except Exception:
        return None


async def detect_domain(
    accounts_sample: List[dict],
    column_headers: Optional[List[str]] = None,
) -> str:
    """
    Detect the domain of the uploaded file from a sample of account data.
    Returns a domain string — either a known domain or a free-form LLM label.
    """
    descriptions = [
        a.get("description", "") or a.get("account_description", "")
        for a in accounts_sample[:15]
        if a.get("description") or a.get("account_description")
    ]
    texts = (column_headers or []) + descriptions
    if not texts:
        return DEFAULT_DOMAIN

    # ── Step 1: keyword heuristic (fast, no API call) ──────────────────
    keyword_domain, confidence = _heuristic_detect(texts)

    # Non-Finance domain with clear keyword signal — trust it immediately.
    if keyword_domain != DEFAULT_DOMAIN and confidence >= 0.30:
        print(f"[DOMAIN] keyword → {keyword_domain} ({confidence:.0%} confidence)")
        return keyword_domain

    # ── Step 2: LLM free-form detection — accepts ANY domain label ──────
    if settings.OPENROUTER_API_KEY and len(texts) >= 3:
        sample_text = "\n".join(f"- {t}" for t in texts[:20])
        try:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                _DETECT_EXECUTOR, _openrouter_detect_sync, sample_text
            )
            if result:
                print(f"[DOMAIN] LLM → {result}")
                return result
        except Exception:
            pass

    print(f"[DOMAIN] fallback → {keyword_domain}")
    return keyword_domain


async def detect_domain_from_dataframe(df: pd.DataFrame) -> str:
    """Detect domain from a pandas DataFrame (first 15 rows + column names)."""
    column_headers = [str(c) for c in df.columns]
    sample = df.head(15).fillna("").to_dict(orient="records")
    descriptions = [str(v) for row in sample for v in row.values() if v and len(str(v)) > 3]
    return await detect_domain(
        accounts_sample=[{"description": d} for d in descriptions[:15]],
        column_headers=column_headers,
    )
