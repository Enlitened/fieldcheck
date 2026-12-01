# Help wanted: people the project needs

Two milestones depend on people, not code. If you can help with either, please open an issue.

## 1. Two dual screeners (M5)

**Why:** SYNERGY has one final human label per record. To say "Claude agrees with experts about as often as experts agree with each other", we need two people to screen the same ~200 records independently.

**Who:** research assistants, PhD students or research staff who have done title/abstract screening before. Two to three hours each.

**A second, smaller job for the same people (about 30 minutes):** check a sample of the failure codes from M4. For 15 records the team included and Claude excluded, say whether you agree with the reason Claude gave for the miss: a possible label error, missing information, a misapplied criterion, or a stricter reading than the team. Claude proposed every code, and a second Claude pass agreed on 11 of 15. Only someone who screens for a living can say which reading is right. Five records where the two passes disagreed matter most. Their answers go in the `human_check` column of `cases/systematic-review/failure_codes.csv`.

**Ask (draft):**

> Hi [name],
>
> I'm an AI engineer in Sydney working on fieldcheck, an open source tool that checks how well Claude screens titles and abstracts against decisions a review team has already made. It's my own independent project. It isn't tied to Anthropic or any tool vendor.
>
> I'm looking for two experienced screeners to screen the same 200 or so records from a published, openly licensed review. It should take two to three hours. Your decisions become the human baseline that Claude gets compared with. If you can spare another half hour, I'd also like your view on 15 records where Claude and the review team disagreed.
>
> You'd be credited in the write-up if you want to be. You'd also see the results before anyone else. Would you be up for it? No worries at all if not.
>
> Thanks,
> [Your name]

**Where to look:** Cochrane Australia, evidence synthesis groups and research centres that run systematic reviews. University library systematic-review services usually don't screen themselves, but they can point you to people who do.

## 2. One real researcher (M6)

**Why:** the strongest test of fieldcheck is one real researcher running it on their own data and saying what they learnt.

**Who:** someone at an Australian or APAC university, research institute or nonprofit who has a completed screening or coding project with their human decisions saved (Covidence, Rayyan or ASReview exports all work).

**Ask (draft):**

> Hi [name],
>
> I'm an AI engineer in Sydney. I've built fieldcheck, a free open source tool that tests how Claude would have done on a screening or coding job you've already finished. Your team's decisions are the answer key. It runs on your own computer and only the record text and your criteria go to the API.
>
> The report shows which of your includes Claude would have missed and what it would cost. It doesn't touch your project. On five public reviews the cheapest Claude model kept 88% of the team's includes, with no clear difference from the mid-range model, at a fifteenth of the price. That wasn't enough to show it could stand in for a second human screener on any of them: the test sets were too small to be sure either way.
>
> Could we run it together on one past review? It'd take about an hour and I'd cover the API cost. Nothing gets published without your written OK. You'd see the report first.
>
> Thanks,
> [Your name]

**Offer:** run it with them, cover the API cost, and get their permission before quoting them.

## Data handling promise (say it up front)

- Their data stays on their machine apart from the API calls, which carry only the record text and the criteria.
- Nothing is published without written permission.
- They see the report before anyone else.
