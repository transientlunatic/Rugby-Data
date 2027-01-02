# Automated Data Updates

This repository includes automated data fetching and updates via GitHub Actions.

## How It Works

The repository is configured to automatically update rugby match data:

- **Schedule**: Every Monday at midnight (UTC)
- **Manual Trigger**: Can be triggered manually from the GitHub Actions tab

## What Gets Updated

Currently, the automation supports the following competitions, defined in `LEAGUE_CONFIGS` in `rugby/update.py`:

> **Source change (November 2026).** The InCrowd feed now rejects requests
> without an `X-APP-ID` header, and we don't have an app id. Until one is set
> as the `INCROWD_APP_ID` repository secret (it is passed to the update step
> and sent automatically), the club competitions update from **ESPN** instead:
> URC, Premiership, Top 14, Champions Cup and Challenge Cup. See "ESPN" under
> Data Sources.
>
> **Pro D2 and the RFU Championship** are not on ESPN and no longer use InCrowd
> at all:
> - **Pro D2** comes from the French league's site, `prod2.lnr.fr`: fixtures,
>   results, tries, conversions, penalties, cards, replacements and lineups. It
>   doesn't record missed kicks.
> - **RFU Championship** comes from `ultimaterugby.com`: fixtures, results,
>   scoring (missed kicks included), cards and lineups. Replacements are only
>   recorded for some matches, rounds are counted from each club's games, and
>   play-offs appear only once their clubs are known.
>
> Neither adds lineups before a match is played. Where a source's scoring events
> don't add up to the final score, the result is kept and the events left out.

InCrowd Sports API (club competitions):
- **URC (United Rugby Championship)**: Latest season data including:
  - Match results for completed games
  - Future fixtures (without results)
  - Player lineups, scores, substitutions, and cards (for completed matches)
- **Gallagher Premiership**: English top-tier rugby league with complete match data
- **RFU Championship**: English second-tier rugby league with complete match data
- **Top 14**: French top-tier rugby league with complete match data
- **Pro D2**: French second-tier rugby league with complete match data
- **European Rugby Champions Cup**: Premier European club competition
- **European Rugby Challenge Cup**: Secondary European club competition

Wikipedia (internationals and competitions without an API feed):
- **Six Nations Championship**
- **Mid-year Internationals**
- **End-of-year Internationals**
- **Rugby World Cup** (World Cup years only)
- **Super Rugby**
- **Rugby Championship** (Argentina / Australia / New Zealand / South Africa)
- **Japan Rugby League One**
- **Currie Cup**
- **National Provincial Championship (NPC)**
- **Rugby Europe Championship** (tier-2 European nations)

**Major League Rugby** (United States / Canada) takes fixtures and results from
ESPN (league 289262), and line-ups and timelines where ESPN has them, which is
rarely. Scorers come from Wikipedia's season page. ESPN names old matches after
whoever holds a franchise now; `mlr_name` in `rugby/scrapers/espn.py` puts back
the name used at the time.

Club competitions include the same detailed data structure with match results, player lineups, scoring events, and match officials when available. Wikipedia-sourced competitions include results and, where the source page has them, lineups and scoring events.

### Adding New Leagues

The system is designed to be easily extensible. To add support for a new league:

1. For a club competition on the InCrowd Sports API, obtain the competition ID and provider, then add an entry to the `LEAGUE_CONFIGS` dictionary in `rugby/update.py`:

```python
LEAGUE_CONFIGS = {
    'urc': {...},
    'premiership': {
        'comp_id': 1011,  # Competition ID from API
        'provider': 'rugbyviz',
        'name': 'Gallagher Premiership',
        'filename_prefix': 'premiership'
    }
}
```

2. For a competition without an API feed, add an entry with `'provider': 'wikipedia'` instead (see the internationals/Super Rugby/NPC entries in `rugby/update.py` for examples), and confirm `rugby/scrapers/six_nations.py`'s page-title logic resolves the right Wikipedia page for it. If the league's season doesn't start in August (the default) or run on the calendar year, set `'season_start_month'` to the month it actually starts (see `japan-league-one`, which starts in December) so the auto-computed "current season" doesn't point at a not-yet-started season.

3. The league will automatically be available via `rugby data update -t <code>` and GitHub Actions.

## Squad Data Updates

In addition to match data, the repository automatically scrapes tournament squad lists from Wikipedia:

- **Schedule**: Every Thursday at 12:00 UTC (aligned with typical lineup/squad announcement timing)
- **Manual Trigger**: Can be triggered manually from the GitHub Actions tab (workflow: "Update Squads"), with optional `year` and `tournaments` inputs
- **Coverage**: Six Nations Championship, Rugby Championship, Rugby World Cup

Squad pages don't exist year-round (e.g. before a tournament's squads are announced, or in a non-World-Cup year for the World Cup), so a missing page for a given tournament/year is expected and does not fail the workflow - it's simply skipped.

Squad data is saved to `squads/{year}_{tournament}_squads.json` via `rugby data scrape-squads --year <year> --tournament "<name>"`.

## Manual Updates

You can manually trigger an update from the GitHub Actions interface:

1. Go to the "Actions" tab in the repository
2. Select "Update Rugby Data" workflow
3. Click "Run workflow"
4. Optionally specify:
   - A specific season (e.g., "2024-2025")
   - Tournaments to update (e.g., "urc" or "all")
   - Dry run mode (to preview changes without committing)

## How to Run Locally

To update data locally:

```bash
# Install dependencies
pip install .

# Update current season (default - URC)
rugby data update

# Update specific season
rugby data update --season "2024-2025"

# Dry run (preview changes)
rugby data update --dry-run

# Update specific tournaments
rugby data update -t premiership
rugby data update -t euro-champions
rugby data update -t top14

# Update all available tournaments
rugby data update -t all

# Update multiple specific tournaments
rugby data update -t urc -t premiership -t euro-champions

# Available tournament codes: urc, premiership, championship, top14, pro-d2,
# euro-champions, euro-challenge, six-nations, mid-year-internationals,
# end-of-year-internationals, world-cup, super-rugby, rugby-championship,
# japan-league-one, currie-cup, npc, major-league-rugby, rugby-europe-championship
```

## Data Sources

### InCrowd Sports API
- **Source**: rugby-union-feeds.incrowdsports.com
- **Provider**: rugbyviz
- **Format**: JSON API
- **Reliability**: High - Official data feed
- **Coverage**: Complete match data including lineups, scores, and events

| League Code | Competition ID | Description |
|-------------|---------------|-------------|
| urc | 1068 | United Rugby Championship (Celtic League / Pro12 / Pro14) |
| premiership | 1011 | Gallagher Premiership (English top-tier) |
| championship | 1051 | RFU Championship (English second-tier) |
| top14 | 1002 | French top-tier rugby |
| pro-d2 | 1013 | French second-tier rugby |
| euro-champions | 1008 | European Rugby Champions Cup |
| euro-challenge | 1026 | European Rugby Challenge Cup |

### ESPN
- **Format**: JSON, undocumented and unauthenticated: the site API's scoreboard
  and match summary, and the core API's play-by-play
  (`sports.core.api.espn.com/v2/sports/rugby/leagues/{league}/events/{id}/competitions/{id}/plays`)
- **Used for**: the weekly update of the club competitions while no InCrowd app
  id is configured (`rugby/espn_sync.py`), `rugby data enrich-events` and
  `rugby data enrich-lineups`
- **Coverage**: results, fixtures, scoring events with minute and scorer, and
  lineups with substitution and card minutes. Celtic League from 2008-09.
  No missed kicks, and no round numbers: matches already in a file keep their
  round; new ones take the round of fixtures within three days (or of the
  `TBC v TBC` knockout slot they replace).
- **Safeguards**: existing scoring events and minute-stamped lineups are never
  replaced; events that don't add up to the final score are not written (the
  result is); a fixture already in the file with a different score or with
  home and away swapped is reported, not duplicated. Rows added or filled are
  tagged `"source"`, `"events_source"` or `"lineup_source": "espn"`.

| File prefix | ESPN league id |
|-------------|----------------|
| celtic | 270557 |
| premiership | 267979 |
| euro-champions | 271937 |
| euro-challenge | 272073 |
| top14 | 270559 |

### Wikipedia
- **Format**: Wikitext, parsed by `rugby/scrapers/six_nations.py`
- **Reliability**: Medium - depends on page structure staying consistent
- **Coverage**: Results always; lineups and scoring events when the source page includes them

| League Code | Description |
|-------------|-------------|
| six-nations | Six Nations Championship |
| mid-year-internationals | Mid-year (summer) internationals |
| end-of-year-internationals | End-of-year (autumn) internationals |
| world-cup | Rugby World Cup (World Cup years only) |
| super-rugby | Super Rugby |
| rugby-championship | Rugby Championship (Argentina / Australia / New Zealand / South Africa) |
| japan-league-one | Japan Rugby League One |
| currie-cup | Currie Cup |
| npc | National Provincial Championship (New Zealand) |
| major-league-rugby | Major League Rugby (United States / Canada) |
| rugby-europe-championship | Rugby Europe Championship (tier-2 European nations) |

### Known Issues

- **Rugby Europe Championship**: newly added, not yet verified against the live Wikipedia pages (see PR for details) - recommend a `--dry-run` before relying on it in the weekly schedule.

### Future Enhancements

The system can be extended to support:

- Rugby Europe Super Cup - pending API availability or alternative data source
- Improved error handling and retry logic
- Data validation and consistency checks

To add a new league, update the `LEAGUE_CONFIGS` dictionary in `rugby/update.py`.

## Troubleshooting

If the automation fails:

1. Check the GitHub Actions logs for specific errors
2. Verify that the data source APIs are accessible
3. Check if there are any structural changes to the API responses
4. Run manually with `--dry-run` to diagnose issues

## Contributing

If you notice any issues with the automated updates:

1. Check existing issues in the repository
2. Open a new issue with details about the problem
3. Include the workflow run ID if applicable
