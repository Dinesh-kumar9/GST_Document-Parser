# GST Document Checker: Architecture

**For later.** The prototype follows [ARCHITECTURE.md](ARCHITECTURE.md). Use this fuller design only if the prototype goes on to real users.

**Status:** Draft 1, 29 December 2026
**Based on:** [PRD.md](PRD.md), draft 1. IDs such as C8 and F10 refer to the PRD.
**Covers:** version 1 (invoices). Nothing here should be built before the research gate in PRD section 3.

## 1. Summary

One Python codebase runs as three small processes: a **review screen**, an **API** and a **worker**. They share one database and one encrypted file store on a single server.

The PRD principle, "AI reads, code checks, a person decides", is enforced by the structure of the code, not only by prompts:

- **AI reads.** AI code can only return field values and suggestions. It has no way to set an invoice's status.
- **Code checks.** The 13 checks are pure functions. They do not call the AI, the network or the database.
- **A person decides.** Only a logged-in user's request can move an invoice out of Needs review.

Five points need a decision before or during the build. They are in [section 11](#11-prd-points-to-resolve).

## 2. System overview

```mermaid
flowchart LR
    user([Accounts assistant<br/>Senior accountant])
    subgraph server[One cloud server, Docker Compose]
        ui[Review screen<br/>Streamlit]
        api[API<br/>FastAPI]
        worker[Worker<br/>runs the pipeline]
        db[(Database<br/>SQLite, then PostgreSQL)]
        files[(Encrypted files)]
    end
    ai[AI providers]

    user -->|HTTPS| ui
    ui -->|HTTP, user's token| api
    api --> db
    api --> files
    worker --> db
    worker --> files
    worker -->|page images| ai
```

| Process | Does | Does not |
|---|---|---|
| Review screen | Shows batches, invoices, reasons and decision buttons | Touch the database or files directly |
| API | Login, uploads, decisions, exports; checks the firm on every request | Call AI providers |
| Worker | Prepares pages, reads, checks, routes, takes the second look, deletes expired documents | Accept requests from users |

**Why a separate worker.** A batch of 20 invoices takes longer than a web request should. The API saves the files, adds one job per invoice and returns at once. Jobs live in a database table, so version 1 needs no Redis or Celery.

**Why the screen goes through the API.** Firm separation (F10) is then enforced in one place, and Streamlit can be replaced later without touching the rest.

## 3. What happens to an invoice

```mermaid
flowchart TD
    A[Upload accepted] --> B[Prepare<br/>pages become images]
    B --> C1[Read A]
    B --> C2[Read B]
    C1 --> D[Normalise and compare]
    C2 --> D
    D --> E[Run C1–C13]
    E --> F{Route<br/>code only}
    F -->|No doubts| P[Passed]
    F -->|Any doubt| S[Second look<br/>at most 3 steps, suggestions only]
    S --> N[Needs review]
    B -.->|Failure after retries| N
    C1 -.->|Failure after retries| N
    C2 -.->|Failure after retries| N
    N --> H{Person decides}
    H --> H1[Approved]
    H --> H2[Corrected and approved]
    H --> H3[Rejected]
```

1. **Prepare.** Check the real file type, size and page count. Turn every PDF page into an image ourselves, so that a position returned by the AI maps back to the page for highlighting.
2. **Read twice, in parallel.** Each read returns text exactly as printed, or "not found", plus the page and area where it was seen.
3. **Normalise.** Code, not AI, turns printed text into dates, amounts and GSTINs. `1,00,000.00` and `100000` then count as the same value.
4. **Check.** Run C1–C13 on read A. If read B differs on a field that a check uses, run them on read B too. A failure in either counts.
5. **Route.** One function applies the "person must decide" rules and saves the reasons.
6. **Second look**, only for invoices already routed to review.

**Routing comes before the second look.** In the PRD, a failed check or a disagreement already sends the invoice to a person, whatever the second look finds. Saving the route first means the second look *cannot* clear an invoice. Its job is to help the reviewer with a suggested value and a reason.

The invoice appears in the queue when the second look ends or reaches its time limit, so a suggestion never changes under a reviewer.

**Failures go to a person.** A timeout, a refusal, bad AI output or an unreadable file leads to Needs review with a plain reason. Running out of free quota is not a failure: the job waits (section 7). No error path leads to Passed.

## 4. Code structure

```text
gst-document-checker/
├── PRD.md, ARCHITECTURE.md
├── pyproject.toml, Dockerfile, compose.yaml, .env.example
├── reference/                 Dated tables, each row with its official source
│   ├── gst_rates.csv
│   └── state_codes.csv
├── src/gstcheck/
│   ├── domain/                Invoice, Money, CheckResult, Route
│   ├── checks/                C1–C13, one small module per topic, and routing.py
│   ├── reading/               Page images, prompts, normalising, comparing
│   │   └── providers/         One adapter per AI provider, plus a fake for tests
│   ├── second_look/           The 3-step loop and its read-only tools
│   ├── pipeline/              Joins the steps; job queue; worker entry point
│   ├── storage/               Database models, repositories, encrypted files
│   ├── api/                   Routes, login, firm check
│   ├── ui/                    Streamlit pages
│   ├── export/                Excel now, Tally later (F12)
│   └── evaluation/            The test command (F8)
├── tests/
├── evals/                     Test invoices and answers; real ones stay out of Git
└── practice/                  Learning exercises; never imported by the product
```

**Dependency rule:** imports point inwards. `domain` imports nothing else from the project, and `checks` imports only `domain`. `reading` and `second_look` may not import the storage code that changes status. An automated test enforces this.

## 5. Key interfaces

### Checks

```python
class Outcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_APPLICABLE = "not_applicable"  # e.g. C7 when no quantity is printed
    CANNOT_CHECK = "cannot_check"      # e.g. C8 when the rate is unreadable

@dataclass(frozen=True)
class CheckResult:
    check_id: str            # "C8"
    outcome: Outcome
    message: str             # "Tax looks wrong. 18% of ₹10,000 is ₹1,800, but..."
    fields: tuple[str, ...]  # what the screen should highlight

def run_checks(invoice: Invoice, context: CheckContext) -> list[CheckResult]: ...
```

- `CheckContext` holds everything a check needs from outside: today's date in India, the client's GSTINs, state codes, dated rates, and possible duplicates. The pipeline fetches these first, so the checks need no database and M1 can be finished without one.
- `FAIL` and `CANNOT_CHECK` send the invoice to a person. `NOT_APPLICABLE` does not, but its reason is still shown.
- Money is always `Decimal`, never `float`. The ₹1 tolerance is defined once.

### AI providers

```python
class InvoiceReader(Protocol):
    def read(self, pages: list[PageImage], prompt: Prompt) -> ReadResult: ...
```

- `ReadResult` holds the fields plus the model version, tokens, cost and time.
- Settings choose the models: `READ_A_MODEL`, `READ_B_MODEL` and `SECOND_LOOK_MODEL` (F9).
- Each adapter uses the provider's structured output feature. Pydantic then validates the result again.

**Making two reads independent.** The same model with the same prompt tends to repeat its mistakes, and agreement then proves little. Read B should use a different prompt and field order, and ideally a different model. The test command reports how often both reads agree on a **wrong** value, because this is the error the product cannot see.

### Second look

The AI gets three tools: zoom into an area, look up this supplier's past invoices, and rerun the checks with a trial value. All are read-only. Code fixes the firm and client, so the AI cannot ask for another firm's data. Code also counts the steps, stops at three and logs each one (F4).

## 6. Data

```mermaid
erDiagram
    FIRM ||--o{ USER : has
    FIRM ||--o{ CLIENT : serves
    CLIENT ||--|{ CLIENT_GSTIN : "registered as"
    CLIENT ||--o{ BATCH : receives
    BATCH ||--|{ INVOICE : contains
    INVOICE ||--o{ AI_CALL : "read by"
    INVOICE ||--o{ CHECK_RESULT : produces
    INVOICE ||--o{ DECISION : "decided by"
    INVOICE ||--o{ AUDIT_EVENT : records
    INVOICE ||--o| FINGERPRINT : "identified by"
    INVOICE ||--o{ JOB : "processed by"
```

| Table | Notes |
|---|---|
| `client_gstin` | Separate, because one client can hold GSTINs in several states (C4) |
| `invoice` | Status, route reasons, final field values, file reference, delete-after date |
| `batch` | Client, uploader, and whether the invoices are made-up or real |
| `ai_call` | Every read and second-look step: model, prompt version, output, tokens, cost, time |
| `check_result` | One row per check and run, with a version for the rules and rate table |
| `decision` | Approve, correct or reject, with person and time |
| `audit_event` | Add-only: original value, changed value, person, time, model version (F6) |
| `fingerprint` | Keyed hash of client, supplier GSTIN, invoice number and financial year (C13) |
| `job` | Queue row with attempts, a lease and a "not before" time, so work resumes after a crash or a quota reset |

- Every table with customer data has a `firm_id` from its first version. Adding it later is risky.
- Nothing overwrites an AI read. Corrections are stored as new values beside the originals.
- The duplicate lookup and the saving of the fingerprint happen in one transaction. Otherwise two copies in the same batch could both pass. Rejected invoices do not count as duplicates.
- After a correction, the checks run again before the decision is saved. A person may approve despite a failed check, but must give a reason.

**SQLite to PostgreSQL.** Use SQLAlchemy and Alembic from M3, and move to PostgreSQL before the pilot (M5).

## 7. Free tier, cost and speed

**Decision (29 December 2026):** AI reading uses free tiers. This suits M2 to M4 with made-up invoices. It does not suit real customer invoices.

### Starting setup

| Role | Model | What is known |
|---|---|---|
| Read A | A Gemini Flash or Flash-Lite model | `gemini-3.8-flash` is listed as free [3]. Google shows free limits only inside AI Studio; users report as few as 20 requests a day for this model [4] |
| Read B | `qwen/qwen3.8-27b` on Groq | Accepts images and has a JSON mode [5]. Confirm the free limits on the account's limits page |
| Second look | Whichever has quota left | At most three calls per invoice |

Two providers give two separate quotas, and make the reads more independent. Check both limits before M2, and choose the Gemini model with the best daily limit that reads well enough. Keep limits in the settings, because providers change them without much notice.

### Made-up invoices only

Google's terms for unpaid use say that content is used to improve its products, that human reviewers may read it, and "Do not submit sensitive, confidential, or personal information" [6]. Invoices contain names, GSTINs and bank details. So:

- Each provider has a `real_documents_allowed` setting, which is **off** for free tiers. Each batch is marked made-up or real, and the worker refuses to send a real batch to a provider that is off.
- The 50 and 200 test invoices must be made up. For scans and photos, print some and scan or photograph them.
- Results on made-up invoices may look better than on real ones, so the report must say which were used.

### Working within daily limits

One full run of the 200 invoices needs about 700 calls: 400 reads, plus up to three second-look calls for each of roughly 100 invoices. That can take days on a free tier.

- **Wait, do not fail.** When a quota runs out, the job waits until the limit resets. Only real failures go to a person. The screen shows "Waiting for AI quota".
- **Never pay for the same read twice.** Save each AI answer by file, model and prompt version. A stopped test run then resumes, and changing a check needs no new calls.
- **Use the fake AI** for all automated tests.
- **Measure time without the waiting.** The 30-second target applies to processing. Report time spent waiting for quota separately.

### Before the pilot (M5)

Real invoices need one of these, chosen in the settings (F9):

| Option | Cost | Concern |
|---|---|---|
| **Paid use of a small model** (recommended) | Roughly ₹300 for 1,000 invoices | Check the provider's data terms first |
| A free provider whose terms allow it | Free | Groq says it does not keep inference data by default [7], but the page does not mention training or the free plan. Get this confirmed |
| A model on our own computer | Free | Accuracy and speed are untested. The current laptop has 16 GB of memory and no separate graphics card, so expect it to be slow |

### If using paid models

The PRD limit of ₹2 per invoice fits small models only. Estimate for one A4 page at Claude list prices:

| Model class | Example | Two reads | Three second-look steps |
|---|---|---|---|
| Small | Claude Haiku 5.5 | about ₹0.30 | about ₹0.15 |
| Medium | Claude Sonnet 5.6 | about ₹6.20 | about ₹3.10 |
| Large | Claude Opus 5.6 | about ₹12.40 | about ₹6.10 |

*Assumptions: 4,300 tokens in and 2,500 out per read; 3,000 in and 500 out per second-look step; ₹92.4 to the dollar [2]. Replace these with measured figures in M2.*

Even on free tiers, each `ai_call` stores its tokens and what it would have cost, so the F8 report can show the ₹2 measure.

### Time limits

Reads run in parallel with a 12-second timeout each, and the second look gets 12 seconds. The number of invoices handled at once is a setting: one or two on free tiers, about five on paid.

## 8. Security and privacy

| Threat or duty | Design |
|---|---|
| One firm sees another's data (F10) | Repositories cannot be created without a `firm_id`, which comes from the login and never from the request. PostgreSQL row-level security is a second barrier. Tests try to cross firms on every route |
| Text in an invoice tries to instruct the AI | The AI has no tool that changes anything, and its output is only field values. Test with invoices that say "approve this" |
| Harmful uploads | Check the real file type, 10 MB, a page limit and image dimensions. Reject password-protected PDFs with a clear message |
| Stolen files | Encrypt each file before writing it, and use an encrypted disk for the database and backups |
| Real invoices sent to a free tier | Blocked in code by the `real_documents_allowed` setting (section 7) |
| Leaked secrets | Keys come from the environment; only `.env.example` is in Git |
| Formulas in Excel exports | Write supplier text as text, so a name starting with `=` cannot run |
| Personal data in logs | Log invoice IDs, never field values or AI output |
| AI provider keeps documents | Record each provider's storage and training terms in the settings, and block real documents until they are approved. Some models require retention: Claude Opus 5.6 needs 30 days |

**Deletion (F11).** A daily job and a "delete now" button remove the file, page images, AI output and field values, and blank the values in the audit record. Backups expire on a fixed schedule, which users are told about.

**Login.** Use hashed passwords and short-lived tokens issued by the API. Two roles are enough for the pilot: assistant and senior. Streamlit loses its session when the page is refreshed, which is acceptable for a pilot but not beyond it.

## 9. Testing

| Level | What it proves |
|---|---|
| Unit tests for the checks | Each of C1–C13 passes, fails, does not apply and cannot be checked when it should, including amounts at the ₹1 limit and dates on either side of a rate change |
| GSTIN check digit | Correct on at least 20 real GSTINs, kept out of Git |
| Pipeline tests with a fake AI | Every failure leads to review; a second look never changes the route |
| Security tests | Firm separation, invoice text that gives instructions, deletion |
| `gstcheck eval` (F8) | The measures in PRD section 9, with ranges, split by PDF, scan and photo |

The test command uses the same pipeline as the product. It runs on the 50 development invoices by default. The 200-invoice set needs an explicit option, and each use is logged to discourage tuning on it. Time saved and pilot use cannot be automated, so the report lists them as measured by hand.

## 10. Build order

| Milestone | Build | Leave out |
|---|---|---|
| M1 | `domain`, `checks`, `reference` and tests | Database, API, AI, Docker |
| M2 | `reading`, Gemini and Groq adapters, saved AI answers, `gstcheck eval` | Screen, second look, real invoices |
| M3 | `storage`, `pipeline`, `api`, `ui`, Excel export, audit | Login; use one built-in firm and made-up invoices |
| M4 | `second_look`, a third model, full test report | |
| M5 | Login, deletion, encryption, PostgreSQL, Docker, live server, an AI option approved for real invoices | Tally, live GSTIN status |

M3 is the largest step for a 15-hour week. If it slips, simplify the screen and keep the audit record.

**Later features.** Tally import (F12) is another module in `export`. Live GSTIN status (F13) is an extra input to `CheckContext`. Version 2 can reuse `reading`, `storage` and `api`, with its own checks. Do not generalise for it now.

## 11. PRD points to resolve

### Decisions for the product owner

| # | Issue | Recommendation |
|---|---|---|
| 1 | **Deletion conflicts with duplicates.** C13 covers a financial year, but F11 deletes documents after 30 days, so a duplicate from two months ago would be missed | Keep only the keyed fingerprint until the financial year's records are no longer needed. Tell users, and remove it too when they ask for full deletion |
| 2 | **The accuracy targets do not fit together.** If each of the 7 key fields is read correctly 95% of the time, all 7 are right on only about 70% of invoices. Passing 80% needs roughly 97–98% per field | Keep the 80% goal, and report "all key fields correct" per invoice as well. Errors cluster on bad scans, so measure before changing the targets |
| 3 | **Reverse charge.** C8 and C9 assume the supplier charged the tax. Under reverse charge the buyer pays it, so correct invoices could fail | Send these invoices to a person in version 1, and ask the accountant along with C10 |
| 4 | **Cess and other charges.** C9 leaves them out, but Rule 46 lists cess among the taxes to show. Older invoices, freight or TCS could cause false alarms | Extract cess and other charges, and include them in C9 |
| 5 | **Free tiers cannot take real invoices.** The pilot in M5 depends on them | Build and test free on made-up invoices, then switch to a small paid model for the pilot |

### Gaps in section 7, to add to the PRD

- **Supplier state and buyer state as printed.** C3 compares against the printed state, but it is not extracted.
- **Handwritten, export and SEZ flags.** The routing rules depend on them.
- **Total tax.** It is a key field, but is not in the list. Calculate it as CGST + SGST + IGST, and also read a printed total if there is one.
- **UTGST.** Some union territories use it in place of SGST. Treat it as SGST in C10.
- **Several invoices in one file, or a document that is not an invoice.** Send both to a person in version 1.
- **C8 when no line tax is printed.** Compare the tax worked out from all lines with the total tax.

The wording of C5 matches a published copy of Rule 46(b) [1]. The official CBIC page could not be opened from here either, so that item in PRD section 15 stays open.

## 12. Main technical choices

| Choice | Instead of | Why | Change it when |
|---|---|---|---|
| One codebase, three processes | Microservices | One developer, one server | Parts need separate teams or scaling |
| Database job table | Redis and Celery | Nothing extra to run | More than one server is needed |
| Our own page images | Sending PDFs to the AI | Highlighting works, and all providers get the same input | Highlighting is dropped |
| A small written loop for the second look | An agent framework | Three steps, three tools, easy to audit | Not expected in version 1 |
| CSV rate tables in Git | An admin screen | Every rule change is reviewed and dated | Non-developers must update rates |
| `pypdfium2` for PDF pages | PyMuPDF | PyMuPDF's AGPL licence brings duties for a closed product | |

## Sources

1. [GSTZen: text of CGST Rule 46](https://gstzen.in/a/tax-invoice-cgst-rule-46.html)
2. Exchange rate: [Best Exchange Rates, 22 December 2026](https://bestexchangerates.com/rates/usd-to-inr?type=travel-money)
3. [Google: Gemini API pricing](https://aistudio.google.com/docs/pricing)
4. [Google AI forum: 20 requests a day on Gemini 3.8 Flash](https://discuss.ai.google.dev/t/gemini-3-8-flash-free-tier-20-rpd-is-too-limited-for-practical-evaluation/180609) (a user report). Actual limits: [AI Studio](https://aistudio.google.com/rate-limit)
5. [Groq: image input](https://console.groq.com/docs/vision)
6. [Google: Gemini API terms](https://aistudio.google.com/docs/terms), in force from 23 March 2026
7. [Groq: your data](https://console.groq.com/docs/your-data)
