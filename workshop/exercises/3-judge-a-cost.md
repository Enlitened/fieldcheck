# Exercise 3: judge a cost (15 minutes)

Three models scored the same 3,673 test records with the same prompt, at medium effort, through Message Batches (half price). Pooled over the five reviews:

| Model | Includes kept (of 372) | Excludes ruled out | Answers changed on rerun | Per 1,000 records |
|---|---|---|---|---|
| Claude Haiku 5.5 | 329 (88%) | 91% | 6.5% | $0.10 |
| Claude Sonnet 5.5 | 335 (90%) | 93% | 3.0% | $1.47 |
| Claude Opus 5.5 | 317 (85%) | 95% | 1.1% | $3.25 |

On the same records, Sonnet kept 15 includes that Haiku dropped, and Haiku kept 9 that Sonnet dropped: a difference that could be chance (McNemar p = 0.31). Sonnet kept 21 that Opus dropped, and Opus kept 3 that Sonnet dropped (p < 0.001). Prices are US dollars at list prices checked on 2026-11-30.

**Laptop:** `uv run fieldcheck table examples/*-test-v2*` prints every run's figures. The full comparison is at https://enlitened.github.io/fieldcheck/compare.html.

## The scenario

A small evidence team screens about **6,000 titles and abstracts a year**, across three reviews. Today two people screen every record. They have one past review with 1,000 records they screened by hand, which they could use as a test set.

For this exercise, assume a person screens **120 records an hour**. Use your own figure if you know it.

## In your group

1. What would a year of screening cost in API fees with each model?
2. What would it cost to test all three models on the 1,000-record past review?
3. Their ethics office asks for zero data retention, which means direct calls instead of batches (twice the price), and US-only processing (1.1 times). What is Sonnet's cost per 1,000 records then?
4. Suppose the test showed Claude could be a second screener. How many hours of screening a year might that free up? What still needs a person's time?
5. Sonnet costs about 15 times as much as Haiku. On this evidence, what does the extra money buy, and what doesn't it buy?
6. What would you need to see in **your own** test before paying for the dearer model?

## Bring back to the room

Which model would you test first, and what is the biggest cost that isn't on the invoice?
