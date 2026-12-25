# Match report extraction (prototype)

Gets scoring events out of prose match reports on club and union sites. It changes nothing in `json/`.

```
python scripts/match_reports/find_reports.py   # sample matches and fetch reports into work/
python scripts/match_reports/make_inputs.py
python scripts/match_reports/extract.py        # model extraction (Haiku by default)
python scripts/match_reports/evaluate.py       # rules parser, score check, comparison with held events
```

An extraction is accepted only if each side's events add up to the final score.

## Sources

- Used: munsterrugby.ie, irishrugby.ie, leinsterrugby.ie. Report text stays in `work/`, which is git-ignored.
- Not used: BBC. Its terms forbid scraping, building datasets and use with language models.

## First results (2026-12-25, Celtic League)

- Random sample of 40 matches from 2001-08 without events: 7 had a report, 6 of those were accepted from Haiku and 5 from the rules parser.
- 16 later matches with known events: 5 accepted from Haiku, all matching the held counts and try scorers. 5 of the 16 pages were photo or highlight pages rather than reports.
- The Haiku figures came from a Claude Code Haiku agent following `PROMPT.md`. `extract.py` has not been run.
- The rules parser reads labelled scorer blocks and running-score timelines. It was tuned on this gap sample, so its figure is optimistic.
