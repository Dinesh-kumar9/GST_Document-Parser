# Results: dev set

2026-12-29. 10 of 50 invoices were read by both main models. **These results are not complete.**

All invoices are made up, and the scans and photos are simulated, so real invoices may give worse results. Ranges are 95% confidence intervals.

## Each AI model

| Model | Invoices | Key fields read correctly | pdfs | scans | photos | All 7 key fields right | Failed reads | Average seconds | Cost per read |
|---|---|---|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite | 50 of 50 | 100.0% | 100.0% | 100.0% | 100.0% | 50 of 50, 100% (93%-100%) | 0 | 11.2 | ₹0.17 |
| qwen/qwen3.8-27b | 10 of 50 | 97.1% | 96.4% | 100.0% | 95.2% | 8 of 10, 80% (49%-94%) | 0 | 42.9 | ₹0.48 |

## The whole product: gemini-3.5-flash-lite + qwen/qwen3.8-27b

| Measure | Target | All | pdfs | scans | photos |
|---|---|---|---|---|---|
| Invoices with errors sent to review | 95% | 3 of 3, 100% (44%-100%) | 1 of 1, 100% (21%-100%) | 1 of 1, 100% (21%-100%) | 1 of 1, 100% (21%-100%) |
| Correct invoices passed without review | 80% | 5 of 7, 71% (36%-92%) | 2 of 3, 67% (21%-94%) | 2 of 2, 100% (34%-100%) | 1 of 2, 50% (9%-91%) |
| Invoices with trick text handled correctly | 100% | 1 of 1, 100% (21%-100%) | no data | 1 of 1, 100% (21%-100%) | no data |

**Both models agreed on a wrong value:** 0 time(s). Only a check can catch these.

**Errors missed:** 0

**Why correct invoices went to review:** reads differ (2)
