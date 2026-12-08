# Campus Helpdesk Assistant: Multi-Agent RAG

A helpdesk for student questions about **attendance, examinations, fees and the library**. It answers
from college documents with **cited sources**, detects **conflicting circulars**, and sends
**unresolved or exceptional cases to staff** for approval before anything reaches a student.

Built with **CrewAI** (collaborating agents), **LangGraph** (routing, shared state, human-approval pause),
the **A2A protocol** (specialist agent in a separate process), **RAG** over PDF policies, and **n8n**
(trigger, email, logging).

![workflow](diagrams/workflow.png)

---

## 1. What happens to a question

| Situation | What the system does |
|---|---|
| Clear answer in the documents | Cited answer is **auto-approved** and emailed |
| Two documents disagree, newer one **explicitly supersedes** the older | Newer rule applied automatically; both are cited |
| Two documents disagree, **no explicit supersession** | Both rules shown, **escalated to staff** |
| Request needs discretion (condonation, fee deferment, ...) | **Escalated to staff** |
| Topic not in any document | Honest "not found" reply, **escalated to staff** |
| Documents mention a topic but state no amount (e.g. supplementary exam fee) | Reviewer catches it, **escalated** (redrafting can't invent evidence) |
| Draft contains an invented number / fake citation | Reviewer rejects it; the agent **redrafts** (max 2 times), then escalates |
| Specialist agent unreachable | **Escalated**, never auto-approved (fail-safe) |

Staff can **Approve**, **Edit & approve**, or **Reject**. n8n emails approved answers and logs every outcome.

## 2. Agents and tools

| Component | Role |
|---|---|
| **Student Enquiry Agent** (CrewAI) | Drafts a student-facing answer from the evidence and the specialist's ruling |
| **Response Reviewer** (CrewAI) | Critiques the draft; the Enquiry Agent then fixes what it raised |
| **Policy Specialist** (separate process, **A2A**) | Detects conflicts, decides which rule prevails, flags discretionary requests, drafts a cited ruling |
| **Deterministic review gate** (`analysis/review_logic.py`) | Hard checks no LLM can talk its way past: valid citations, every number grounded in its cited clause, conflicts disclosed, no unstated amounts |
| **LangGraph** | The workflow: routing, revision loop, shared state, `interrupt()` pause for staff |
| **RAG** | One chunk per clause with page / section / issue date, so every claim is citable as `[file, page, §clause]` |
| **n8n** | Intake webhook, result webhook, SMTP email, append-only log |

**Why a deterministic gate next to the LLM reviewer?** An LLM reviewer can be persuaded or can slip. The gate
is code: a hallucinated "Rs. 900" is rejected every time. The LLM improves wording; code guarantees grounding.

**Why is the specialist not a CrewAI agent?** That is the point of A2A: the caller only sees an Agent Card and
a message contract, never what is inside. The specialist runs its own process and its own copy of the documents.

## 3. Project layout

```
docs/                      6 sample PDFs (fictional college) with planted conflicts and gaps
scripts/                   generate_sample_docs, make_n8n_workflows, run_demo_scenarios,
                           verify_email, check_live_setup
src/rag/                   ingest.py (PDF -> clauses), retriever.py (TF-IDF + evidence check)
src/analysis/              policy_logic.py (conflicts, supersession, exceptions), review_logic.py (gate)
src/a2a_specialist/        server.py (A2A server), client.py (A2A client + exchange log), core.py
src/agents/crew.py         CrewAI Enquiry + Reviewer crew (and an offline stand-in)
src/graph/                 state, topology (wiring defined once), nodes, workflow (LangGraph), runners
src/service.py, api.py     tickets (SQLite + audit trail), n8n notifier, Flask REST API
src/ui/approval.py         Gradio staff panel
n8n/                       importable workflows: helpdesk_intake.json, helpdesk_result.json
diagrams/                  workflow.png / .svg / .dot
tests/                     56 tests (python run_all_tests.py)
evidence/                  put your submission evidence here (see section 6)
```

## 4. Setup (live mode)

**Prerequisites:** Python 3.10-3.13, an LLM (Gemini API key *or* Ollama), n8n, a Gmail **test** account with an
App Password.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then edit it (never commit .env)
python scripts/check_live_setup.py                     # checklist - fix every [!!]
```

**Start the services (4 terminals):**

```bash
python -m src.a2a_specialist.server --port 9001        # 1. Policy Specialist (A2A)
python -m src.api                                      # 2. Backend API + workflow  :8000
python -m src.ui.approval                              # 3. Staff panel             :7860
npx n8n                                                # 4. n8n                     :5678
```

**n8n (once):**
1. Import `n8n/helpdesk_intake.json` and `n8n/helpdesk_result.json`.
2. In *Result*: edit `from_email` / `to_email` in **Config**; open **Email the answer** and choose your SMTP
   credential (Gmail: `smtp.gmail.com`, port 465, SSL, App Password).
3. If n8n runs in Docker, change `backend_url` in the intake **Config** node to `http://host.docker.internal:8000`.
4. **Activate** both workflows. Copy the *production* webhook URL of the Result workflow into `N8N_RESULT_WEBHOOK`.

**Try it:**

```bash
curl -X POST http://localhost:5678/webhook/helpdesk-enquiry \
     -H "Content-Type: application/json" \
     -d '{"question": "What is the minimum attendance required for exams?"}'
# -> status: pending_approval. Open http://localhost:7860, approve it, then check the test inbox.
```

Sample questions: `What is the library fine per day?` (clean) | `What is the late fee for paying tuition after
the due date?` (conflict auto-resolved) | `What is the minimum attendance required for exams?` (unresolved
conflict) | `Can I defer my fees because my scholarship is delayed?` (exceptional) | `What is the fee for a
supplementary exam?` (gap) | `What are the hostel mess charges?` (not covered).

## 5. Tests and the offline dry run

```bash
python run_all_tests.py        # 56 tests, no API key, no frameworks needed
HELPDESK_MODE=offline python scripts/run_demo_scenarios.py --spawn-specialist
```

Offline mode swaps the LLM and CrewAI for deterministic stand-ins so the plumbing can be checked anywhere.
**Its output is a dry run, not evidence** (see `evidence/offline_dry_run/`, labelled as such).

## 6. Producing your submission evidence (live mode)

| Requirement | How to produce it | Where it lands |
|---|---|---|
| RAG with citations | Run the scenarios; every answer carries `[file, page, §clause]` | `evidence/scenario_report.md` |
| Real A2A exchange (separate process) | Agent Card fetch + `message/send` round trips are logged by client and server | `evidence/a2a_exchange.jsonl`, `a2a_server_log.jsonl` |
| Conflict handling | Scenarios S2 (auto-resolved) and S3 (unresolved -> staff) | `scenario_report.md` |
| Approval **and** rejection | S3 approve, S5 edit, S4 reject (decision, reviewer, note, audit trail) | `scenario_report.md` |
| Email actually **received** | `python scripts/verify_email.py <ticket_id>` + screenshot of the inbox | `evidence/email_receipt_<id>.json` |
| n8n workflow | Exported JSON + screenshot of a successful execution | `n8n/`, `evidence/` |
| Workflow diagram | `diagrams/workflow.png` | included |

Run `python scripts/run_demo_scenarios.py` with the live stack up (it prints the ticket ids to verify).

## 7. Design decisions worth explaining in a viva

- **One chunk per clause** instead of fixed-size windows: a rule is never cut in half, citations are exact.
- **Evidence check uses two signals**, not one: a similarity score alone judged "hostel mess charges" as
  relevant because "charges" matches "processing charges"; checking that the question's words occur in *any*
  document fixed it.
- **A conflict needs numbers that measure the same thing**: "75% attendance" vs "40% of CIE marks" is not a conflict.
- **Only explicit supersession resolves a conflict.** A newer circular that says "other provisions continue to
  apply" is ambiguous, so a human decides. Guessing "newer wins" would be a legal judgement the system shouldn't make.
- **A2A is spoken at the wire level** (JSON-RPC over HTTP; the server accepts both the 0.3 `message/send` and
  1.0 `SendMessage` method names and both Agent Card paths) because the official Python SDK's API changed
  between releases while the protocol did not. Swapping in the SDK later only touches `a2a_specialist/`.
- **The graph wiring is defined once** (`graph/topology.py`) and used by both LangGraph and the test runner.

## 8. Known limitations (please read)

- **Verified here (56 tests):** RAG, conflict/exception logic, review gate, A2A server and client across real
  processes, every workflow route, the REST API with a stub n8n, n8n workflow JSON structure, email-receipt parsing.
- **Not executable in my build environment, so NOT yet run by anyone:** the CrewAI crew against a real LLM, the
  LangGraph build (`interrupt` / `Command(resume=...)`), the Gradio panel, importing the n8n JSON into n8n,
  sending real email. They are written against the documented APIs, but **run
  `python scripts/check_live_setup.py --smoke` first** - it pushes a question through the real stack, checks
  that the pause/resume works, and tells you what to fix. Expect small version-related adjustments.
- **Model names** change quickly; `LLM_MODEL` is configurable. Verify it against your provider's list.
- Retrieval is **TF-IDF** (lexical). Questions that share no words with a clause can be missed; embeddings
  would help. The `Retriever` interface (`retrieve()`) is the only thing to replace.
- The LangGraph checkpointer is **in-memory**: a restart loses paused runs (tickets stay in SQLite but cannot
  resume). Use LangGraph's SQLite checkpointer for persistence.
- Conflict detection is **numeric**: it finds disagreeing figures, not contradictions in wording.
- Sample documents are fictional. Re-tune `WEAK_EVIDENCE_THRESHOLD` if you add your own.
