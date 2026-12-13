# Talent Market Scout Agent — 1-Page Write-Up

## Architecture
I built the agent as an explicit LangGraph `StateGraph` (`src/talent_scout/graph.py`) with a typed `ScoutState` (`src/talent_scout/state.py`) and Pydantic v2 models (`src/talent_scout/schemas.py`) for every structured input and output.

The graph flows through:
`intake -> assess_clarity -> [route_clarity] -> (clarify_hitl | plan_search) -> [route_after_plan] -> (review_plan_hitl | fetch_postings) -> [route_postings] -> (broaden_search -> fetch_postings | prepare_batches) -> [route_batches via Send] -> analyze_batch* -> synthesize_brief`

I structured it this way for two reasons:
- **Explicit graph routing over black-box loops:** Both core decisions—whether to pause for clarification (`route_clarity`) and whether to broaden and retry up to twice (`route_postings`)—live in conditional edges reading typed state fields. That makes every branch easy to trace, test, and explain.
- **Keep math out of the LLM:** The LLM handles language judgment (generating clarifying questions, planning search variants, merging skill spellings like `Postgres` and `PostgreSQL`, and writing the brief summary). Deduplication, salary period/currency normalization, `salary_is_predicted` filtering, median/IQR percentiles, and confidence thresholds all run in Python so every number traces back to real postings. For 200+ postings, `route_batches` fans out 60-posting chunks via LangGraph's `Send` API and merges them with an `operator.add` reducer.

## Human-in-the-Loop
The graph pauses at `clarify_hitl` using LangGraph's `interrupt()` whenever `assess_clarity` flags a generic role (like `"Engineer"`) or a broad region (like `"Texas"`), while clear queries (like `"Data Analyst, Bangalore"`) skip the pause via a deterministic fast-path. State is saved under `MemorySaver` keyed by `thread_id`, and when the user replies, the CLI or FastAPI backend resumes the exact thread with `Command(resume={"answers": ...})`. If the user gives a vague answer (like `"not sure"`), the node logs an assumption and moves forward instead of looping. There is also an opt-in second `interrupt()` (`review_plan_hitl`) to approve or edit the search plan before fetching, plus `InMemoryStore` to remember user currency preferences across runs.

## Failure Modes (Honest Assessment)
- **Skill undercounting from truncated descriptions:** Adzuna's `/search` API returns description excerpts rather than full job posts. In live Bangalore runs, core skills like `SQL` appeared artificially low because requirements lower in the JD were cut off, and we avoid scraping target pages to respect publisher terms.
- **Low pay disclosure & noisy ranges:** Excluding Adzuna-predicted salaries (`salary_is_predicted == 1`) keeps disclosure rates honest, but in low-disclosure markets median/IQR rests on a small subset of postings and can be skewed by OTE or wide ranges.
- **Fallback skew:** Without Adzuna/JSearch keys, the free fallback APIs (Remotive, Arbeitnow, The Muse) skew heavily toward remote tech jobs, leaving local non-tech searches with thin samples.
- **LLM quota & schema hiccups:** Handled via a fallback model, deterministic `SearchPlan`/skill fallbacks, clamping `evidence_count` to real observed bounds, and an emergency Python brief builder.

## What's Next
1. **Persistent Postgres backend (`PostgresSaver` + `PostgresStore`)** so paused runs and saved preferences survive server restarts.
2. **Full-JD feeds & live FX rates** to eliminate excerpt truncation and static currency conversion.
3. **Automated evals & trend history** using Adzuna's historical endpoints and a labeled golden set to track skill-extraction accuracy over time.
