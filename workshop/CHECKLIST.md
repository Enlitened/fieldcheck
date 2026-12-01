# Before the workshop

## Facilitator: a week before

- [ ] Read the [facilitator notes](FACILITATOR.md) and do all three exercises yourself.
- [ ] Decide on laptops or paper. Paper suits most mixed groups; laptops suit data staff.
- [ ] Ask participants to bring one piece of past work they might test on (see below).
- [ ] Find out whether anyone from the ethics, IT or privacy office can attend the last 10 minutes.

## Facilitator: the day before

Install [uv](https://docs.astral.sh/uv/) and fieldcheck, and build the files. Nothing here needs an API key, and nothing is sent to an AI service.

```sh
git clone https://github.com/Enlitened/fieldcheck
cd fieldcheck
uv sync
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out valk.html
uv run fieldcheck report examples/filges-2018-test-v2 --out filges.html
uv run fieldcheck table examples/*-test-v2*
```

- [ ] `valk.html` and `filges.html` open in a browser with the network off.
- [ ] `cases/systematic-review/failure_codes.csv` opens in a spreadsheet.
- [ ] For paper: print one copy per group of both reports (sections Verdict and Agreement are enough), the three exercises and the codes file filtered to Haiku. Print the [handout](HANDOUT.md) for everyone.
- [ ] For laptops: check each laptop can run the commands above, **while it still has internet**. `uv sync` downloads Python packages; after that, everything runs offline.
- [ ] Optional: `uv sync --group data && uv run fieldcheck data synergy` downloads the public records (no key needed), so the reports show titles. Skip it if the venue's internet is unreliable.
- [ ] Have [DECIDING.md](../docs/DECIDING.md) and [GOVERNANCE.md](../docs/GOVERNANCE.md) open to show at the end.

## Participants: what to bring

Send this a few days before:

> Please bring, in your head or on paper, one piece of past work your team has already judged by hand: for example a systematic review's screening decisions, or survey answers your team coded. Roughly how many records, and how many were included or given each code? You won't share the data itself. If you're bringing a laptop, the facilitator will send install steps separately.

## Room

- [ ] Tables for groups of 2 to 4, and a screen.
- [ ] A whiteboard for the verdict chart in section 2.
- [ ] A timer. Exercises run over if you let them.
