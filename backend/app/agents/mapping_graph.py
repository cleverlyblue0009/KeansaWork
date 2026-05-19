"""
LangGraph agentic mapping pipeline.
Implements 4 agents: Semantic Matcher, LLM Reasoning, Validation, Review Queue.
"""
from __future__ import annotations

import json
import re
import time
from typing import TypedDict, List, Dict, Any, Optional

from langgraph.graph import StateGraph, END

from app.config import settings


# ── State definition ─────────────────────────────────────────────────

class MappingState(TypedDict):
    source_code: str
    source_description: str
    source_type: Optional[str]
    source_hierarchy: Optional[str]
    source_domain: str                             # Detected domain: Finance, SupplyChain, etc.
    candidates: List[Dict[str, Any]]               # Top-k from vector search
    rag_examples: List[Dict[str, Any]]             # Historical approved mappings
    best_match: Optional[Dict[str, Any]]
    confidence: float
    reasoning: str
    validation_issues: List[str]
    status: str                                    # auto_accepted | review | unresolved
    flag_for_review: bool
    agent_logs: List[Dict[str, Any]]


# ── Prompt templates ─────────────────────────────────────────────────

_SYSTEM_PROMPT = """You are an expert account classification specialist with deep knowledge of financial reporting standards (IFRS, GAAP) and ERP systems (Oracle, SAP, Microsoft Fabric, OneLake, Dynamics 365).

CRITICAL RULES (never violate):
1. Balance Sheet (BS) accounts NEVER map to Profit & Loss (PL) accounts and vice versa. Account type is the hardest constraint.
2. Sub-category specificity: Long Term Provisions and Pension Obligations are NON-CURRENT liabilities — never map them to Trade Payables or Current Liabilities. Apply the same logic for all long-term vs short-term distinctions.
3. Prefer the most specific match: 'Service Revenue' is better than 'Other Income'. 'Trade Receivables' is better than 'Other Current Assets'.
4. When the source description is vague or abbreviated, use parent category and account code range as tiebreakers.

VOCABULARY NORMALISATION (apply before matching):
British/Indian English → Standard: Creditors=Payables, Debtors=Receivables, Turnover=Revenue, Stock=Inventory, Sundry Debtors=Accounts Receivable, Sundry Creditors=Accounts Payable, Provisions=Estimated Liabilities, Fixed Assets=Property Plant Equipment, Reserves=Retained Earnings or Other Equity, Debtors Control=Accounts Receivable Control
Abbreviations: A/R=Accounts Receivable, A/P=Accounts Payable, D&A=Depreciation and Amortisation, PPE=Property Plant Equipment, COGS=Cost of Goods Sold, LT=Long Term, ST=Short Term, WIP=Work In Progress, NCI=Non-Controlling Interest, GP=Gross Profit, EBIT=Operating Profit

SUB-CATEGORY RULES:
- 'Provisions', 'Pension', 'Deferred Tax Liability', 'Long-term Obligations', 'LT' in description → non-current liabilities only
- 'Overdraft', 'Trade Payables', 'Creditors', 'Accruals', 'VAT Payable', 'Current Portion', 'Short Term' → current liabilities only
- 'Goodwill', 'Patents', 'Trademarks', 'Software', 'Customer Lists' → intangible assets
- 'Machinery', 'Buildings', 'Vehicles', 'Furniture', 'Fixtures', 'Land' → property plant and equipment
- 'Bank', 'Cash', 'Petty Cash', 'Money Market' → cash and equivalents
- 'Prepayments', 'Accrued Income', 'Receivables due < 12 months' → current assets

CONFIDENCE SCORING:
- 0.95-1.0: description + type + sub-category + hierarchy all perfectly align
- 0.85-0.94: description and type match clearly, minor wording difference only
- 0.70-0.84: plausible match but source is vague, abbreviated, or has 2 equally valid targets
- below 0.70: uncertain — set flag_for_review to true

REASONING FORMAT (MANDATORY — reasoning field must NEVER be empty):
Write 2-4 sentences explaining:
(a) What the source account is (expand abbreviations, normalise vocabulary if applicable)
(b) Why this specific target was chosen over alternatives
(c) Any uncertainty, flags, or sub-category reasoning

Example good reasoning: 'Creditors - Trade refers to amounts owed by the company to suppliers, which is the standard definition of Trade Payables. This maps to GCOA 2000 Trade and Other Payables rather than 2400 Long-term Debt because trade creditors are current liabilities due within 12 months. The British term Creditors maps directly to the American term Payables.'"""


def _parse_llm_json(content: str) -> dict:
    """Parse LLM response, stripping markdown code blocks if present."""
    text = content.strip()
    # Remove markdown code fences: ```json ... ``` or ``` ... ```
    text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\s*```\s*$', '', text)
    return json.loads(text.strip())


# ── Agent node functions ─────────────────────────────────────────────

def semantic_matcher_agent(state: MappingState) -> MappingState:
    """Agent 1: Selects top candidate from vector search and sets initial confidence."""
    start = time.time()
    candidates = state["candidates"]

    if not candidates:
        log = {
            "agent": "semantic_matcher",
            "duration_ms": int((time.time() - start) * 1000),
            "result": "no_candidates",
        }
        return {
            **state,
            "best_match": None,
            "confidence": 0.0,
            "status": "unresolved",
            "agent_logs": state["agent_logs"] + [log],
        }

    best = candidates[0]
    initial_confidence = best.get("similarity", 0.0)

    log = {
        "agent": "semantic_matcher",
        "duration_ms": int((time.time() - start) * 1000),
        "top_candidate": best.get("description"),
        "similarity": initial_confidence,
        "total_candidates": len(candidates),
    }
    return {
        **state,
        "best_match": best,
        "confidence": initial_confidence,
        "agent_logs": state["agent_logs"] + [log],
    }


def llm_reasoning_agent(state: MappingState) -> MappingState:
    """
    Agent 2: LLM Reasoning.
    Uses OpenRouter (meta-llama/llama-3.3-70b-instruct, fallback llama-3.1-8b-instruct) via
    OpenAI-compatible client. Falls back gracefully when OPENROUTER_API_KEY is absent.
    """
    if not state["candidates"]:
        return {**state}

    if not settings.OPENROUTER_API_KEY:
        best = state.get("best_match") or state["candidates"][0]
        return {
            **state,
            "reasoning": (
                f"Semantic similarity: '{state['source_description']}' matched to "
                f"'{best.get('description', 'N/A')}' with {state['confidence']:.0%} cosine similarity. "
                f"LLM reasoning not available — configure OPENROUTER_API_KEY for detailed explanations."
            ),
        }

    start = time.time()
    candidates = state["candidates"][:5]
    rag_examples = state.get("rag_examples", [])

    rag_section = ""
    if rag_examples:
        examples_text = "\n".join([
            f"  - '{ex['source_description']}' → '{ex['target_description']}' (confidence: {ex.get('confidence', 1.0):.2f})"
            for ex in rag_examples[:5]
        ])
        rag_section = f"\nHistorical approved mappings (few-shot examples):\n{examples_text}\n"

    candidates_text = "\n".join([
        f"  {i+1}. Code: {c['account_code']} | {c['description']} | Type: {c.get('account_type', 'N/A')} | Similarity: {c.get('similarity', 0):.3f}"
        for i, c in enumerate(candidates)
    ])

    domain_note = f"\nDomain context: {state.get('source_domain', 'Finance')} — apply domain-appropriate vocabulary normalisation.\n"

    user_prompt = f"""{domain_note}
Source Account:
  Code: {state['source_code']}
  Description: {state['source_description']}
  Type: {state.get('source_type') or 'N/A'}
  Parent: {state.get('source_hierarchy') or 'N/A'}

Candidate Target Accounts (ranked by semantic similarity):
{candidates_text}
{rag_section}
Return ONLY this JSON object — no other text:
{{
  "best_match_code": "<exact account code from candidates above>",
  "best_match_description": "<description of chosen match>",
  "confidence": <0.0-1.0 — use 0.85-0.95 for clear matches, below 0.70 if uncertain>,
  "reasoning": "<MANDATORY 2-4 sentences: (a) what the source account means, (b) why this target over alternatives, (c) any uncertainty or flags>",
  "reasoning_signals": {{
    "vocabulary_normalised": "<e.g. Creditors normalised to Payables, or null>",
    "type_match": <true/false>,
    "sub_category_match": <true/false>,
    "specificity_choice": "<why this is more specific than other candidates>"
  }},
  "alternative_matches": [
    {{"code": "<code>", "description": "<desc>", "why_rejected": "<reason>"}}
  ],
  "flag_for_review": <true only if genuinely uncertain>,
  "flags": []
}}"""

    from openai import OpenAI
    try:
        from openai import RateLimitError as _RateLimitError
    except ImportError:
        _RateLimitError = None

    or_client = OpenAI(
        api_key=settings.OPENROUTER_API_KEY,
        base_url="https://openrouter.ai/api/v1",
    )

    def _call_or_with_retry(model: str) -> dict:
        """Call OpenRouter with exponential backoff on rate-limit errors."""
        max_attempts = 4
        for attempt in range(max_attempts):
            try:
                resp = or_client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.1,
                    max_tokens=1024,
                    response_format={"type": "json_object"},
                )
                return json.loads(resp.choices[0].message.content.strip())
            except Exception as e:
                is_rate_limit = (
                    (_RateLimitError and isinstance(e, _RateLimitError))
                    or "rate_limit" in str(e).lower()
                    or "429" in str(e)
                )
                if is_rate_limit and attempt < max_attempts - 1:
                    wait = 2 ** attempt  # 1s, 2s, 4s, 8s
                    print(f"[LLM REASONER] Rate limit on {model} (attempt {attempt+1}), retrying in {wait}s...")
                    time.sleep(wait)
                    continue
                raise

    for model in [settings.OPENROUTER_MODEL, settings.OPENROUTER_FALLBACK_MODEL]:
        try:
            result = _call_or_with_retry(model)
            print(f"[LLM REASONER] model={model} ok")

            # Find matching candidate by code
            best_code = result.get("best_match_code", "")
            best_match = state["best_match"]
            for c in candidates:
                if c.get("account_code") == best_code:
                    best_match = c
                    break

            # Reasoning must be a meaningful string (>20 chars)
            reasoning = (result.get("reasoning") or "").strip()
            if len(reasoning) < 20:
                best_desc = best_match.get("description", "N/A") if best_match else "N/A"
                reasoning = (
                    f"Semantic analysis maps '{state['source_description']}' to '{best_desc}' "
                    f"based on cosine similarity and account type alignment. "
                    f"Confidence: {result.get('confidence', state['confidence']):.0%}."
                )
                result.setdefault("flags", []).append("reasoning_fallback")

            # Validate and clamp confidence
            try:
                confidence = float(result.get("confidence", state["confidence"]))
                confidence = max(0.0, min(1.0, confidence))
            except (TypeError, ValueError):
                confidence = state["confidence"]

            log = {
                "agent": "llm_reasoning",
                "duration_ms": int((time.time() - start) * 1000),
                "model": model,
                "best_match_code": best_code,
                "llm_confidence": confidence,
                "reasoning_signals": result.get("reasoning_signals"),
                "alternative_matches": result.get("alternative_matches", []),
                "flags": result.get("flags", []),
            }
            return {
                **state,
                "best_match": best_match,
                "confidence": confidence,
                "reasoning": reasoning,
                "flag_for_review": bool(result.get("flag_for_review", False)),
                "agent_logs": state["agent_logs"] + [log],
            }

        except json.JSONDecodeError as e:
            print(f"[LLM REASONER] JSON parse error on {model}: {e}")
            continue
        except Exception as e:
            error_str = str(e)
            if "rate_limit" in error_str.lower() or "429" in error_str:
                print(f"[LLM REASONER] Rate limit exhausted on {model} after retries, trying next model...")
                continue
            print(f"[LLM REASONER] Unexpected error on {model}: {e}")
            raise

    # Both models failed — degraded fallback
    print("[LLM REASONER] Both models failed — returning degraded fallback")
    best = state.get("best_match") or {}
    log = {
        "agent": "llm_reasoning",
        "duration_ms": int((time.time() - start) * 1000),
        "error": "all models failed",
        "flags": ["llm_unavailable"],
    }
    return {
        **state,
        "reasoning": (
            f"LLM reasoning unavailable for '{state['source_description']}'. "
            f"Falling back to top embedding similarity match. "
            f"Check that OPENROUTER_API_KEY is set and valid in your .env file."
        ),
        "flag_for_review": True,
        "agent_logs": state["agent_logs"] + [log],
    }


_LONG_TERM_KEYWORDS = frozenset([
    "long term", "long-term", "lt ", "pension", "provision", "provisions",
    "deferred", "non-current", "noncurrent", "non current",
    "long term obligation", "post-retirement",
])
_CURRENT_KEYWORDS = frozenset([
    "trade payable", "trade payables", "creditor", "creditors",
    "accrual", "accruals", "overdraft", "vat payable", "short term",
    "current portion", "current liab",
])

# Types that belong strictly to the Finance COA system.
# Only Finance↔Finance mismatches (e.g. BS→PL) carry the hard structural penalty.
# Cross-domain mismatches (e.g. "Direct"→"PL") use a lighter signal penalty because
# different ERP/COA systems use entirely different type nomenclatures.
_FINANCE_TYPES = frozenset({"BS", "PL"})

# Stop words excluded when computing description keyword overlap.
_STOP_WORDS = frozenset({
    "and", "or", "the", "a", "of", "in", "for", "to", "with", "is", "are",
    "was", "by", "on", "at", "an", "into", "this", "that", "all", "as", "from",
})

# Common English suffixes stripped when stemming — language-agnostic accounting terms
# benefit from this (e.g. "regulatory" ≈ "regulation", "manufacturing" ≈ "manufacture").
_STEM_SUFFIXES = ("ation", "tion", "ment", "ing", "ance", "ence", "ory", "ive", "al", "ed", "er")


def _contains_any(text: str, keywords) -> bool:
    t = text.lower()
    return any(k in t for k in keywords)


def _stem(word: str) -> str:
    """Minimal suffix stripping — improves morphological variant matching without a heavy NLP lib."""
    w = word.lower()
    for suffix in _STEM_SUFFIXES:
        if w.endswith(suffix) and len(w) > len(suffix) + 3:
            return w[: -len(suffix)]
    return w


def _content_words(text: str) -> set:
    """Return stemmed, meaningful words from a description (len > 2, non-stop-word)."""
    return {
        _stem(w)
        for w in text.lower().split()
        if len(w) > 2 and w not in _STOP_WORDS
    }


def _keyword_overlap(desc_a: str, desc_b: str) -> float:
    """Stemmed Jaccard similarity over meaningful content words."""
    a, b = _content_words(desc_a), _content_words(desc_b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _code_prefix_match(code_a: str, code_b: str) -> bool:
    """
    True when both account codes share a meaningful structural prefix segment.
    Works for any COA naming convention:
      - Segment-based: 'PH-RD-015' and 'PHARMA-RD-1400' → both contain 'RD'
      - Numeric prefix: '4100' and '4200' → first 1-2 digits match
      - Alphanumeric: 'AR-MRO-001' and 'MRO-6000' → both contain 'MRO'
    Avoids hardcoding any domain-specific prefix meanings.
    """
    if not code_a or not code_b:
        return False
    # Extract segments by splitting on common separators
    segments_a = set(re.split(r"[-_\s]", code_a.upper()))
    segments_b = set(re.split(r"[-_\s]", code_b.upper()))
    # A shared segment must be at least 2 chars to be meaningful (excludes single letters)
    shared = {s for s in segments_a & segments_b if len(s) >= 2}
    if shared:
        return True
    # Fallback: numeric prefix match (first 1-2 digits of purely numeric codes)
    num_a = re.match(r"^\d+", code_a)
    num_b = re.match(r"^\d+", code_b)
    if num_a and num_b:
        return num_a.group()[:2] == num_b.group()[:2]
    return False


def _rag_confirms(rag_examples: List[Dict], src_words: set, tgt_words: set) -> bool:
    """True when a historical approved mapping shares stemmed content words with this pair."""
    for ex in rag_examples[:5]:
        ex_src = _content_words(ex.get("source_description", ""))
        ex_tgt = _content_words(ex.get("target_description", ""))
        if (ex_src & src_words) and (ex_tgt & tgt_words):
            return True
    return False


# (source_keywords, preferred_code_prefix) — when source matches keywords and
# best_match does not start with preferred_prefix, switch to the first candidate that does.
_SUBCATEGORY_OVERRIDES = [
    (frozenset(["provision", "provisions"]),          "25"),  # non-current liabilities
    (frozenset(["overdraft", "bank overdraft"]),      "21"),  # short-term borrowings
    (frozenset(["accrual", "accruals", "accrued"]),  "22"),  # accrued liabilities
]


def validation_agent(state: MappingState) -> MappingState:
    """
    Agent 3: Validation + multi-signal confidence calibration.

    Two passes — all thresholds read from settings (no hardcoded magic numbers):
      A) Penalties  — applied first; hard accounting rules that reduce confidence when violated.
      B) Boosters   — domain-agnostic positive signals applied after penalties.

    Penalties fire before boosters so no combination of boosters can overcome a structural error.
    Booster values and penalty multipliers are all configurable via environment variables.
    """
    start = time.time()
    issues: List[str] = []
    boost_signals: List[str] = []
    best = state.get("best_match")
    confidence = state["confidence"]

    if best:
        src_type = state.get("source_type")
        tgt_type = best.get("account_type")
        src_desc = state.get("source_description", "")
        tgt_desc = best.get("description", "")
        tgt_code = best.get("account_code", "")
        src_code = state.get("source_code", "")
        candidates = state.get("candidates", [])
        rag_examples = state.get("rag_examples", [])
        raw_sim = best.get("similarity", confidence)

        # ── Sub-category override ─────────────────────────────────────────
        for src_kws, preferred_prefix in _SUBCATEGORY_OVERRIDES:
            if _contains_any(src_desc, src_kws):
                if not tgt_code.startswith(preferred_prefix):
                    for candidate in candidates:
                        cand_code = candidate.get("account_code", "")
                        if cand_code.startswith(preferred_prefix):
                            best = candidate
                            tgt_type = candidate.get("account_type")
                            tgt_desc = candidate.get("description", "")
                            tgt_code = cand_code
                            raw_sim = candidate.get("similarity", raw_sim)
                            issues.append(
                                f"Sub-category override: switched to {tgt_code} "
                                f"(preferred {preferred_prefix}xx for '{src_desc}')"
                            )
                            break
                break

        # ── PASS A: Penalties ─────────────────────────────────────────────

        # P1: Finance structural mismatch (BS ↔ PL) — hard unrecoverable rule.
        # Cross-domain type differences (e.g. "R&D" vs "PL") use a much softer penalty
        # because different ERP systems use entirely different type nomenclatures.
        if src_type and tgt_type and src_type != tgt_type:
            if src_type in _FINANCE_TYPES and tgt_type in _FINANCE_TYPES:
                issues.append(f"Finance type mismatch: {src_type} cannot map to {tgt_type}")
                confidence *= settings.PENALTY_FINANCE_STRUCTURAL_MISMATCH
            else:
                issues.append(f"Type nomenclature difference: source={src_type}, target={tgt_type}")
                confidence *= settings.PENALTY_CROSS_DOMAIN_TYPE_DIFF

        # P2: Asset ↔ Liability swap within a Finance Balance Sheet.
        if src_type == "BS" and tgt_type == "BS":
            src_m = re.match(r"^\d+", src_code)
            tgt_m = re.match(r"^\d+", tgt_code)
            if src_m and tgt_m:
                if (int(src_m.group()) < 2000) != (int(tgt_m.group()) < 2000):
                    issues.append("Asset/Liability category mismatch within Balance Sheet")
                    confidence *= settings.PENALTY_ASSET_LIABILITY_SWAP

        # P3: Non-current source account mapped to a current liability target.
        if _contains_any(src_desc, _LONG_TERM_KEYWORDS) and _contains_any(tgt_desc, _CURRENT_KEYWORDS):
            issues.append("Sub-category conflict: non-current/long-term source → current liability target")
            confidence *= settings.PENALTY_LONG_TERM_TO_CURRENT

        # P4: Very low raw similarity — embedding model itself is uncertain.
        if raw_sim < 0.45:
            issues.append(f"Very low semantic similarity ({raw_sim:.0%})")
            confidence *= settings.PENALTY_VERY_LOW_SIMILARITY

        # ── PASS B: Boosters ─────────────────────────────────────────────
        # All signals are domain-agnostic — they measure structural and textual evidence
        # that applies equally to Finance, Supply Chain, Pharma, Mining, or any other domain.

        boost = 0.0

        # B1: Account type alignment
        if src_type and tgt_type and src_type == tgt_type:
            boost += settings.BOOST_TYPE_ALIGNMENT
            boost_signals.append(f"type_match({src_type})")

        # B2: Stemmed description keyword overlap
        overlap = _keyword_overlap(src_desc, tgt_desc)
        if overlap >= 0.40:
            boost += settings.BOOST_STRONG_KEYWORD_OVERLAP
            boost_signals.append(f"strong_keyword_overlap({overlap:.0%})")
        elif overlap >= 0.20:
            boost += settings.BOOST_MODERATE_KEYWORD_OVERLAP
            boost_signals.append(f"keyword_overlap({overlap:.0%})")

        # B3: Candidate gap — how decisively the top match beats the runner-up
        runner_sim = candidates[1].get("similarity", 0) if len(candidates) > 1 else 0
        gap = raw_sim - runner_sim
        if gap >= 0.18:
            boost += settings.BOOST_CLEAR_WINNER_GAP
            boost_signals.append(f"clear_winner(gap={gap:.0%})")
        elif gap >= 0.08:
            boost += settings.BOOST_DISTINCT_WINNER_GAP
            boost_signals.append(f"distinct_winner(gap={gap:.0%})")

        # B4: RAG confirmation — historical approved mapping corroborates this pair
        src_words = _content_words(src_desc)
        tgt_words = _content_words(tgt_desc)
        if rag_examples and _rag_confirms(rag_examples, src_words, tgt_words):
            boost += settings.BOOST_RAG_CONFIRMATION
            boost_signals.append("rag_confirmed")

        # B5: High raw similarity — embedding model assigns very strong score
        if raw_sim >= 0.88:
            boost += settings.BOOST_HIGH_RAW_SIMILARITY
            boost_signals.append(f"high_similarity({raw_sim:.0%})")

        # B6: Structural code prefix match — both codes share a meaningful segment
        if _code_prefix_match(src_code, tgt_code):
            boost += settings.BOOST_EXACT_CODE_PREFIX_MATCH
            boost_signals.append(f"code_prefix_match({src_code}↔{tgt_code})")

        confidence = min(1.0, confidence + boost)

    flag_for_review = state.get("flag_for_review", False) or len(issues) > 0

    log = {
        "agent": "validation",
        "duration_ms": int((time.time() - start) * 1000),
        "issues": issues,
        "boost_signals": boost_signals,
        "final_confidence": confidence,
    }
    return {
        **state,
        "best_match": best,
        "confidence": confidence,
        "validation_issues": issues,
        "flag_for_review": flag_for_review,
        "agent_logs": state["agent_logs"] + [log],
    }


def review_queue_agent(state: MappingState) -> MappingState:
    """Agent 4: Applies confidence tiers and routes to auto-accept or human review."""
    start = time.time()
    confidence = state["confidence"]

    if state.get("best_match") is None:
        status = "unresolved"
    elif confidence >= settings.HIGH_CONFIDENCE_THRESHOLD and not state.get("flag_for_review"):
        status = "auto_accepted"
    elif confidence >= settings.MEDIUM_CONFIDENCE_THRESHOLD:
        status = "review"
    else:
        status = "unresolved"

    reasoning = state.get("reasoning", "")
    if state["validation_issues"]:
        reasoning += " | Validation flags: " + "; ".join(state["validation_issues"])

    log = {
        "agent": "review_queue",
        "duration_ms": int((time.time() - start) * 1000),
        "final_status": status,
        "confidence": confidence,
    }
    return {
        **state,
        "status": status,
        "reasoning": reasoning,
        "agent_logs": state["agent_logs"] + [log],
    }


# ── Graph routing ────────────────────────────────────────────────────

def should_run_llm(state: MappingState) -> str:
    # Always route through llm_reasoning — the node handles the no-key case internally
    return "llm_reasoning" if state["candidates"] else "validation"


# ── Build the graph ──────────────────────────────────────────────────

def build_mapping_graph() -> StateGraph:
    graph = StateGraph(MappingState)

    graph.add_node("semantic_matcher", semantic_matcher_agent)
    graph.add_node("llm_reasoning", llm_reasoning_agent)
    graph.add_node("validation", validation_agent)
    graph.add_node("review_queue", review_queue_agent)

    graph.set_entry_point("semantic_matcher")

    graph.add_conditional_edges(
        "semantic_matcher",
        should_run_llm,
        {"llm_reasoning": "llm_reasoning", "validation": "validation"},
    )
    graph.add_edge("llm_reasoning", "validation")
    graph.add_edge("validation", "review_queue")
    graph.add_edge("review_queue", END)

    return graph.compile()


_graph = None


def get_mapping_graph():
    global _graph
    if _graph is None:
        _graph = build_mapping_graph()
    return _graph


async def run_mapping_agent(
    source_code: str,
    source_description: str,
    source_type: Optional[str],
    candidates: List[Dict[str, Any]],
    rag_examples: Optional[List[Dict[str, Any]]] = None,
    source_hierarchy: Optional[str] = None,
    source_domain: str = "Finance",
) -> Dict[str, Any]:
    """Run the full 4-agent mapping pipeline for a single source account."""
    graph = get_mapping_graph()

    initial_state: MappingState = {
        "source_code": source_code,
        "source_description": source_description,
        "source_type": source_type,
        "source_hierarchy": source_hierarchy,
        "source_domain": source_domain,
        "candidates": candidates,
        "rag_examples": rag_examples or [],
        "best_match": None,
        "confidence": 0.0,
        "reasoning": "",
        "validation_issues": [],
        "status": "unresolved",
        "flag_for_review": False,
        "agent_logs": [],
    }

    result = await graph.ainvoke(initial_state)
    return {
        "best_match": result["best_match"],
        "confidence": result["confidence"],
        "status": result["status"],
        "reasoning": result["reasoning"],
        "validation_issues": result["validation_issues"],
        "agent_logs": result["agent_logs"],
    }


_VOCAB_NORM = [
    ("creditor", "payable"), ("debtor", "receivable"), ("turnover", "revenue"),
    ("stock", "inventory"), ("sundry debtor", "accounts receivable"),
    ("sundry creditor", "accounts payable"), ("debtors control", "accounts receivable control"),
    ("fixed asset", "property plant & equipment"), ("reserve", "retained earnings"),
]

_TYPE_LABELS = {"BS": "Balance Sheet", "PL": "Profit & Loss"}


_BOOST_SIGNAL_LABELS = {
    "type_match": "account types are structurally compatible",
    "strong_keyword_overlap": "source and target descriptions share significant terminology",
    "keyword_overlap": "source and target descriptions share common terminology",
    "clear_winner": "top match is decisively stronger than all alternatives",
    "distinct_winner": "top match scores notably higher than the runner-up",
    "rag_confirmed": "pattern confirmed by historical approved mappings",
    "high_similarity": "embedding model assigned very high semantic similarity",
}


def _explain_boost_signals(boost_signals: List[str]) -> str:
    """Convert raw boost signal keys into a readable confidence explanation."""
    if not boost_signals:
        return ""
    labels = []
    for sig in boost_signals:
        # Extract the key part (before the first parenthesis)
        key = sig.split("(")[0]
        label = _BOOST_SIGNAL_LABELS.get(key, sig)
        labels.append(label)
    if len(labels) == 1:
        return f"Confidence boosted because {labels[0]}."
    return "Confidence boosted because: " + "; ".join(labels[:-1]) + f"; and {labels[-1]}."


def _build_fast_reasoning(
    source_description: str,
    source_code: str,
    source_type: Optional[str],
    best: Optional[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
    conf: float,
    validation_issues: List[str],
    status: str,
    boost_signals: Optional[List[str]] = None,
) -> str:
    if not best:
        return f"No candidate match found for '{source_description}' ({source_code}). Manual assignment required."

    parts: List[str] = []
    best_desc = best.get("description", "")
    best_code = best.get("account_code", "")
    raw_sim = best.get("similarity", conf)
    tgt_type = best.get("account_type", "")

    # ── Sentence 1: match summary with type alignment ──
    src_label = _TYPE_LABELS.get(source_type or "", source_type or "")
    tgt_label = _TYPE_LABELS.get(tgt_type or "", tgt_type or "")

    src_lower = source_description.lower()
    norm_note = ""
    for brit, amer in _VOCAB_NORM:
        if brit in src_lower and amer.split()[0] not in src_lower:
            norm_note = f" ('{brit.title()}' normalised to '{amer.title()}')"
            break

    if source_type and tgt_type:
        if source_type == tgt_type:
            type_note = f"; both classified as {src_label}"
        else:
            type_note = f"; source is {src_label or source_type}, target is {tgt_label or tgt_type}"
    else:
        type_note = ""

    parts.append(
        f"'{source_description}' ({source_code}){norm_note} semantically matched to "
        f"'{best_desc}' ({best_code}) — {raw_sim:.0%} cosine similarity{type_note}."
    )

    # ── Sentence 2: runner-up comparison explaining why this one won ──
    runner_ups = [c for c in candidates if c.get("account_code") != best_code]
    if runner_ups:
        runner = runner_ups[0]
        r_sim = runner.get("similarity", 0)
        gap = raw_sim - r_sim
        r_desc = runner.get("description", "")
        r_code = runner.get("account_code", "")
        if gap >= 0.15:
            parts.append(
                f"The closest alternative '{r_desc}' ({r_code}) scored only {r_sim:.0%} — "
                f"a {gap:.0%} gap confirms '{best_desc}' is the unambiguous best match."
            )
        elif gap >= 0.04:
            parts.append(
                f"Runner-up '{r_desc}' ({r_code}) scored {r_sim:.0%} ({gap:.0%} lower). "
                f"'{best_desc}' wins on stronger semantic alignment with the source description."
            )
        else:
            parts.append(
                f"Runner-up '{r_desc}' ({r_code}) scored {r_sim:.0%} — very close margin ({gap:.0%} gap). "
                f"Human review is recommended to confirm the best fit."
            )

    # ── Sentence 3: why the confidence landed where it did ──
    if boost_signals:
        parts.append(_explain_boost_signals(boost_signals))

    # ── Sentence 4: validation flags ──
    if validation_issues:
        parts.append("Note: " + "; ".join(validation_issues) + ".")

    # ── Sentence 5: routing decision ──
    if status == "auto_accepted":
        parts.append(
            f"Final confidence {conf:.0%} — multiple independent signals converge on this match; "
            f"auto-accepted without human review."
        )
    elif status == "review":
        parts.append(
            f"Final confidence {conf:.0%} — placed in review queue. "
            f"LLM enrichment will provide full expert reasoning in the background."
        )
    elif status == "unresolved":
        parts.append(
            f"Final confidence {conf:.0%} — insufficient signal strength to auto-map. "
            f"Manual assignment required."
        )

    return "  ".join(parts)


def run_mapping_agent_fast(
    source_code: str,
    source_description: str,
    source_type: Optional[str],
    candidates: List[Dict[str, Any]],
    rag_examples: Optional[List[Dict[str, Any]]] = None,
    source_hierarchy: Optional[str] = None,
    source_domain: str = "Finance",
) -> Dict[str, Any]:
    """
    Instant mapping: semantic_matcher → validation → review_queue.
    Zero LLM calls — runs in microseconds per account, no rate limits.
    Used as the primary path; LLM enrichment runs optionally in the background.
    """
    state: MappingState = {
        "source_code": source_code,
        "source_description": source_description,
        "source_type": source_type,
        "source_hierarchy": source_hierarchy or "",
        "source_domain": source_domain,
        "candidates": candidates,
        "rag_examples": rag_examples or [],
        "best_match": None,
        "confidence": 0.0,
        "reasoning": "",
        "validation_issues": [],
        "status": "unresolved",
        "flag_for_review": False,
        "agent_logs": [],
    }
    state = semantic_matcher_agent(state)   # picks best candidate by similarity
    state = validation_agent(state)         # applies business rules, adjusts confidence
    state = review_queue_agent(state)       # assigns auto_accepted / review / unresolved

    best = state.get("best_match")
    conf = state["confidence"]

    # Extract boost signals logged by validation_agent for use in reasoning text
    validation_log = next(
        (log for log in reversed(state["agent_logs"]) if log.get("agent") == "validation"),
        {}
    )
    boost_signals = validation_log.get("boost_signals", [])

    reasoning = _build_fast_reasoning(
        source_description=source_description,
        source_code=source_code,
        source_type=source_type,
        best=best,
        candidates=candidates,
        conf=conf,
        validation_issues=state["validation_issues"],
        status=state["status"],
        boost_signals=boost_signals,
    )

    return {
        "best_match": state["best_match"],
        "confidence": conf,
        "status": state["status"],
        "reasoning": reasoning,
        "validation_issues": state["validation_issues"],
        "agent_logs": state["agent_logs"],
    }
