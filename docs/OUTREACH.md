# Help wanted: people the project needs

Two milestones depend on people, not code. If you can help with either, please open an issue.

## 1. Two dual screeners (M5)

**Why:** SYNERGY has one final human label per record. To say "Claude agrees with experts about as often as experts agree with each other", we need two people to screen the same ~200 records independently.

**Who:** research assistants, PhD students or librarians who have done title/abstract screening before. Two to three hours each.

**A second, smaller job for the same people (about 30 minutes):** check a sample of the failure codes from M4. For 15 records the team included and Claude excluded, say whether you agree with the reason Claude gave for the miss: a possible label error, missing information, a misapplied criterion, or a stricter reading than the team. Claude proposed every code, and a second Claude pass agreed on 11 of 15. Only someone who screens for a living can say which reading is right. Five records where the two passes disagreed matter most. Their answers go in the `human_check` column of `cases/systematic-review/failure_codes.csv`.

**Ask (draft):**

> Hi [name]. I'm building an open-source tool that helps researchers check whether an AI model is good enough to help with systematic review screening *on their own review*, before they rely on it. I need two experienced screeners to independently screen about 200 titles and abstracts from a published, openly licensed review (about 2–3 hours). Your labels give the human-to-human baseline the AI is compared with. If you have another half hour, I'd also value your view on 15 cases where the AI and the review team disagreed. You'd be credited in the write-up, and I'm happy to share the results first. Would you be up for it?

**Where to look:** university library systematic-review services, Cochrane Australia volunteers, Evidence Synthesis networks.

## 2. One real researcher (M6)

**Why:** the strongest test of fieldcheck is one real researcher running it on their own data and saying what they learnt.

**Who:** someone at an Australian or APAC university, research institute or nonprofit who has a completed screening or coding project with their human decisions saved (Covidence, Rayyan or ASReview exports all work).

**Ask (draft):**

> Hi [name]. I've built a free, open-source tool that tests how well Claude would have done on a screening or coding task you've already completed, using your own human decisions as the answer key. It runs on your machine and produces a short report: agreement with your team, where it fails, and what it would cost. It doesn't change your project. I'd love to run it with you on one past review and hear whether the report is useful. It takes about an hour of your time.

**Offer:** run it with them, cover the API cost, and get their permission before quoting them.

## Data handling promise (say it up front)

- Their data stays on their machine apart from the API calls.
- Nothing is published without written permission.
- They see the report before anyone else.
