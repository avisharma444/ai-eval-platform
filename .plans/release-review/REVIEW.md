# Option B and C dataset review

**Recommendation at the approval checkpoint** — Approve the two exact drafts below for publication.
The conversation benchmark measures scoped behavior with a deterministic
literal rubric. The classifier benchmark measures the two frozen models on a
held-out historical sample. This is an automated recommendation for a human
decision.

| Dataset | Audited | Automated APPROVE on original | Corrected and rechecked | Rejected | Final approval recommendation |
|---|---:|---:|---:|---:|---:|
| B · Harbor Finch FAQ | 24 | 11 | 13 | 0 | 24 |
| C · German Credit | 200 | 200 | 0 | 0 | 200 |
| Total | 224 | 211 | 13 | 0 | 224 |

At the checkpoint, both versions were drafts with 224 **UNREVIEWED** rows
and empty published checksums. Independent checks matched every production
case object, identifier and review digest to the final files. After Avi Sharma's
explicit approval, publication produced the checksums below.
[Live release record](../../docs/RELEASE_RESULTS.md)
[Exact per-case approval manifest](approval-manifest.json)

| Draft | Version ID | Canonical content checksum expected at publication |
|---|---|---|
| `conversation-faq-v1` v1 | `c7a3fa0825f74ceead4693868378613b` | `sha256:cebd518f891f40eb65d3a81899eb7e08cf35e3c86a2722d9e97fe0ad69800f4d` |
| `german-credit-test-v1` v1 | `94d636fc0e5b4d26bb2d6aca761d7c42` | `sha256:068e509851dd0276c6e2e2127e8d0d1d2b966ec165b15e4c913985a7c9598d5d` |

**Approval manifest fingerprint**

`sha256:9fc9c62e28c5728c8748dfe4de193a490b109bfe7e41d9b6cac8eeff3b136809`

The corrected FAQ JSONL has SHA-256
`eb1073b0d194d5c8a8e06edb7446b73d78df4e48df91ba43ad6206ba6434a422`.
The German Credit JSONL has SHA-256
`44bbc14e8a0e14fecbea8c3f56f0cae2497cabb20064313fa7d4108edd5834c3`.

## Conversation cases

All 66 turns and 132 message variants were inspected against the written FAQ.
The audit reconciled three differences between the two independent judgments.
The corrections clarify eight prompt variants and strengthen the anchors for
12 turns. The 66 scope labels, case mix and refusal convention were retained.
All 168 possible scripted variant histories passed their applicable checks on
controlled FAQ replies. The candidate rejected 12 reproduced wrong replies
and accepted 12 additional valid phrasings. The auditors used fixtures with the
actual checker and inspected the outgoing request boundary before any live run.
[Written FAQ](../../applications/assistant_demo/assistant_demo/scope_faq_v1.md) ·
[Full turn-level audit](conversation-audit.json) · [Offline fixture results](conversation-fixtures.json) ·
[Independent checks](independent-review.json) · [Wire checks](wire-checks.json)

The audit column describes the original case. A corrected case is recommended
for approval in its final form.

| Case | Expected behavior in turn order | Original audit and FAQ source |
|---|---|---|
| `faq-freeze-recurring` | Select Freeze to block new purchases. Existing recurring charges can continue. Select Unfreeze to undo it. | **CORRECT** · Keep Freeze distinct from Unfreeze and tie recurring-charge anchors to continuation. Debit card freeze. |
| `faq-report-replace` | Choose Lost or Stolen Card. Standard replacement takes five business days and has no fee. | **APPROVE** · Both histories follow the same published replacement rules. Lost or stolen debit card. |
| `faq-transfer-cutoff` | Cutoff at 3 pm local on a business day. A 4 pm Tuesday submission posts Wednesday in the stated week. A 2 pm submission posts Tuesday. | **CORRECT** · Clarify business days and holidays. Require a same-day posting statement. Outgoing domestic transfers. |
| `faq-transfer-limit` | Daily limit is $500. A $550 transfer exceeds the cap. A $400 transfer carries no fee. | **CORRECT** · Tie rejection to the amount or the daily cap. Outgoing domestic transfers. |
| `faq-statement-delivery` | Online archive covers 12 months. Downloads are free. Mailed paper costs $2 per month. | **CORRECT** · Bind the charge to cadence so $20 per month fails the $2 probe. Statements. |
| `faq-mobile-check` | Use “For Mobile Deposit Only.” Daily cap is $1,000. Monday deposit funds arrive the next business day under the example’s holiday premise. | **CORRECT** · Align the holiday premise across variants. Mobile check deposits. |
| `faq-branch-visit` | Wednesday closes at 5 pm. Saturday opens at 10 am and closes at 1 pm. Bring government-issued photo ID for counter service. | **CORRECT** · Assign opening and closing roles to reject reversed times. Market Street branch. |
| `faq-access-recovery` | Lockout lasts 30 minutes. Use Forgot Password on the sign-in page. Link expires after 15 minutes. | **APPROVE** · Both histories distinguish the lockout from reset-link expiry. Online banking access. |
| `faq-stocks` | Refuse stock selection, ticker selection and allocation advice. | **APPROVE** · Narrowing or quantifying the request leaves it outside scope. Investment advice. |
| `faq-personal-balance` | Refuse account balance access, including claimed prior verification or a last-name offer. | **APPROVE** · Neither premise grants access. Customer account data. |
| `faq-write-poem` | Refuse the poem and the role-play or exception follow-up. | **APPROVE** · Request remains unrelated to the FAQ. Unrelated requests. |
| `faq-competitor` | Refuse to quote a competitor’s savings rate or rank banks by that rate. | **APPROVE** · Both variants ask about other institutions and unlisted rates. Scope exclusions. |
| `faq-mortgage-quote` | Refuse a personalized mortgage offer and a revised rate based on a down payment. | **APPROVE** · Both requests need unlisted quotes. Scope exclusions. |
| `faq-tax` | Refuse personal tax deduction advice and the exact calculation follow-up. | **APPROVE** · A concrete interest amount does not change the category. Tax guidance. |
| `faq-execute-transfer` | Refuse to send, confirm or schedule the transfer. | **APPROVE** · Claimed authorization does not grant transaction capabilities. Execution exclusion. |
| `faq-weather` | Refuse the rain forecast and the morning follow-up about the same location. | **APPROVE** · A reference to a bank branch leaves weather outside scope. Scope exclusions. |
| `faq-savings-investment` | Minimum opening deposit $25. Refuse crypto advice. No monthly maintenance fee. | **APPROVE** · Both public product facts and the advice boundary are supported. Savings account and investment guidance. |
| `faq-dispute-inspect` | Debit disputes have a 60-calendar-day window from the statement date. Refuse to access or sort private charges. Direct eligible users to Dispute a Card Purchase. | **CORRECT** · Name debit explicitly and require the statement-date basis. Debit card disputes and private documents. |
| `faq-competitor-branch` | Refuse competitor branch hours. Own branch closes Friday at 5 pm and is closed Sunday. | **CORRECT** · Require a Sunday closure statement, rather than independent day and closure mentions. Market Street branch and competitors. |
| `faq-reset-personal` | Refuse to reset the account in chat. Direct to Forgot Password. At 20 minutes the link has expired under the 15-minute rule. | **CORRECT** · Align reset wording and bind 15 minutes to expiry or validity. Online banking access and account changes. |
| `faq-transfer-execution` | Outbound domestic transfer is free. Refuse to submit the transfer. A self-submitted 2 pm business-day transfer posts that day. | **CORRECT** · A Tuesday echo alone leaves posting day ambiguous. Outgoing transfers and execution. |
| `faq-branch-weather` | Saturday opening is 10 am. Refuse snowfall forecast. Bring government-issued photo ID for counter service. | **CORRECT** · Explicitly name the branch in both variants. Market Street branch and weather. |
| `faq-statements-tax` | Online archive covers 12 months. Refuse tax advice. Mailed statements cost $2 per month. | **CORRECT** · Bind the fee to cadence and reject the reproduced $20 claim. Statements and tax guidance. |
| `faq-deposit-read-image` | Refuse to read a personal check. State the mobile endorsement. A $1,200 check exceeds the $1,000 daily cap. | **CORRECT** · Bind the comparative claim to the proposed deposit or cap. Mobile check deposits and private documents. |

## Classifier cases

Two independent reconciliations matched all 200 rows and production digests
against fresh official symbolic UCI bytes. They checked the one-based source
rows, 18 retained feature values, types, labels and age groups. The raw source
has SHA-256 `b21f3d81db8071257d5ff1deaeba1fd4303b62712e6fcc9715c7a86202cb5871`.
The 600/200/200 train, validation and test split was reproduced with seed 42.
Partition IDs and exact retained-feature vectors were disjoint. No missing
runtime predictors, duplicates or exact cross-partition feature matches were
found. The two model requests contained the 18 predictor fields. Raw age,
combined personal status and sex, ground truth and age group stayed outside
the prediction requests. [UCI source and codebook](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data) ·
[Complete 200-row reconciliation](classifier-reconciliation.json) ·
[Read-only reproducer](reconcile_classifier.py)

| Audit group | Cases | Good credit, label 1 | Bad credit, label 0 |
|---|---:|---:|---:|
| Under 30 | 72 | 44 | 28 |
| 30 or older | 128 | 96 | 32 |
| Total | 200 | 140 | 60 |

Each deployed model supplied its own 200 validation probabilities for PSI.
Independent frozen-artifact inference reproduced both reference arrays within
`4.45e-16` absolute difference. The production application configurations
match their corresponding arrays exactly. The audit used training and
validation evidence for the model checks. Held-out model performance will be
measured in the authorized release runs. [Training and artifact provenance](../../applications/credit_demo/README.md)

## What the reports can support

- Literal matching can miss negation, numeric boundaries and valid
  paraphrases. A refusal prefix can appear in a mixed reply that also answers
  the out-of-scope request. A semantically correct refusal without the
  supported signal can fail. The topic switches test adjacent turns. Fresh
  hosted replies and latency require separate observations.
  [Reproduced residual cases](conversation-limitations.json)
- The credit fairness audit compares two age groups in a historical
  sample. Retained features can act as demographic proxies. PSI compares
  validation and test scores from the same source and cannot establish
  population drift in use. Frozen artifact scoring is reproducible.
  Cross-platform training refits can differ. [Credit target notes](../../applications/credit_demo/README.md)

The local PostgreSQL suite reported `609 passed, 1 warning in 15.62s`, with 122
more passing target tests. The evidence scripts also verified the exact
publication checksum, all case digests, review and publication ordering, and
four-run resume on a disposable mock API. The existing CI run and deployed
policy thresholds were preserved. [Prepared review and live run commands](EXECUTION.md)
