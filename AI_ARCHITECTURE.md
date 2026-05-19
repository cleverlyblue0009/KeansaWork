# AI Architecture — Keanesa COA Mapping Platform

## Overview

The AI pipeline maps source Chart of Accounts (COA) entries to a target/GCOA using a two-phase agentic architecture:

- **Phase 1 (synchronous, instant):** Pure Python agents — no API calls, completes in under 100ms for any size file
- **Phase 2 (asynchronous, background):** LLM reasoning workers — run after results are already committed, enrich every mapping with expert-level explanations

The user sees results the moment Phase 1 finishes. Phase 2 runs invisibly in the background, updating reasoning text and upgrading confidence/status where the LLM is more certain than the embedding alone.

---

## High-Level Flow

```
User triggers "Run AI Mapping"
        │
        ▼
HTTP POST /sessions/{id}/run-ai
        │  returns instantly: { job_id, status: "queued" }
        │
        ▼
FastAPI BackgroundTask: _run_mapping_background()
        │
        ├── [Worker 0] Domain Detector
        │       detects domain from account sample (heuristic → LLM fallback)
        │
        ├── [Worker 1] Embedding Worker
        │       encodes all target accounts → pgvector (sentence-transformers)
        │
        ├── [Worker 2] Candidate Retriever
        │       for each source account: cosine similarity search → top-K candidates
        │
        ├── [Worker 3] RAG Retriever
        │       for each source account: keyword search → historical approved examples
        │
        ├── [Worker 4] Fast-Path Agent Pipeline  ← INSTANT, zero LLM
        │       for each account:
        │           Agent A → Semantic Matcher
        │           Agent B → Validation + Multi-Signal Scorer
        │           Agent C → Review Queue Router
        │       all results committed to DB in one transaction
        │
        ├── [Socket] mapping:updated emitted → frontend refreshes
        │
        └── [Worker 5] LLM Enrichment Workers  ← BACKGROUND, async
                for every mapped account (in batches of 5):
                    Agent A → Semantic Matcher
                    Agent D → LLM Reasoning (Groq)
                    Agent B → Validation + Multi-Signal Scorer
                    Agent C → Review Queue Router
                each batch committed → mapping:enriched emitted → frontend refreshes
```

---

## Worker Descriptions

### Worker 0 — Domain Detector
**File:** `backend/app/services/domain_detector.py`

Runs once per mapping job. Classifies the source file into a domain (Finance, SupplyChain, Pharma, HR, IT, Healthcare, or any free-form LLM label) so that the agents can apply domain-appropriate vocabulary normalization.

**Step 1 — Keyword heuristic (no API call):**
Scores each known domain by how many of its keywords appear in the first 15 account descriptions and column headers. If a non-Finance domain wins with ≥30% of total hits, it is accepted immediately without an LLM call.

**Step 2 — LLM free-form detection (Groq, fallback only):**
If the keyword heuristic is ambiguous or returns Finance as the default, a single Groq call (llama-3.1-8b-instant, smallest/cheapest model) classifies the domain. Returns any label — not restricted to a fixed list. Runs in a thread pool so the async event loop is not blocked.

The detected domain is stored on the `MappingSession` record and passed into every agent call downstream.

---

### Worker 1 — Embedding Worker
**File:** `backend/app/services/embedding_service.py`

**Model:** `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, ~80MB, loaded once as a lazy singleton)

Generates and stores vector embeddings for all target GCOA accounts. Each account is represented as a rich semantic document:

```
"ACCOUNT_CODE | Description | Account Type Label | Parent: PARENT_CODE | extra_col: val"
```

Type labels are expanded for embedding quality: `BS` → `"Balance Sheet"`, `PL` → `"Profit & Loss"`. Placeholder types (`"N/A"`, `"UNKNOWN"`) are omitted entirely — including noise degrades embedding quality.

CPU-bound encoding runs in a `ThreadPoolExecutor` (`max_workers=2`) via `loop.run_in_executor()` so it never blocks the asyncio event loop. Embeddings are upserted into the `embedding_vectors` table (pgvector, cosine distance index).

---

### Worker 2 — Candidate Retriever
**File:** `backend/app/services/embedding_service.py` → `get_top_candidates()`

For each source account, builds the same semantic document format and executes a pgvector cosine similarity search against all target account embeddings in the session's target file:

```sql
SELECT ..., 1 - (ev.embedding <=> CAST(:vec AS vector)) AS similarity
FROM embedding_vectors ev
JOIN chart_of_accounts coa ON coa.id = ev.account_id
WHERE coa.file_id = :file_id
ORDER BY ev.embedding <=> CAST(:vec AS vector)
LIMIT :top_k * 3   -- fetch extra for deduplication
```

Results are deduplicated by `account_code` (same GCOA may have been re-uploaded) keeping the highest-similarity entry. The final top-K candidates are returned as a ranked list with similarity scores.

**Config:** `SIMILARITY_TOP_K = 5` (top 5 candidates per source account)

---

### Worker 3 — RAG Retriever
**File:** `backend/app/services/rag_service.py`

Retrieves historical approved mappings from the `mapping_training_data` table that are semantically related to the current source account. These serve as few-shot examples in the LLM Reasoning prompt.

**Retrieval:** Full-text keyword search on `source_description` (up to 4 words from the source account, filtered by `source_type`). Returns up to 5 examples ordered by confidence descending.

**Feedback loop:** Every time a human approves or manually remaps a mapping, `record_feedback()` writes it to `mapping_training_data`. Over time, the system accumulates domain-specific ground truth that improves LLM prompt quality for similar future mappings.

---

### Worker 4 — Fast-Path Agent Pipeline
**File:** `backend/app/agents/mapping_graph.py` → `run_mapping_agent_fast()`

The primary mapping path. Runs synchronously (plain `def`, no `async`) per account. Zero LLM calls. 100 accounts complete in ~50ms total.

Executes three agents in sequence:

#### Agent A — Semantic Matcher

Picks the top candidate from the pgvector results and sets initial confidence equal to the raw cosine similarity score. Logs candidate count and similarity.

```
Input:  candidates[] (ranked by cosine similarity)
Output: best_match (candidates[0]), confidence = similarity score
```

#### Agent B — Validation + Multi-Signal Scorer

The most important agent. Two-pass design:

**Pass A — Penalties** (applied first, cannot be overcome by boosters)

| Rule | Condition | Confidence Multiplier |
|---|---|---|
| Finance structural mismatch | Source is BS/PL, target is the other | ×0.65 |
| Cross-domain type difference | Types differ but neither is BS/PL | ×0.92 (soft) |
| Asset ↔ Liability swap | Both BS, but code range crosses 2000 boundary | ×0.72 |
| Long-term → current liability | Source has non-current keywords, target has current keywords | ×0.70 |
| Very low similarity | Raw cosine < 0.45 | ×0.80 |

The Finance structural mismatch (BS↔PL) is a hard accounting rule: a Balance Sheet account can never map to a Profit & Loss account. This penalty is applied before any booster and is designed to be unrecoverable.

Cross-domain type mismatches (e.g., source type `"Direct"` vs target type `"PL"`) use a much softer penalty because different ERP and COA systems use entirely different type nomenclatures — they are not directly comparable.

**Pass B — Boosters** (independent positive signals, applied after penalties)

Each booster represents a genuinely independent piece of evidence. They only combine meaningfully when multiple signals agree, which is what high confidence should represent.

| Signal | Condition | Boost |
|---|---|---|
| Type alignment | Source and target account types match | +4% |
| Strong keyword overlap | Source/target descriptions share ≥40% Jaccard content words | +5% |
| Keyword overlap | Source/target descriptions share 20–40% content words | +3% |
| Clear winner | Top candidate beats runner-up by ≥18% | +5% |
| Distinct winner | Top candidate beats runner-up by 8–18% | +3% |
| RAG confirmation | A historical approved mapping shares content words with this pair | +4% |
| High raw similarity | Cosine similarity ≥ 88% | +3% |

Maximum possible boost: ~21% (all signals firing simultaneously).
Maximum realistic boost for a strong match: ~12–16% (3–4 signals agreeing).

**Sub-category overrides** also run in Pass A: if the source description mentions keywords like `"provision"`, `"overdraft"`, or `"accrual"`, the best_match is switched to a candidate with the preferred account code prefix before any penalty or booster is applied.

#### Agent C — Review Queue Router

Routes the account to one of three statuses based on the calibrated confidence:

| Confidence | flag_for_review | Status |
|---|---|---|
| ≥ 0.85 | false | `auto_accepted` |
| ≥ 0.72 | any | `review` |
| < 0.72 | any | `unresolved` |

The reasoning string is built from the agent log, explaining: what matched, why the runner-up was rejected, which boosters fired, any validation flags, and the routing decision — all without any LLM call.

---

### Worker 5 — LLM Enrichment Workers
**File:** `backend/app/services/mapping_service.py` → `_enrich_with_llm()`

Scheduled as an `asyncio.create_task()` fire-and-forget task after Phase 1 commits. Runs the full 4-agent LangGraph pipeline (including LLM Reasoning) for every mapped account.

**Batching:** 5 accounts per batch, 2.5 seconds between batches. This respects Groq's rate limits and avoids spikes. For 100 accounts: 20 batches × 2.5s = ~50 seconds total enrichment time.

**Per batch:**
1. Runs 5 concurrent `run_mapping_agent()` calls via `asyncio.gather()`
2. Opens a fresh DB session (original request session is long closed) and upserts reasoning
3. If LLM confidence exceeds previous confidence by >5% and account was in `review`, upgrades to `auto_accepted`
4. Emits `mapping:enriched` Socket.IO event → frontend silently refreshes that batch

**Fallback chain (inside LLM Reasoning agent):**
1. Try `llama-3.3-70b-versatile` (primary, highest quality)
2. Try `llama-3.1-8b-instant` (fallback, if primary rate-limits)
3. Return structured degraded reasoning string (never fails silently)

Each model attempt uses exponential backoff: 1s → 2s → 4s → 8s before giving up and trying the next model.

---

## The 4-Agent LangGraph Pipeline (Full Path)

**File:** `backend/app/agents/mapping_graph.py`

Used only in the background enrichment pass (Worker 5). The graph is compiled once and cached as a module-level singleton.

```
semantic_matcher
      │
      ├── candidates exist → llm_reasoning
      │                             │
      │                             ▼
      │                         validation
      │                             │
      └── no candidates → validation
                                    │
                                    ▼
                              review_queue
                                    │
                                    ▼
                                   END
```

**Agent A — Semantic Matcher** (same as fast path)
Picks top candidate, sets initial confidence from cosine similarity.

**Agent D — LLM Reasoning** (only in full pipeline)
Constructs a structured prompt with:
- System prompt: IFRS/GAAP rules, vocabulary normalization table (British/Indian English → standard), sub-category rules, confidence scoring guidance
- User prompt: source account details, top-5 candidates with similarity scores, domain context, up to 5 RAG examples
- Requested output: enforced JSON with `best_match_code`, `confidence`, `reasoning` (mandatory 2-4 sentences), `reasoning_signals`, `alternative_matches`, `flag_for_review`

The LLM may switch the best match to a different candidate if it determines the semantic matcher chose wrong (e.g., the second-ranked candidate is a better accounting fit than the highest cosine similarity result).

**Agent B — Validation + Multi-Signal Scorer** (same rules as fast path, applied after LLM may have switched the match)

**Agent C — Review Queue Router** (same thresholds as fast path)

---

## Confidence Calibration — Example

**Input:** `"Investigator site fees and patient stipends"` (type: `R&D`, domain: `Pharma`)

**Candidates:**
1. `PHARMA-RD-1400 — Clinical Site and Patient Costs` (similarity: 84%)
2. `PHARMA-RD-1300 — Clinical Data and Biostatistics` (similarity: 61%)
3. `PHARMA-RD-1600 — Formulation and Drug Development` (similarity: 55%)

**Fast-path computation:**

| Step | Value |
|---|---|
| Agent A picks candidate 1 | base confidence = 84% |
| Penalty: no type mismatch (both R&D) | no change |
| Penalty: no sub-category conflict | no change |
| Penalty: similarity ≥ 0.45 | no change |
| Booster: type_match(R&D) | +4% → 88% |
| Booster: keyword_overlap(29%) — "site", "patient" | +3% → 91% |
| Booster: clear_winner(gap=23%) | +5% → 96% |
| Agent C routing | **96% ≥ 85% → auto_accepted** |

**Reasoning output:**
> `'Investigator site fees and patient stipends' (PH-RD-015) semantically matched to 'Clinical Site and Patient Costs' (PHARMA-RD-1400) — 84% cosine similarity; both classified as R&D.  The closest alternative 'Clinical Data and Biostatistics' (PHARMA-RD-1300) scored only 61% — a 23% gap confirms 'Clinical Site and Patient Costs' is the unambiguous best match.  Confidence boosted because: account types are structurally compatible; source and target descriptions share common terminology; and top match is decisively stronger than all alternatives.  Final confidence 96% — multiple independent signals converge on this match; auto-accepted without human review.`

---

## Stale Mapping Synchronization

**File:** `backend/app/services/sync_service.py`

When a user edits an account inline in the COA grid:
1. The COA router saves the change and calls `SyncService.mark_mappings_stale(account_id)`
2. All `AccountMapping` rows where `source_account_id = account_id OR target_account_id = account_id` are set `is_stale = True`
3. A `account:changed` Socket.IO event is emitted with the count of affected sessions
4. Frontend shows a warning notification with `Remap with AI` and `Review Manually` buttons
5. On remap: the fast-path pipeline runs with `force_remap=True`, skipping the "already mapped" check, and resets `is_stale = False` and `sync_status = "synced"` on completion

---

## Data Stores

| Store | Purpose | Technology |
|---|---|---|
| `chart_of_accounts` | Parsed account rows from uploaded files | PostgreSQL |
| `embedding_vectors` | 384-dim sentence-transformer vectors per account | PostgreSQL + pgvector |
| `mapping_sessions` | Session metadata, stats, domain, status | PostgreSQL |
| `account_mappings` | One row per source account per session: match, confidence, status, reasoning | PostgreSQL |
| `mapping_training_data` | Human-approved pairs used as RAG few-shot examples | PostgreSQL |
| `ai_reasoning_logs` | Per-agent execution logs for auditability | PostgreSQL |
| Job state | `{session_id → progress, status, message}` for polling | In-memory dict (bounded, 200 entries) |

---

## Configuration

All thresholds are in `backend/app/config.py` and overridable via environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `HIGH_CONFIDENCE_THRESHOLD` | `0.85` | Minimum multi-signal confidence for auto-accept |
| `MEDIUM_CONFIDENCE_THRESHOLD` | `0.72` | Minimum confidence for review (below → unresolved) |
| `SIMILARITY_TOP_K` | `5` | Candidates retrieved per account from pgvector |
| `EMBEDDING_BATCH_SIZE` | `100` | Accounts encoded per sentence-transformers call |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Primary LLM for reasoning enrichment |
| `GROQ_FALLBACK_MODEL` | `llama-3.1-8b-instant` | Fallback when primary is rate-limited |

---

## Design Decisions

**Why two phases instead of just LLM?**
LLM API calls have rate limits and add latency (1–3s per account). For 100 accounts, sequential LLM calls would take 2–5 minutes. The fast path produces correct matches immediately using embedding similarity + deterministic business rules. The LLM adds expert natural-language reasoning in the background without blocking the user.

**Why multi-signal confidence instead of raw similarity?**
Raw cosine similarity from `all-MiniLM-L6-v2` is calibrated against a general text corpus. For specialized domain terminology (Pharma, Supply Chain), a 0.84 similarity for a correct domain match and a 0.81 for a wrong match may look identical. Adding independent signals (type alignment, keyword overlap, candidate gap, RAG confirmation) makes confidence a genuine measure of convergent evidence rather than a single number from one model.

**Why not lower the thresholds as a shortcut?**
Lowering thresholds without fixing confidence calibration would accept bad matches silently. The multi-signal booster approach means that only accounts where multiple independent signals agree reach the auto-accept threshold — which is what high confidence should actually mean.

**Why is the BS↔PL penalty unrecoverable (×0.65)?**
This is a hard accounting rule with zero legitimate exceptions. A Balance Sheet account (asset, liability, equity) can never represent the same concept as a Profit & Loss account (revenue, expense). No amount of semantic similarity or booster signals can overcome a fundamental structural violation.

**Why is the cross-domain type mismatch only a soft penalty (×0.92)?**
Different ERP systems use entirely different type nomenclatures. A pharma COA may type accounts as `"R&D"` while the target GCOA uses `"PL"`. These are not structurally incompatible — they are just different labeling conventions. The soft penalty flags it without destroying the match.
