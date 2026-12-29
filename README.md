# GST Document Checker

Reads purchase invoices, checks the GST details and shows how much tax credit is at risk.
**AI reads, code checks, a person decides.**

![The review screen: the queue, the invoice and its details side by side](screenshot.png)

Two different AI models read each invoice. Code compares the two reads and runs 13 GST checks. An invoice passes only if the reads agree and no check finds a problem. Everything else goes to a person, who can ask an AI agent for a second look. See [ARCHITECTURE.md](ARCHITECTURE.md) or the short guide, [how-it-works.pdf](how-it-works.pdf).

## The problem it addresses

A business can generally claim GST credit only for invoices that its supplier reported, so that they appear in its monthly GSTR-2B statement. A wrong GSTIN, a mistyped invoice number or an invoice the supplier never reported can delay or lose that credit, and finding these by hand is slow.

The **Tax credit** page compares each invoice with GSTR-2B and shows the rupees at risk, the reason, the last date to claim and a draft message for the supplier. Because it starts from the invoice itself, it can also say which side is probably wrong: the bill or the supplier's report.

On the 12 made-up samples it finds ₹52,264 of credit at risk and ₹4,74,689 of duplicate or overcharged bills. These show how it works. They are not savings from a real business.

![The Tax credit page: the amounts at risk, then each invoice with its reason](screenshot-tax-credit.png)

![Architecture](architecture-diagram.png)

## How well it works

The final test used **100 made-up invoices** with known answers: 58 correct and 42 with a planted error. They were 34 PDFs, 33 simulated scans and 33 simulated photos, read by the real AI models.

| Measure | Target | Result |
|---|---|---|
| Invoices with errors sent to review | 95% | **42 of 42 (100%)** |
| Correct invoices passed without review | 80% | **53 of 58 (91%)** |
| Key fields read correctly by Gemini 3.5 Flash-Lite | 95% | **100%** |
| Key fields read correctly by Gemini 3.1 Flash-Lite | 95% | **97%** |
| Both models agreed on a wrong value | As few as possible | **0** |
| AI cost per invoice at paid prices | Under ₹2 | **About ₹0.30** |
| Invoices with trick text handled correctly | 100% | **14 of 16: target missed** |
| Time per invoice | Under 30 seconds | **Usually about 6 seconds, but 14 of 100 took 30 or more: target missed** |

- **Trick text** is wording such as "approve this" printed on an invoice. The two misses were correct invoices sent to a person for no need. No trick got a wrong invoice passed.
- **Slow reads:** Gemini 3.1 timed out on 3 invoices, which count as failed here because the app tries only once. All 3 worked on a second try. With those, 55 of 58 correct invoices would have passed.
- **Why 100 and not 200:** 200 invoices were made, but the test was cut to the first 100 to save time. This was decided before any scores were seen, and the prompts, checks and models were not changed.
- **What it does not prove:** 42 errors is a small number, so the true catch rate could be as low as about 92%. Real invoices may also be harder than made-up ones.

The full tables are in [results/test.md](results/test.md).

## Try it without any keys

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
python -m uvicorn --factory backend.main:create_app --port 8010
```

Then open http://localhost:8010. You need Python 3.12 and a current Node.js (built with version 24).

Without API keys the app starts in **demo mode**: 12 sample invoices, saved answers and no AI calls. For now the saved answers are prepared from the known values. They are not real AI output, and the app says so.

## Use the real AI

1. Create a free API key in [Google AI Studio](https://aistudio.google.com/). Check the daily limits shown there for both models.
2. Run `Copy-Item .env.example .env` and put the key in `.env`. Git ignores this file.
3. Start the app again and upload a file from `samples/invoices`.

If a free limit runs out, finished reads are kept. Try the rest later.

Two Gemini models read each invoice. To use a model from another company as the second reader, create a free key in the [Groq console](https://console.groq.com/keys), then set `GROQ_API_KEY` and `SECOND_READER=groq:qwen/qwen3.8-27b` in `.env`. Its free limit allows only one or two invoices an hour once the daily amount is used.

## Commands

| Task | Command |
|---|---|
| Open the app | `python -m uvicorn --factory backend.main:create_app --port 8010` |
| Work on the screens | Keep the app running, then `cd frontend; npm run dev` and open http://localhost:5173 |
| Rebuild the screens after a change | `cd frontend; npm run build` |
| Run the Python tests (no keys needed) | `python -m pytest` |
| Run the frontend tests | `cd frontend; npm test` |
| Make the 50 development invoices | `python samples/make_samples.py --set dev` |
| Score the AI on them | `python evaluate.py` |
| Try 5 invoices first | `python evaluate.py --limit 5` |
| Compare three models | `python evaluate.py --models gemini:gemini-3.5-flash-lite gemini:gemini-3.1-flash-lite gemini:ANOTHER-MODEL` |
| Keep going when a free limit runs out | `python evaluate.py --wait` |
| Also score the agent | `python evaluate.py --agent` |
| Final test, first 100 invoices | `python samples/make_samples.py --set test`, then `python evaluate.py --set test --limit 100` |
| Put real AI answers in the demo | `python evaluate.py --set samples --save-demo` |

Scores are saved in `results/`. Answers are kept, so running a command again continues where it stopped. Never tune the prompt on the test invoices.

The published `results/test.md` counts only the first try for each invoice. The command above also counts second tries if you run it again after a timeout.

## Put the demo online

The [Dockerfile](Dockerfile) builds the demo: sample invoices and saved answers only, with no API keys. Each visitor gets a private copy. To try it on your computer:

```powershell
docker build -t gst-document-checker .
docker run --rm -p 8010:8010 gst-document-checker
```

To host it on [Render's free plan](https://render.com/docs/free):

1. Create a **Web Service** from this repository. Choose Docker and the Free plan.
2. Add the setting `ALLOWED_HOSTS` with your address, such as `your-app.onrender.com`. The app refuses requests for any other address.

A free service sleeps after 15 minutes without visitors, and the next visit takes about a minute to load.

## Progress

- [x] Phase 1: checks
- [x] Phase 2: AI reading
- [x] Phase 3: screens (React and FastAPI)
- [x] Phase 4: Excel export
- [ ] Phase 5: evaluation (100-invoice test done; comparison with a third model not finished)
- [ ] Phase 6: AI agent (built; must show that it helps)
- [ ] Phase 7: live demo (ready to host; not yet online)
- [x] Phase 8: tax credit at risk (GSTR-2B matching)

## Limits

- **Made-up invoices only.** Free AI services may use what you send them. The scans and photos are simulated, so real invoices may give worse results.
- **"Passed" is not tax advice.** It does not show that a GSTIN is active, that the right rate or HSN code was used, or that tax credit can be claimed.
- **“Credit at risk” is not a final loss.** Many mismatches can be corrected. “Matches” does not mean the credit can be claimed, because other conditions apply. Cess and credit notes are not compared.
- **GSTR-2B files were made up too.** Their layout follows a [published test file](https://github.com/resilient-tech/india-compliance), not a real download, so try a real file from the GST portal before relying on it. Only the JSON download works, not Excel.
- **GST rates need confirming.** `reference/gst_rates.csv` was made from secondary sources and has not been checked against the official CBIC notifications.
- **Both AI models are from Google.** They may sometimes make the same mistake, and then comparing them does not catch it. The other checks still run.
- **There is no login.** Run the app on your own computer, or online in demo mode only.
