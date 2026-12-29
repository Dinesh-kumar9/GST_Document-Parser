# GST Document Checker

Reads purchase invoices, checks the GST details and flags errors.
**AI reads, code checks, a person decides.**

![Architecture](architecture-diagram.png)

Two different AI models read each invoice. Code compares the two reads and runs 13 GST checks. An invoice passes only if the reads agree and no check finds a problem. Everything else goes to a person, who can ask an AI agent for a second look. See [ARCHITECTURE.md](ARCHITECTURE.md).

> **Status:** the app is built and works with the real AI models. The full accuracy tests are not finished, so there are no final results yet.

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

1. Create free API keys in [Google AI Studio](https://aistudio.google.com/) and the [Groq console](https://console.groq.com/keys). Check the daily limits shown in both accounts.
2. Run `Copy-Item .env.example .env` and put the keys in `.env`. Git ignores this file.
3. Start the app again and upload a file from `samples/invoices`.

If a free limit runs out, finished reads are kept. Try the rest later.

## Commands

| Task | Command |
|---|---|
| Open the app | `python -m uvicorn --factory backend.main:create_app --port 8010` |
| Work on the screens | Keep the app running, then `cd frontend; npm run dev` and open http://localhost:5173 |
| Rebuild the screens after a change | `cd frontend; npm run build` |
| Run the Python tests (no keys needed) | `python -m pytest` |
| Run the frontend tests | `cd frontend; npm test` |
| Open the older Streamlit screens | `streamlit run app.py --server.address localhost` |
| Make the 50 development invoices | `python samples/make_samples.py --set dev` |
| Score the AI on them | `python evaluate.py` |
| Try 5 invoices first | `python evaluate.py --limit 5` |
| Compare three models | `python evaluate.py --models gemini:gemini-3.5-flash-lite groq:qwen/qwen3.8-27b gemini:ANOTHER-MODEL` |
| Also score the agent | `python evaluate.py --agent` |
| Final test, 200 invoices | `python samples/make_samples.py --set test`, then `python evaluate.py --set test` |
| Put real AI answers in the demo | `python evaluate.py --set samples --save-demo` |

Scores are saved in `results/`. Answers are kept, so running a command again continues where it stopped. Never tune the prompt on the 200 test invoices.

## Put the demo online

Use a web host that can run Python. It needs the built screens in `frontend/dist` and these settings:

- `DEMO_MODE=on`. Each visitor then gets a private copy of the samples. Do not add API keys; the demo does not need them.
- `ALLOWED_HOSTS=your-demo-address.example`. The app refuses requests for any other address.

Run it as one process (one worker), because each visitor's demo belongs to the process that started it.

## Progress

- [x] Phase 1: checks
- [x] Phase 2: AI reading
- [x] Phase 3: screens (React and FastAPI)
- [x] Phase 4: Excel export
- [ ] Phase 5: evaluation (built; the full tests are not finished)
- [ ] Phase 6: AI agent (built; must show that it helps)
- [ ] Phase 7: live demo (demo mode built; not yet online)

## Limits

- **Made-up invoices only.** Free AI services may use what you send them. The scans and photos are simulated, so real invoices may give worse results.
- **"Passed" is not tax advice.** It does not show that a GSTIN is active, that the right rate or HSN code was used, or that tax credit can be claimed.
- **GST rates need confirming.** `reference/gst_rates.csv` was made from secondary sources and has not been checked against the official CBIC notifications.
- **The Qwen model is a preview** on Groq and may be withdrawn. You can change models in `.env`.
- **There is no login.** Run the app on your own computer, or online in demo mode only.
