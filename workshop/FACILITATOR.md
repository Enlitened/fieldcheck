# Facilitator notes

Timings add to 90 minutes. Each section lists the point to land, what to do and what to watch for. The exercise answers are at the end of sections 3 to 5: don't hand them out.

**The message of the whole session:** don't trust a claim about AI, including this one, until you have tested it on your own work. A good test can say "not yet", and that is a useful answer.

## 1. Welcome and the question (10 min)

**Land this:** the question isn't "is AI good?" but "is it good enough for this task, on our records, in the way we would use it?"

- Ask the room: who has been told AI can screen, code or extract for them? Who has tried it? Who trusted the result, and why? Take 3 or 4 answers.
- Point out that vendor benchmarks use someone else's records, someone else's criteria and someone else's idea of a good result.
- Introduce fieldcheck in one sentence: it runs Claude on records your team has already judged by hand, and reports how often Claude agrees, where it fails and what it costs.
- Say what it isn't: it isn't a screening tool, and today it tests one task, title and abstract screening.

**Watch for:** people who expect a yes or no about AI in general. Steer back to their own task.

## 2. How a fair test works (15 min)

**Land these five ideas.** The [handout](HANDOUT.md) has them in one place.

1. **Labelled records.** You need records your team has already decided, such as a past review's screening.
2. **Dev and test.** Tune the instructions on one part (dev). Score the other part (test) once, at the end. Tuning on the records you score is marking your own exam.
3. **Recall** is what matters for screening: of the studies your team included, how many did Claude keep in play? Missing a study costs more than reading an extra abstract.
4. **The low end.** With 40 includes, 92% could really be 80%. fieldcheck judges on the low end of the 95% confidence interval, not the headline. To show 95% recall you need at least 73 includes with none missed.
5. **Ways of working.** Sole screener (Claude decides, a person checks its unsure records), cautious filter (Claude drops only its most confident excludes), second screener (Claude replaces the second of two people). Each has a bar to clear.

Draw the verdict chart on a whiteboard: a line at 87% and one at 95%, a dot with a bar either side. Ask: "If the dot is above the line but the bar crosses it, what do we know?"

**Watch for:** "92% is an A". Ask what the 8% were and whether they matter.

## 3. Exercise 1: read a verdict (20 min)

Hand out [Exercise 1](exercises/1-read-a-verdict.md). 12 minutes in groups, 8 minutes back in the room.

**Answers (van_der_Valk_2021, Haiku):**

1. **Not yet shown.** The closest way of working is second screener. It isn't provisional: it is a test split with 112 includes.
2. 103 of 112 includes kept (92%), 95% CI 85 to 96%. The low end is 85%.
3. The verdict is judged on the low end. 92% clears the 87% bar (one human screener's recall in a published trial), but the low end, 85%, doesn't: the true figure could be below what one person manages. The report estimates a test set of about 320 includes would settle it. The cautious filter (105 of 112, 94%, low end 88%) misses the 95% target too.
4. "Claude looks about as good as a second human screener here, but this test is too small to show it, and it hasn't shown it can drop records unread."
5. With nobody checking unsure records it would still keep 102 of 112. Claude marked very few includes unsure here, so the person's check adds little.

**Answers (Filges_2018, Haiku):**

6. With only 38 includes the intervals are wide. The cautious filter's runs from 82.7% to 98.5%, so the true figure could still reach 95%. "Not suitable" needs even the high end to miss every bar; a small sample shouldn't fail Claude any more than it should pass it.
7. At 94.7%, more records would most likely show the cautious filter falls short of 95%, and the second screener's 84% is below 87% too. Keep screening by hand. If the team wants to test again, it needs a few hundred labelled includes, which is several reviews' worth.
8. Without the unsure check, Filges falls to 20 of 38 (53%), but van_der_Valk only to 102 of 112. On Filges Claude leaned on "unsure", so a person reading its unsure records is doing much of the work. That is a cost (Exercise 3) and a reason the "sole screener" label can mislead.

**Watch for:** groups treating "not yet shown" as "failed". It means the test was too small to tell.

## 4. Exercise 2: find a failure pattern (20 min)

Hand out [Exercise 2](exercises/2-find-a-failure-pattern.md). 12 minutes in groups, 8 back in the room. If spreadsheets are slow, give each group one review to read.

**Answers (Haiku, 43 misses):**

| Review | Misses | label_question | missing_information | strict_reading |
|---|---|---|---|---|
| Butink_2023 | 6 | 4 | 0 | 2 |
| Filges_2018 | 6 | 4 | 1 | 1 |
| Mejean_2024 | 13 | 3 | 0 | 10 |
| Sanchez-Gomez_2024 | 9 | 2 | 7 | 0 |
| van_der_Valk_2021 | 9 | 9 | 0 | 0 |

2. **van_der_Valk_2021:** all 9 are `label_question`, 8 of them on the outcome. None of the abstracts mentions hair cortisol, which the criteria require; they measure cortisol in saliva, urine or blood, or not at all. The team seems to have kept cortisol-and-weight studies whatever the sample. What to change: check the labels with the team first. If the team's practice was broader than its written criteria, write that into the criteria. Don't count these as Claude errors until someone has looked. (All three models missed the same 9 records.)
3. **Mejean_2024:** 10 of 13 are strict readings, 9 of them on the outcome. The team counted poverty, regional losses and differences between countries as "economic inequality". Claude wanted an explicit inequality outcome. What to change: write the team's broader reading into the criteria, with examples. Test the new wording on dev records, then on **fresh** test records. Re-scoring the same test split after changing the prompt is tuning on the test.
4. Sanchez-Gomez_2024 is worth a mention too: 7 of 9 misses are `missing_information`, where the abstract doesn't state the deciding fact. Better wording won't fix that. Only a "when in doubt, include" rule, or reading the full text, will.
5. **No miss in all 135 is coded `misread`.** Claude described the records accurately and disagreed about where to draw a line. That is fixable with wording, but it also means Claude's reasons will usually sound plausible to a person checking them. Plausible isn't the same as right.
6. No. These were excludes, and nobody checks excludes when Claude is the sole screener. As a second screener, the person screening everything might catch them.

**Caveats to say out loud:** Claude proposed these codes and a person hasn't checked them yet. A blind second Claude pass agreed on 11 of 15. The counts per review are small.

## 5. Exercise 3: judge a cost (15 min)

Hand out [Exercise 3](exercises/3-judge-a-cost.md). 9 minutes in groups, 6 back in the room.

**Answers:**

1. A year (6,000 records): Haiku $0.60, Sonnet $8.82, Opus $19.50.
2. One test run of each model on 1,000 records: about $4.82. Tuning on dev adds a little.
3. $1.47 × 2 × 1.1 ≈ $3.23 per 1,000 records.
4. As a second screener, Claude replaces the second person's full screen: 6,000 ÷ 120 = 50 hours a year. A person still screens everything once, and Claude sends some extra records to full text. Then there is the setup: labelling or finding test records, the governance paperwork, the test itself and spot checks in live use.
5. Steadier answers (3.0% of answers changed on rerun, against 6.5%) and slightly fewer records to read. Not more includes kept (the difference could be chance), and not a different verdict on any review.
6. A difference in includes kept on their own test, beyond chance, or a need for steadier answers (for example, if results must be reproducible).

**Land this:** the API fees are small next to people's time. The real costs are labelling, checking Claude's unsure records and getting approval.

## 6. Deciding, and your next step (10 min)

- Walk through [DECIDING.md](../docs/DECIDING.md): what each verdict lets a team do, the checks before relying on it and when to stop.
- Show [GOVERNANCE.md](../docs/GOVERNANCE.md) sections 1 and 7. Ask: "Is any of your text personal information? Who in your organisation would need to say yes?"
- Each team fills in the back of the handout: which past work they could test on (and how many includes it has), who must approve and one first step with a date.
- Close with the session's message: measure first, then decide. "Not yet" and "no" are good answers to get cheaply.

## Questions you'll get

- **"Will the next model be better?"** Maybe. Test it the same way: same test records, same verdict rules. fieldcheck keeps every run, so you can compare.
- **"Can't we just paste records into a chat app?"** Chat apps are different products with different terms and no measurement. This kit uses the API under Anthropic's commercial terms (see GOVERNANCE.md).
- **"Has Claude seen these reviews before?"** Possibly: they're public, so the case-study results may be optimistic. A test on a review published after the model's training cutoff is planned. Your own unpublished work avoids the problem.
- **"Why not just report agreement (kappa)?"** It weighs a missed study and an extra read equally, and it shifts with how many includes a review has. Recall's low end answers the question a screening team asks.
- **"What about coding open-text answers?"** The method carries over: labelled examples, a frozen test, the low end, the failures. fieldcheck doesn't measure that task yet.
- **"Is the author selling something?"** Point to the README's "Independence and interests" section, and to the fact that every run, including the ones where Claude falls short, is published in the repo.
