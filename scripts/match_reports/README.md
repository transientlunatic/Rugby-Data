# Match report extraction (prototype)

Gets scoring events out of prose match reports on club and union sites.

```
python scripts/match_reports/find_reports.py   # sample matches and fetch reports into work/
python scripts/match_reports/make_inputs.py
python scripts/match_reports/extract.py        # model extraction (Haiku by default)
python scripts/match_reports/evaluate.py       # rules parser, score check, comparison with held events
```

An extraction is accepted only if each side's events add up to the final score.

## Sources

- Used: munsterrugby.ie, irishrugby.ie, leinsterrugby.ie, cardiffrugby.wales. Report text stays in `work/`, which is git-ignored.
- BBC: nothing is fetched from it, and its terms forbid scraping, building datasets and use with language models.
  `saved_pages.py` reads pages that were already saved by hand, by rules only, and writes only facts to `json/`.
  The pages are never committed. Data from them carries `lineup_source` / `events_source` of `bbc.co.uk`.

## Full 2001-08 run (2026-12-25)

`run_all.py` then Haiku agents then `apply.py`: 675 matches without events, 253 reports, 166 accepted and written to
`json/` with `events_source` and `events_url`. The rules parser accepted 99 of them, and agreed with Haiku on each team's
try count in all 99. None of the 166 has been compared with a second publication.

## First results (2026-12-25, Celtic League)

- Random sample of 40 matches from 2001-08 without events: 7 had a report, 6 of those were accepted from Haiku and 5 from the rules parser.
- 16 later matches with known events: 5 accepted from Haiku, all matching the held counts and try scorers. 5 of the 16 pages were photo or highlight pages rather than reports.
- The Haiku figures came from a Claude Code Haiku agent following `PROMPT.md`. `extract.py` has not been run.
- The rules parser reads labelled scorer blocks and running-score timelines. It was tuned on this gap sample, so its figure is optimistic.

## Saved pages: Celtic League 2001-11 (2026-12-29)

`python scripts/match_reports/saved_pages.py <folder>` reads the saved pages. Line-ups are listed full back first in most
reports and loose head first in some later ones; semicolons or the positions players hold elsewhere decide which, and a
list that cannot be settled is skipped. Names are as printed, then joined with the `join-players` rules.
Scorers that do not add up to the score are left out, and scorers already held are never replaced.
