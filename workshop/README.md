# Measure first: testing AI on your own work

A 90-minute workshop for nonprofit and research teams who are being told "AI can do your screening" and want to know whether to believe it. Participants learn to read an honest test of Claude, find where it fails and weigh the cost. They leave with a plan for testing it on their own work.

Anyone who has read fieldcheck's [README](../README.md) can run it. No one needs an API key, and the exercises use only the real runs committed in [`examples/`](../examples/), so nothing is sent anywhere and nothing is billed.

## Who it's for

- **Participants:** researchers, program leads, evidence and data staff. No coding or AI background needed. 6 to 20 people works well, in groups of 2 to 4.
- **Facilitator:** someone comfortable with systematic-review screening, or willing to read the facilitator notes closely. You don't need to be an AI specialist.

## What participants leave with

1. They can read a fieldcheck verdict and say what it does and doesn't let a team do.
2. They can find a pattern in Claude's mistakes and say what to change, and what not to.
3. They can estimate what using Claude would cost their team, in dollars and in people's time.
4. They have a filled-in first step: what labelled records they already hold, and who must approve sending them.

## Timed outline

| Start | Length | Section | Materials |
|---|---|---|---|
| 0:00 | 10 min | **Welcome and the question.** "Is it good enough for *our* work?" Why vendor claims don't answer it. | [Facilitator notes §1](FACILITATOR.md#1-welcome-and-the-question-10-min) |
| 0:10 | 15 min | **How a fair test works.** Labelled records, dev and test splits, recall, the low end of an interval and the three ways of working. | [§2](FACILITATOR.md#2-how-a-fair-test-works-15-min), [handout](HANDOUT.md) |
| 0:25 | 20 min | **Exercise 1: read a verdict.** Two real reports, both not yet shown, for different reasons. | [Exercise 1](exercises/1-read-a-verdict.md) |
| 0:45 | 20 min | **Exercise 2: find a failure pattern.** Sort 135 coded misses and see where they cluster. | [Exercise 2](exercises/2-find-a-failure-pattern.md) |
| 1:05 | 15 min | **Exercise 3: judge a cost.** Three models, one budget and the cost no invoice shows. | [Exercise 3](exercises/3-judge-a-cost.md) |
| 1:20 | 10 min | **Deciding, and your next step.** The decision guide, the governance template and one action per team. | [§6](FACILITATOR.md#6-deciding-and-your-next-step-10-min), [DECIDING.md](../docs/DECIDING.md), [GOVERNANCE.md](../docs/GOVERNANCE.md) |

There is no break in 90 minutes. If you have two hours, add 10 minutes to each exercise and a 10-minute break after Exercise 2.

## Two ways to run the exercises

- **Laptops.** Participants (or one per group) have fieldcheck installed and rebuild the reports themselves. See the [checklist](CHECKLIST.md).
- **Paper or screen.** The facilitator builds the files beforehand and prints them or shares them. Every exercise works this way, and it suits groups who don't use a terminal.

## Files

| File | For |
|---|---|
| [CHECKLIST.md](CHECKLIST.md) | Before the day: facilitator setup and what to ask participants to bring |
| [FACILITATOR.md](FACILITATOR.md) | What to say, what to ask, answers to the exercises and questions you'll get |
| [HANDOUT.md](HANDOUT.md) | One page for participants to keep |
| [exercises/](exercises/) | The three exercises, one page each |

## Reusing it

The workshop is MIT-licensed with the rest of the repo. Change the examples, timings and wording for your audience. If you run it, an issue saying what worked and what didn't helps the next facilitator. Please don't present the case-study results as evidence about your participants' own field: the point of the session is that they test on their own records.
