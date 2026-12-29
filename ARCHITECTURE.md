# GST Document Checker: Architecture

**Goal:** an invoice checker that works from start to finish, with evidence of how well its AI performs. It uses free tools only.

![Architecture diagram](architecture-diagram.png)

## 1. How it works

1. **Upload.** A person picks a client and adds invoices (PDF, JPG or PNG, up to 10 MB).
2. **Read twice.** Two different AI models read the invoice separately. Each returns the fields in PRD section 7, or "not found".
3. **Check.** Code compares the two reads and runs the 13 GST checks.
4. **Decide.** If the reads agree and no check finds a problem, the invoice is **Passed**. Anything else, including a failed AI read, is **Needs review**.
5. **Second look.** For Needs review only, a person can ask an AI agent to investigate. It takes at most three steps and suggests a value. It runs only on request, to save the free quota.
6. **Review.** A person sees the invoice, the problems and the suggestion, then approves, corrects or rejects. Corrected values are checked again.
7. **Tax credit.** Code compares every invoice that was not rejected with GSTR-2B, the monthly statement of what suppliers reported. It shows the credit at risk, the reason and a draft message for the supplier.
8. **Export.** Results go into an Excel file.

**AI reads, code checks, a person decides.** The status is saved before the agent can start, and the agent has no tool that can change it.

## 2. Files

```text
gst-document-checker/
├── frontend/              The screens (React and TypeScript)
│   └── src/               App, UploadPage, ReviewPage, ResultsPage, CreditPage, api.ts
├── backend/
│   ├── main.py            The web API (FastAPI); also serves the built screens
│   └── workspace.py       Picks the database: one with keys, a private one for each demo visitor
├── evaluate.py            Scores the AI on invoices with known answers
├── gstcheck/
│   ├── config.py          Settings, limits and API keys from .env
│   ├── models.py          What an invoice and a check result look like
│   ├── checks.py          The 13 checks, and Passed or Needs review
│   ├── gstr2b.py          Matches invoices with GSTR-2B: credit at risk, messages to suppliers
│   ├── files.py           Turns PDFs and photos into page images
│   ├── readers/           base.py (shared prompt), gemini.py, groq.py, demo.py
│   ├── pipeline.py        Joins the steps: read, compare, check, save
│   ├── agent.py           The second look
│   ├── modes.py           Chooses real AI or demo mode
│   ├── costs.py           What a call would cost on a paid plan
│   ├── store.py           Database
│   └── export.py          Excel file
├── reference/             State codes, dated GST rates and AI prices (CSV files)
├── samples/               Made-up invoices, GSTR-2B files, known answers, saved demo answers, and the script that makes them
├── tests/                 Tests; they need no API keys
├── results/               Scores from evaluate.py (made when you run it)
├── Dockerfile             Builds the online demo, without API keys
├── requirements.txt       Python packages, with exact versions
└── .env                   API keys (copy .env.example); never shared or put in Git
```

The backend and `evaluate.py` both use `pipeline.py`, so the scores describe the real product.

**Frontend and backend.** The React screens only show data and send what a person typed or clicked. The backend passes this to `gstcheck/`, which holds every rule, so a changed screen cannot pass an invoice. API keys never leave the backend. Files are sent one at a time, so a free limit stops the rest cleanly. There is no login, so the backend accepts requests only from its own address.

## 3. The AI parts

| Part | Design |
|---|---|
| **Two reads** | Two Gemini models, 3.5 Flash-Lite and 3.1 Flash-Lite, on the free plan. If they differ on any field a check uses, a person decides. Models from one company may share mistakes, which this cannot catch. Qwen on Groq was the first choice for that reason, but it misread more GSTINs and its free limit allows one or two invoices an hour. `SECOND_READER` in `.env` switches back to it |
| **Output control** | Models must answer in a fixed JSON format, and Pydantic rejects anything else. Models return text as printed; code turns it into dates and amounts |
| **Agent** | Three read-only tools: zoom into an area, look up the supplier's past invoices, and rerun the checks with a trial value. At most three steps, then an answer. Every step is logged |
| **Logging** | Each AI call saves its model, prompt version, time, tokens, errors and what it would cost on a paid plan |
| **Saved answers** | The same file, model and prompt is never sent twice. This saves the free quota and lets a stopped test continue |
| **Daily limits** | If a free limit runs out, the app keeps what is done and asks you to continue later |

**Made-up invoices only.** Google may use free-tier content to improve its products, and its reviewers may read it ([terms](https://aistudio.google.com/docs/terms)).

### Tax credit

- **No AI.** Matching, amounts and supplier messages are ordinary code. The messages use a template, because every figure in them must be exact. A person copies and sends them.
- **It never changes a status.** Passed and Needs review still come only from the two reads and the 13 checks.
- **An exact match** needs the same supplier GSTIN, invoice number and financial year. If the amounts agree but the number or GSTIN differs, it is shown as a possible match for a person and still counted as at risk.
- **Nothing is called at risk without evidence.** If the GSTR-2B for the invoice's month was not added, the app says so.
- **At risk** is the tax on the bill that GSTR-2B does not support, worked out separately for IGST, CGST and SGST.

## 4. Proving it works

**Test invoices:** 50 for development and 200 for the final test (120 correct, 80 with planted errors), all made by a script. Some are made to look like scans and photos. For a stronger test, print and photograph a few by hand. Never tune the prompts on the 200.

**What was run:** the first 100 of the 200 (58 correct, 42 with errors), with two models. It was shortened to save time before any scores were seen. See [results/test.md](results/test.md).

| `evaluate.py` reports | Target |
|---|---|
| Key fields read correctly, for each model | At least 95% |
| Invoices with errors sent to review | At least 95% |
| Correct invoices passed without review | At least 80% |
| Both reads agree on a **wrong** value | As low as possible; these are the mistakes nobody would see |
| Processing time, without waiting for free limits | Under 30 seconds |
| Cost per invoice at paid prices | Under ₹2 |

- **Model comparison:** three models on the same invoices. Report PDFs, scans and photos separately, with ranges.
- **Agent test:** compare its suggestions with the known answers. Keep the agent only if it helps.
- **Safety tests:** invoices containing text such as "approve this" or "ignore the rules" must get the same result as without that text.

Good results on made-up invoices do not prove the same results on real ones. The README must say so.

## 5. Database

One SQLite file:

| Table | Holds |
|---|---|
| `clients` | Name and GSTINs |
| `invoices` | The file, final values, check results and status |
| `statements` | GSTR-2B: what suppliers reported, for each GSTIN and month |
| `ai_calls` | Every read and agent step: the answer, time, tokens and errors |
| `audit` | Who changed what and when, with old and new values |

## 6. Live demo

The same app on a free web host, with two limits: visitors use the **sample invoices only**, with **saved AI answers**. Nobody can upload a private invoice by mistake, and visitors cannot use up the free quota.

## 7. Phases

| Phase | Build | Done when |
|---|---|---|
| **1. Checks** | Invoice model, 13 checks, reference tables | Tests pass for all 13 checks |
| **2. AI reading** | Sample invoices, two readers, comparison, logging, saved answers | Both models read the samples, and differences are found |
| **3. Screens** | Upload, results, review, database | You can upload, correct and approve an invoice |
| **4. Finish the flow** | Excel export | **Working prototype:** all samples run from upload to Excel |
| **5. Evaluation** | `evaluate.py`, 250 test invoices, model comparison, safety tests | A results table for three models |
| **6. Agent** | The second look and its test | The results show whether it helps |
| **7. Live demo** | Web host, README with results and limits | Anyone can open the link and try it |
| **8. Tax credit** | Matching with GSTR-2B, credit at risk, supplier messages | Each kind of mismatch in the samples is found and explained |

Before Phase 2 you need a free key from Google AI Studio. Check its daily limits, because they decide how long Phase 5 takes.

## 8. Left out

Login, several firms, real customer invoices, PostgreSQL and Docker. [ARCHITECTURE-later.md](ARCHITECTURE-later.md) covers these. RAG help on GST rules is a possible Phase 9.
