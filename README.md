# GST Document Checker

Reads purchase invoices, checks the GST details and flags errors.
**AI reads, code checks, a person decides.**

![Architecture](architecture-diagram.png)

Two different AI models read each invoice. Code compares the two reads and runs 13 GST checks. An invoice passes only if the reads agree and no check finds a problem. Everything else goes to a person, who can ask an AI agent for a second look. See [ARCHITECTURE.md](ARCHITECTURE.md).

> **Status:** the app is built and its tests pass using stand-in AI answers. It has **not yet been measured with the real AI models**, so there are no accuracy results yet.

## Try it without any keys

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py --server.address localhost
```

Without API keys the app starts in **demo mode**: 12 sample invoices, saved answers and no AI calls. For now the saved answers are prepared from the known values. They are not real AI output, and the app says so.

## Use the real AI

1. Create free API keys in [Google AI Studio](https://aistudio.google.com/) and the [Groq console](https://console.groq.com/keys). Check the daily limits shown in both accounts.
2. Run `Copy-Item .env.example .env` and put the keys in `.env`. Git ignores this file.
3. Start the app again and upload a file from `samples/invoices`.

If a free limit runs out, finished reads are kept. Try the rest later.

## Commands

| Task | Command |
|---|---|
| Open the app | `streamlit run app.py --server.address localhost` |
| Run the tests (no keys needed) | `python -m pytest` |
| Make the 50 development invoices | `python samples/make_samples.py --set dev` |
| Score the AI on them | `python evaluate.py` |
| Try 5 invoices first | `python evaluate.py --limit 5` |
| Compare three models | `python evaluate.py --models gemini:gemini-3.8-flash groq:qwen/qwen3.8-27b gemini:ANOTHER-MODEL` |
| Also score the agent | `python evaluate.py --agent` |
| Final test, 200 invoices | `python samples/make_samples.py --set test`, then `python evaluate.py --set test` |
| Put real AI answers in the demo | `python evaluate.py --set samples --save-demo` |

Scores are saved in `results/`. Answers are kept, so running a command again continues where it stopped. Never tune the prompt on the 200 test invoices.

## Put the demo online

1. On [Streamlit Community Cloud](https://share.streamlit.io/), create an app from this repository with `app.py` as the main file. Choose Python 3.12.
2. Add `DEMO_MODE = "on"` to the app's secrets. Do not add API keys; the demo does not need them.

## Progress

- [x] Phase 1: checks
- [ ] Phase 2: AI reading (built; not yet run with real AI)
- [x] Phase 3: screens
- [x] Phase 4: Excel export
- [ ] Phase 5: evaluation (built; results need real AI)
- [ ] Phase 6: AI agent (built; must show that it helps)
- [ ] Phase 7: live demo (demo mode built; not yet online)

## Limits

- **Made-up invoices only.** Free AI services may use what you send them. The scans and photos are simulated, so real invoices may give worse results.
- **"Passed" is not tax advice.** It does not show that a GSTIN is active, that the right rate or HSN code was used, or that tax credit can be claimed.
- **GST rates need confirming.** `reference/gst_rates.csv` was made from secondary sources and has not been checked against the official CBIC notifications.
- **The Qwen model is a preview** on Groq and may be withdrawn. You can change models in `.env`.
- **There is no login.** Run the app on your own computer, or online in demo mode only.
