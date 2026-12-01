# Exercise 1: read a verdict (20 minutes)

Two real fieldcheck reports. Both are Claude Haiku 5.5 screening titles and abstracts on a held-out test split, with the same frozen prompt. One review is in life sciences, the other in education.

## Open the reports

**Laptop:**

```sh
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out valk.html
uv run fieldcheck report examples/filges-2018-test-v2 --out filges.html
```

Open both files in a browser. They work offline.

**Paper or screen:** your facilitator has printed or shared both. (The first one is online at https://enlitened.github.io/fieldcheck/example-report.html, and in the repo as `docs/example-report.html`.)

The record titles and Claude's reasons are left out of these copies, because the abstracts belong to their publishers. You don't need them for this exercise.

## In your group

Start with **van_der_Valk_2021** (hair cortisol and obesity).

1. What is the verdict? Is it marked provisional, and why?
2. Find the line "Claude's includes and unsures kept ... of your team's includes". What is the headline figure, and what is the low end of its interval?
3. Which bar did that low end clear? Which bar did it miss?
4. In one sentence a program lead would understand: what could this team do with Claude, and what couldn't it?
5. Find the row "If nobody checked the records Claude marks unsure". How much does the person's check matter here?

Now **Filges_2018** (class size and achievement).

6. Its headline recall is 84%, above the 80% second-screener bar. Why is the verdict "not yet shown" rather than "second screener"?
7. The report says how many includes a test would need. Is that realistic for a team like this?
8. Compare the "unsure not checked" figures in the two reports. What does that tell you about how Claude behaves on each review?

## Bring back to the room

One sentence per review: what would you tell your program lead?
