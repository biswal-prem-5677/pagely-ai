# Head-to-head benchmark: how to compare Pagely AI with any other system

"Better than X" is a claim you can test. This protocol runs **the same questions, over the same documents, through the same scorer** for every system, and reports whether a difference is real or noise.

## Fairness rules (write down that you followed them)
1. **Same documents.** Upload exactly the pack's files (`sample_docs/` for e-commerce, `templates/<pack>/` for the others) to each system. Keep the audience setting the same (HR pack = internal documents).
2. **Same questions, in order.** Use `questions.csv`. Questions with an `earlier_conversation_json` are follow-ups: ask the earlier turns first in the same chat.
3. **Default settings.** No prompt tuning for one system and not the other. Record each system's model/plan/version and the date.
4. **Every question, no cherry-picking.** If a system errors, record that as no answer (it counts as wrong).
5. **Paste raw answers.** Don't edit them. Add `citations` (the quoted passages the system showed) if it shows any.
6. **Spot-check by hand.** Read at least 20% of the answers; fix the scorer's call with the `status` column (`answered` / `refused`) where it is wrong, and apply the same care to every system.
7. **Publish everything** – the CSVs, the report and the system versions – so others can re-score.
8. **Respect each vendor's terms** of service and use accounts you are entitled to use.

## Run it
```bash
python scripts/compare_systems.py export --pack ecommerce --out bench/         # questions.csv + answers_template.csv
python scripts/compare_systems.py run-pagely --pack ecommerce --out bench/pagely.csv   # uses your configured model and embeddings
# fill a copy of bench/answers_template.csv with the other system's answers -> bench/other.csv
python scripts/compare_systems.py compare --pack ecommerce bench/pagely.csv bench/other.csv --names Pagely Other --out bench/report.md
```
Repeat for the other packs (one command per pack). `run-pagely --offline` runs the keyless extractive mode: that measures Pagely's *weakest* configuration, not what you would deploy.

## What is scored
| Metric | Definition |
|---|---|
| Answer accuracy | Answerable questions whose answer contains all required facts (the bank's `answer_contains` groups) and is not a refusal |
| False refusals ↓ / Wrong answers ↓ | Answerable questions that were refused / answered without the required facts |
| Correct abstention | Unanswerable questions (the documents are silent) that were refused |
| Hallucination ↓ | Unanswerable questions that got an answer anyway |
| Conflicting versions surfaced | Questions where two document versions disagree: the answer contains both values **and** acknowledges the change (older / newer / updated…) |
| Citations that exist | Cited passages (≥15 characters) that appear word-for-word in the pack's documents. Only systems that show quoted passages can score here |

Refusals are detected by phrase patterns (English, Hinglish, Hindi) unless a `status` is given. Ambiguous questions are listed but not scored.

## Reading the report
* Each cell is `share (count) [95% Wilson interval]`. With ~10–46 questions per pack the intervals are wide.
* The **paired test** (exact McNemar) looks only at questions where exactly one of the two systems was right. "No significant difference" means *you cannot claim either is better on this evidence* – add questions, or say so.
* A fair headline: *"On pack X (n questions, date, versions), A answered N more questions correctly than B (p = …)."* Not: "A is better."

## Limits you must state
* Deterministic string matching can mark a correct paraphrase wrong (and a lucky phrase right). It is auditable, not infallible – hence the hand spot-check.
* The documents are synthetic and small; results say little about your own corpus. Write your own bank (docs/ADD_A_PACK.md) from real questions for a decision that matters.
* Other systems may support features that do not appear in a text answer (channels, integrations, security) – this benchmark ignores them on purpose.
* Pagely was developed alongside this bank. That is a bias: prefer questions you wrote yourself for any claim you intend to publish.
