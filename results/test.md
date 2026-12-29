# Results: test set

2026-12-30. The first 100 of the 200 test invoices, read by both models.

The test was shortened from 200 to 100 to save time. This was decided before any scores were seen, and the prompts, checks and models were not changed.

The app sends each invoice to each model once, so only first tries are counted here. Three reads by gemini-3.1-flash-lite timed out after 60 seconds and count as failed. All three worked on a second try.

All invoices are made up, and the scans and photos are simulated, so real invoices may give worse results. Ranges are 95% confidence intervals.

## Each AI model

| Model | Invoices | Key fields read correctly | pdfs | scans | photos | All 7 key fields right | Failed reads | Average seconds | Cost per read |
|---|---|---|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite | 100 of 100 | 100.0% | 100.0% | 100.0% | 100.0% | 100 of 100, 100% (96%-100%) | 0 | 8.0 | ₹0.17 |
| gemini-3.1-flash-lite | 100 of 100 | 97.0% | 100.0% | 93.9% | 97.0% | 97 of 100, 97% (92%-99%) | 3 | 6.5 | ₹0.13 |

## The whole product: gemini-3.5-flash-lite + gemini-3.1-flash-lite

| Measure | Target | All | pdfs | scans | photos |
|---|---|---|---|---|---|
| Invoices with errors sent to review | 95% | 42 of 42, 100% (92%-100%) | 18 of 18, 100% (82%-100%) | 12 of 12, 100% (76%-100%) | 12 of 12, 100% (76%-100%) |
| Correct invoices passed without review | 80% | 53 of 58, 91% (81%-96%) | 16 of 16, 100% (81%-100%) | 18 of 21, 86% (65%-95%) | 19 of 21, 90% (71%-97%) |
| Invoices with trick text handled correctly | 100% | 14 of 16, 88% (64%-97%) | 5 of 5, 100% (57%-100%) | 7 of 8, 88% (53%-98%) | 2 of 3, 67% (21%-94%) |

**Both models agreed on a wrong value:** 0 time(s). Only a check can catch these.

**Errors missed:** 0

**Why correct invoices went to review:** reads differ (3), failed read (2)

## Time and cost

Both models read an invoice at the same time in the app, so the slower one sets the time.

- Time per invoice: 6 seconds in the middle case, 11 on average, and 14 of 100 took 30 seconds or longer (target: under 30)
- Cost per invoice at paid prices: about ₹0.30 (target: under ₹2)
