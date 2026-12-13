# Talent Market Scout Agent

Talent Market Scout is an AI agent built with **LangGraph** and **LangChain**. You give it a hiring request (like *"Data Analyst, Bangalore"* or *"Engineer, Texas"*), it asks clarifying questions if the request is too broad, pulls real job postings, and turns them into a short market brief with open job volume, pay ranges, top skills, and hiring difficulty.

---

## What It Does

1. **Takes your hiring request** (`role`, `location`, and optional details like seniority, work mode, or currency).
2. **Asks before guessing (Human-in-the-Loop):**
   - If the request is vague (for example, `"Engineer, Texas"`), the agent pauses and asks 1 to 3 quick questions, then picks up right where it left off once you answer.
   - If the request is already clear (for example, `"Data Analyst, Bangalore"`), it skips the pause and goes straight to searching.
3. **Gathers and cleans real job postings:** Drafts a search plan, calls the Jobs API tool, removes duplicate listings, and normalizes salaries into one currency and annual period (excluding predicted estimates from employer-disclosed pay). If too few postings come back, it widens the search up to 2 times.
4. **Analyses in batches and writes the brief:** Splits larger result sets (200+ postings) into parallel batches, merges skill spelling variants (like `Postgres` and `PostgreSQL`), and produces a structured **Market Brief** in both **JSON** and **Markdown** with confidence tags (`High`, `Medium`, `Low`) and a single Hiring Outlook (`Favourable`, `Competitive`, or `Hard to fill`).

---

## Setup

### 1. Clone the repo and install Python dependencies
```bash
git clone https://github.com/brobengali/scout-agent.git
cd scout-agent

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
pip install -e . --no-build-isolation --no-deps
```

### 2. Add your API keys
Copy `.env.example` to `.env` and add your keys:
```bash
cp .env.example .env
```
- **`GOOGLE_API_KEY`** *(required)* — Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).
- **`ADZUNA_APP_ID` and `ADZUNA_APP_KEY`** *(recommended)* — Free keys from [Adzuna Developer](https://developer.adzuna.com/).
- **`RAPIDAPI_KEY`** *(optional)* — For JSearch if you prefer RapidAPI.

*(If you don't add Adzuna or RapidAPI keys, the agent automatically falls back to free public APIs—Remotive, Arbeitnow, and The Muse—and notes that in the brief's run notes.)*

---

## How to Run It

### Option 1: Web UI (FastAPI + Next.js)
Start the backend in one terminal:
```bash
uvicorn api:app --reload --port 8000
```
Start the frontend in a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:3001** in your browser.

### Option 2: Command Line (CLI)
```bash
# Clear request (runs straight through)
python -m talent_scout.cli "Data Analyst, Bangalore" --out-dir ./output_bangalore

# Ambiguous request (pauses and asks clarifying questions in the terminal)
python -m talent_scout.cli "Engineer, Texas" --out-dir ./output_texas
```
*(If you skipped `pip install -e .`, run with `PYTHONPATH=src` on macOS/Linux or `$env:PYTHONPATH = "src"` in PowerShell.)*

### Option 3: Run the Tests
```bash
python -m pytest -v
```

---

## Confidence Tag Thresholds

Every insight includes a confidence tag based on how many real postings support it:
- **High (15+ postings):** Solid sample size; safe to share directly.
- **Medium (5–14 postings):** Useful directional signal, but sensitive to outliers; share with a caveat.
- **Low (under 5 postings):** Thin sample; treat as directional only.

---

## Known Limitations

- **Truncated job descriptions:** Adzuna's search endpoint returns short description excerpts rather than full job pages, so skills listed near the bottom of a posting can be undercounted.
- **Static exchange rates:** Multi-currency pay conversion uses a fixed USD lookup table in `src/talent_scout/config.py` instead of live daily FX rates.
- **Public fallback skew:** When Adzuna keys are missing or exhausted, the no-key fallback APIs (Remotive, Arbeitnow, The Muse) lean toward remote tech roles, so local non-tech queries can return small samples.
- **In-memory state:** `MemorySaver` and `InMemoryStore` keep paused threads and saved currency preferences in RAM; restarting the backend clears them.
