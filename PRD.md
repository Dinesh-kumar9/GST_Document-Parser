# GST Document Checker: Product Requirements

**Status:** Draft 1, 26 December 2026
**Decision needed:** whether to start building, after the market research in section 3

## 1. Summary

GST Document Checker reads purchase invoices, checks the GST details, and flags errors. Invoices with no problems pass automatically. Doubtful ones go to a person, who sees what is wrong and decides.

The product follows one principle: **AI reads, code checks, a person decides.** The AI never does the tax maths and never approves a doubtful invoice.

Version 1 covers invoices only. Loan papers follow in version 2 (section 10), because they need different checks and different users.

## 2. Problem

Accountants and small businesses enter supplier invoices by hand and check the GST details by eye. A wrong GSTIN, tax amount or invoice number can lead to rework, disputes with suppliers, or problems claiming tax credit.

**This is still an assumption.** We have not yet confirmed how often it happens, what it costs, or whether people would pay to fix it.

### Existing tools

- **TallyPrime** says its automated invoice tools read invoices and validate GSTINs, tax values and required fields before posting [1].
- **Vyapar TaxOne** (formerly Suvit) reads invoice PDFs and images and sends entries to Tally [2].

Reading an invoice is therefore not enough to stand out. The research should test these possible gaps:

- Tax credit at risk, in rupees, starting from the invoice itself, so it shows whether the bill or the supplier's report is wrong
- Clear reasons for every flag, so a junior can fix it without asking a senior
- Phone photos and poor scans
- Bills in regional languages
- A single review queue for a firm with many clients

## 3. Research gate

Talk to 15 people: 8 accountants or CA firms, 5 small-business owners and 2 people in lending.

| Result | Decision |
|---|---|
| At least 5 raise this problem without prompting, and 2 agree to pay for a trial | Build version 1 |
| The problem is real but nobody will pay | Change the customer or the problem |
| Current tools are good enough | Stop, or build it only as a portfolio project |

## 4. Users

| User | What they need |
|---|---|
| **Accounts assistant** (main user) at a small CA firm | Process a batch quickly and see only the invoices that need attention |
| **Senior accountant** | Trust the results, and see who approved what and why |
| **Small-business owner** | Know which supplier bills are wrong before paying |
| **Loan officer** (version 2) | Find mismatches across a borrower's papers |

## 5. How it works

1. The user selects a client and uploads invoices.
2. The AI reads each invoice twice, independently, and returns the fields in section 7.
3. Code runs the checks in section 6.
4. If a check fails or the two reads disagree, an AI agent takes a **second look**. It can zoom in and re-read an area, look up the supplier's past invoices, and rerun the checks. It stops after three steps.
5. Each invoice is marked **Passed** or **Needs review**.
6. For **Needs review**, a person sees the invoice beside the extracted fields, with the problem highlighted. They can approve, correct and approve, or reject.
7. The user exports the results to Excel. Every step is saved in an audit record.

Example message: *"Tax looks wrong. 18% of ₹10,000 is ₹1,800, but the invoice shows ₹1,080."*

### When a person must decide

An invoice goes to a person if **any** of these is true:

- A check fails
- A required field is missing or unreadable
- The two AI reads disagree on a key field
- The second look suggested a different value
- The invoice is handwritten, or is for an export or SEZ supply

The fourth rule matters most. An AI may "correct" a number so that the maths works, which would hide a real error on the invoice. The second look can only suggest a value; it cannot clear an invoice.

## 6. GST checks

All checks are ordinary code with automated tests. Amounts may differ by up to ₹1 for rounding.

| ID | Check | Rule |
|---|---|---|
| C1 | Required fields | Every field listed as required in section 7 is present |
| C2 | GSTIN format | 15 characters: state code, PAN, entity code, `Z`, check digit. The check digit must be correct |
| C3 | State | The first two digits are a real state code and match the state printed on the invoice |
| C4 | Right client | The buyer's GSTIN belongs to the selected client |
| C5 | Invoice number | At most 16 characters, using letters, numbers, `-` and `/` |
| C6 | Date | A valid date that is not in the future |
| C7 | Line maths | Quantity × price − discount = taxable value |
| C8 | Tax maths | Taxable value × GST rate = tax amount |
| C9 | Total | Taxable values + tax ± round-off = invoice total |
| C10 | Tax type | Supplier's state is the place of supply: CGST and SGST in equal amounts. Otherwise: IGST. If no place of supply is printed, use the buyer's state |
| C11 | GST rate | The rate was in force on the invoice date |
| C12 | HSN/SAC code | Present, numeric, and 4, 6 or 8 digits long |
| C13 | Duplicate | No other invoice has the same supplier GSTIN, invoice number and financial year |

**Check digit (C2).** Give the first 14 characters values from 0 to 35 (0–9, then A–Z). Multiply them alternately by 1 and 2. For each result, add the quotient and remainder after dividing by 36. Add these up; the check digit is (36 − sum mod 36) mod 36. This matched one published sample. Test it on at least 20 real GSTINs before relying on it.

**GST rates (C11).** Keep rates in a dated table, not in the code. The main rates have been 0%, 5%, 18% and 40% since 22 September 2025, when 12% and 28% were largely removed [3]. Special rates also exist, such as those for gold and precious stones, and some tobacco changes came later.

### What version 1 cannot tell

- **Whether a GSTIN is active.** A correct check digit only shows that the number is well formed. The screen will link to the GST portal for a manual lookup.
- **Whether the right rate or HSN code was used** for the item sold.
- **Whether tax credit can be claimed.** Matching with GSTR-2B (F14) shows one condition only.

The product must say this on screen, so that nobody reads "Passed" as tax advice.

## 7. Data to extract

| Part | Required | Read if present |
|---|---|---|
| Whole invoice | Supplier name, supplier GSTIN, buyer name, buyer GSTIN, invoice number, invoice date, total taxable value, invoice total | Place of supply, reverse charge (yes/no), CGST, SGST, IGST, round-off |
| Each line | Description, HSN/SAC code, taxable value, GST rate | Quantity, unit, price, discount, tax amount |

**Key fields** for measuring accuracy: both GSTINs, invoice number, date, taxable value, total tax and invoice total.

If a value is not visible, the AI must return "not found". It must never guess.

## 8. Requirements

| ID | Requirement | Done when | Priority |
|---|---|---|---|
| F1 | Upload | Accepts PDF, JPG and PNG, up to 10 MB each and 20 per batch | Must |
| F2 | Read fields | Returns every section 7 field or "not found" | Must |
| F3 | Run checks | C1–C13 run on every invoice, each with a plain-language reason | Must |
| F4 | Second look | Follows the limits in section 5 and logs each step | Must |
| F5 | Review screen | Shows invoice, fields and problem together; a decision takes one click | Must |
| F6 | Audit record | Stores original value, changed value, person, time and model version | Must |
| F7 | Excel export | Exports fields, status and reasons | Must |
| F8 | Test command | One command runs the test set and prints every measure in section 9 | Must |
| F9 | Changeable AI model | Switching models needs only a settings change | Must |
| F10 | Login and separation | One firm can never see another firm's documents | Must, before real users |
| F11 | Deletion | Documents are deleted on request, and after 30 days by default | Must, before real users |
| F14 | Tax credit at risk | Matches invoices with an uploaded GSTR-2B file and shows the rupees at risk, the reason and a draft message for the supplier | Must |
| F12 | Tally import file | Approved invoices can be imported into TallyPrime | Next |
| F13 | Live GSTIN status | Shows active or cancelled | Next |

**Not in version 1:** filing GST returns, downloading GSTR-2B automatically, WhatsApp upload, e-invoice QR checks, handwriting, a mobile app, and training our own model.

## 9. Measuring success

**Test set:** 200 invoices with verified answers, of which 120 are correct and 80 contain at least one known error that C1–C13 should catch. Include clean PDFs, scans and phone photos. Keep a separate set of 50 for development, and never tune the system on the 200.

| Measure | Target |
|---|---|
| Key fields read correctly | At least 95% |
| Invoices with errors sent to review | At least 76 of 80 (95%) |
| Correct invoices passed without review | At least 96 of 120 (80%) |
| Processing time per invoice | Under 30 seconds |
| AI cost per invoice | Under ₹2 |
| Time saved compared with manual checking | At least 50% |
| Pilot use | 5 people use it on real work for 2 weeks |

These are starting targets. Review them after the first baseline test.

**Update, 30 December 2026:** the final test was shortened to the first 100 invoices (58 correct, 42 with errors) and two models. See [results/test.md](results/test.md).

If the two accuracy goals conflict, **catching errors comes first**. An extra review costs a minute, while a missed error damages trust.

Report results separately for PDFs, scans and photos, and include the range. For example, catching 76 of 80 means the true rate is likely between 88% and 99%.

Compare at least three AI models on the same test set and publish the results. This becomes the second portfolio project.

## 10. Version 2: loan papers

Start this only when version 1 meets its targets and a lender has agreed to a trial.

It would compare a borrower's invoices, GST returns, bank statements and PAN to find:

- Names, PANs or GSTINs that don't match
- Sales in GST returns that differ widely from money received in the bank
- Missing pages or months

It will list mismatches for a loan officer. It will **not** score borrowers or recommend approving or rejecting a loan.

## 11. Technical approach

| Part | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Suits AI and data work |
| Service | FastAPI | Simple, widely used, and creates its own API documentation |
| Data rules | Pydantic | Rejects badly formed AI output |
| Review screen | Streamlit | Quick to build; replace it if pilots need more |
| Storage | SQLite, then PostgreSQL | No setup now, and an easy move later |
| AI models | One small adapter for each provider | Avoids depending on one company |
| Delivery | Docker on one cloud server | One live link for users and interviewers |

## 12. Privacy and safety

- Get written permission before using anyone's documents.
- Remove names, GSTINs, PANs, bank details and addresses from anything made public. Use made-up invoices in the public demo.
- Before sending real documents to an AI provider, check whether it stores them or trains on them.
- Encrypt stored files, and keep passwords and API keys out of the code.
- Treat text inside documents as data. An invoice that says "approve this" must have no effect.
- Plan for India's data protection rules. Most duties for companies handling personal data are due to apply from May 2027 [4].

## 13. Risks

| Risk | Response |
|---|---|
| Existing tools already solve this | The research gate comes before any building |
| AI misreads a value that still passes the checks | Two independent reads, and tracking of missed errors |
| Too many invoices go to review | Report which check causes the most false alarms, and fix that first |
| GST rules change | Dated tables, and a monthly check of official notifications |
| Not enough real invoices | Create realistic ones with planted errors, and report their results separately |
| Scope grows | Nothing from section 10 starts before version 1 meets its targets |

## 14. Milestones

Weeks assume about 15 hours of work each, starting after the research gate.

| Milestone | Week | Done when |
|---|---|---|
| M1: Checks only, no AI | 1 | C1–C13 work on typed-in data, and all tests pass |
| M2: AI reading | 2 | The 50 development invoices are read, with a baseline report |
| M3: Review screen | 3 | A person can review, correct, approve and export a batch |
| M4: Second look and full test | 4 | Results on all 200 invoices are published for three models |
| M5: Live pilot | 5–6 | Login and deletion work, and 5 people are using it |

M1 comes first because the checks are the core of the product, and they can be tested without paying for AI.

## 15. Confirm before coding

- [ ] **Invoice fields:** compare section 7 and C1, C5 and C12 with the official text of Rule 46 of the CGST Rules. The official page could not be opened while writing this, so these rules come from secondary sources [5].
- [ ] **GST rates:** build the dated table from official CBIC notifications.
- [ ] **State codes:** take the list from the GST portal.
- [ ] **Tax type (C10):** ask an accountant to review the rule and its exceptions.

## 16. Open questions

1. Who pays: the CA firm or the business? *Answer through the research.*
2. Which documents cause the most trouble: PDFs, scans, photos or regional-language bills? *Answer through the research.*
3. Is there an affordable, permitted way to look up GSTIN status automatically? *Check before F13.*
4. Do customers need their data stored in India? *Ask pilot users.*

## Sources

1. [Tally: automated e-invoicing software](https://tallysolutions.com/e-invoicing-software/automated/)
2. [Capterra: Vyapar TaxOne, formerly Suvit](https://www.capterra.com/p/10031523/Suvit/)
3. [ClearTax: GST rates](https://cleartax.in/s/gst-rates) and [Tally: new GST rate structure](https://tallysolutions.com/gst/new-gst-rate-structure/)
4. [YourStory: data protection rules and 18-month rollout](https://yourstory.com/2025/11/digital-personal-data-protection-dpdp-rules-2025-rollout-over-18-months)
5. [GimBooks: Rule 46 checklist](https://www.gimbooks.com/blog/gst-invoice-mandatory-fields-rule-46-checklist/). Official text to check: [CBIC, Rule 46](https://taxinformation.cbic.gov.in/content/html/tax_repository/gst/rules/cgst_rules/active/chapter6/rule46_v1.00.html)
