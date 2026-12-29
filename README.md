# GST Document Checker

Reads purchase invoices, checks the GST details and flags errors.
**AI reads, code checks, a person decides.**

> **Status:** project skeleton. The features are built in phases; see [ARCHITECTURE.md](ARCHITECTURE.md).

![Architecture](architecture-diagram.png)

## Set up

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then add your keys to .env (needed from Phase 2)
```

## Run

| Task | Command |
|---|---|
| Open the app | `streamlit run app.py` |
| Run the tests | `python -m pytest` |
| Make the sample invoices (Phase 2) | `python samples/make_samples.py` |
| Score the AI (Phase 5) | `python evaluate.py` |

## Progress

- [ ] Phase 1: checks
- [ ] Phase 2: AI reading
- [ ] Phase 3: screens
- [ ] Phase 4: Excel export (working prototype)
- [ ] Phase 5: evaluation, model comparison, safety tests
- [ ] Phase 6: AI agent
- [ ] Phase 7: live demo and results

## Limits

- Use made-up invoices only. Free AI services may use what you send them.
- "Passed" is not tax advice. It does not show that a GSTIN is active, that the right rate or HSN code was used, or that tax credit can be claimed.
