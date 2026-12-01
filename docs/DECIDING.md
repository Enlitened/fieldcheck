# Deciding: should we use Claude for screening?

A one-page guide for a small team that has run fieldcheck, or is about to. It takes you from the report's verdict to a decision you can defend. It covers title and abstract screening, the one task fieldcheck tests today. If your question is about coding open-text answers, the same steps apply, but fieldcheck can't measure that task yet.

## 1. What the verdict means in practice

| Verdict | What your team would do | What it doesn't mean |
|---|---|---|
| **Sole screener** | Claude's includes go to full text. A person reads only what Claude marks unsure or doesn't answer. Claude's excludes are dropped unread. | That Claude never misses. Its recall's low end cleared your target (95% by default) on this test split. On new records it can still miss more. |
| **Cautious filter** | Claude drops only the records it excludes with full confidence (5 of 5). A person screens everything else. | That every confident exclude is safe. The report's confidence table shows how many your team had included. |
| **Second screener** | One person screens every record, and so does Claude. A record goes on unless both exclude it. Claude stands in for the second human screener. | That Claude catches the studies a person misses. That needs a second person's labels (`label_rater2`). Without them the verdict is **provisional**. With them, the report shows what Claude adds to your second rater; read that, because the verdict itself judges Claude's own recall against 87%, one human screener's recall in a published trial. |
| **Not yet shown** | Keep screening as you do now. The interval reaches a bar, but its low end doesn't, so the data can't tell either way. | That Claude failed. The test split was too small, or the result too close to the bar, to tell. The report says how many includes a test would need. |
| **Not suitable** | Keep screening as you do now. Even the high end of each interval missed its bar, or Claude ruled out too few records to save reading. | That Claude can never do this task. It didn't on these records, with this prompt and model. |
| **Can't judge** | Fix the run first. Over 5% of records, or of your includes, got no answer (refused, cut off or unreadable). | Anything about Claude's accuracy. The answers that are missing could change the result. |

**Provisional** means one of these: the result is from a dev split, the run was a sample, there were fewer than 30 includes, or it is a second screener without second-rater labels (or with fewer than 30 includes among the records that have them). Treat a provisional verdict as a reason to test further, not to change how you work.

## 2. Check these before you rely on it

1. **It was the test split, scored once,** after the prompt and criteria were frozen. A result on dev, or a test split re-run until it passed, has been tuned to those records.
2. **There were enough includes.** To show 95% recall the test split needs at least 73 includes with none missed, and a realistic chance takes a few hundred. `fieldcheck validate` tells you what yours could show.
3. **It passed by a margin, or it was repeated.** A pass just over a bar, or one model's pass out of several tried, can be luck. Repeat it on new records before you rely on it.
4. **You read the missed includes.** Look at the report's disagreements. Do they cluster on one criterion, one population or one kind of study? Would missing those studies change your review's conclusions? Some may be your team's label errors: fix the labels for the next test, not this one.
5. **Your live records look like the test records:** the same topic, databases and criteria. A new search, a new field or rewritten criteria is a new test.
6. **You will run what you tested.** The same model, effort, prompt version and criteria. When any of them changes, test again. Models are updated and retired.
7. **Your ethics, IT or privacy office has approved the data flow.** Fill in [GOVERNANCE.md](GOVERNANCE.md) and attach `fieldcheck governance config.yaml`, which describes the run before anything is sent.
8. **Someone keeps checking.** Plan a spot check in live use: for example, a person screens a random 10% of what Claude excluded, and you stop if they find includes.
9. **You report it.** Say in your methods how Claude was used, which model and what the test showed. Check what your journal or funder asks for.

## 3. When to stop

Stop, and keep screening by hand, if any of these is true:

- the verdict is not suitable, not yet shown or can't judge, and you have no larger labelled set to test on
- the misses fall on studies that would change your conclusions, whatever the recall figure says
- the only way to a better verdict is to change the prompt after seeing the test results
- your governance office says no, or can't approve the region or retention you need
- checking Claude's unsure records would take your team about as long as screening them
- a live spot check finds an include among Claude's excludes beyond what the test led you to expect

Stopping is a result, not a failure. Write down what you tested and why you stopped, so the next team doesn't start from zero.

## 4. What it costs

Measured on the five case-study test splits (3,673 titles and abstracts per model), at medium effort, through Message Batches ([results](../README.md#results-so-far)):

| Model | Per 1,000 records | 5,000 records | 20,000 records |
|---|---|---|---|
| Claude Haiku 5.5 | $0.10 | $0.50 | $2.00 |
| Claude Sonnet 5.5 | $1.47 | $7.35 | $29.40 |
| Claude Opus 5.5 | $3.25 | $16.25 | $65.00 |

US dollars at list prices checked on 2026-11-30. How these change:

- **Direct calls** (`mode: sync`) cost about twice as much: Batches are half price. You may need direct calls if your organisation has a zero data retention agreement (see [GOVERNANCE.md](GOVERNANCE.md#3-what-anthropic-keeps-and-for-how-long)).
- **US-only processing** (`inference_geo: us`) costs 1.1 times as much.
- **Longer records cost more.** These figures are for titles and abstracts. Full texts would cost many times more.
- **Testing is cheap next to the people.** Testing all three models on 1,000 labelled records costs about $4.82. The real cost is the person's time to label the records and to read what Claude marks unsure.

On the case-study evidence, the dearer models didn't clearly earn a better verdict. With unsure records checked, Haiku kept about as many includes as Sonnet, at a fifteenth of the cost; Sonnet made fewer fully confident misses, which matters if you plan to use the cautious filter, and Sonnet and Opus gave steadier answers on rerun. Test the cheapest model first, and move up if your own results show a reason to.

---

*This guide is about evidence, not rules. Your review's own methods, your field's guidance and your ethics approval come first.*
