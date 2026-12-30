"""
Data management CLI commands: update, scrape, scrape-squads, info.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import click

from ..update import (
    LEAGUE_CONFIGS, MAX_ERRORS_TO_DISPLAY,
    update_league_data, default_season_for_league, seasons_to_update
)
from ..data_loader import find_data_dir, show_data_info
from .. import player_names
from ..scrapers.squads import scrape_squads, get_page_title
from ..cleanup import clean_directory
from ..enrich import enrich_season, season_mismatches, seasons_on_disk
from ..espn_sync import sync_season
from ..fix_dates import fix_directory
from ..scrapers.espn import ESPN_DETAIL_ONLY, ESPN_LEAGUES
from ..team_names import normalise_directory
from ..validation import ERROR, summarise, validate_directory


@click.group()
def data():
    """Data acquisition and management commands."""
    pass


@data.command()
@click.option('--check', is_flag=True, help='Report what would change and exit 1 if anything would; write nothing.')
def normalise(check):
    """Make team names and season filenames canonical in the JSON data.

    See rugby/team_names.py for the name table. Safe to re-run.
    """
    report = normalise_directory(find_data_dir(), check=check)
    if not report:
        click.echo("All team names and filenames are canonical.")
        return
    totals = {}
    for name, info in report.items():
        for old, n in info['teams'].items():
            totals[old] = totals.get(old, 0) + n
        if info['renamed_to']:
            click.echo(f"  rename {name} -> {info['renamed_to']}")
    for old, n in sorted(totals.items(), key=lambda kv: -kv[1]):
        click.echo(f"  {n:6d}  {old!r}")
    click.echo(f"{len(report)} file(s) {'need changes' if check else 'updated'}.")
    if check:
        sys.exit(1)


@data.command(name='enrich-lineups')
@click.option('--tournament', '-t', 'tournaments', multiple=True, required=True,
              type=click.Choice(list(ESPN_LEAGUES.keys())), help='Competition to enrich (repeatable).')
@click.option('--season', default=None, help='One season, e.g. "2024-2025". Default: every season on disk.')
@click.option('--dry-run', is_flag=True, help='Report what would change without writing.')
def enrich_lineups(tournaments, season, dry_run):
    """Add or improve lineups from ESPN.

    ESPN has no substitution minutes, so these lineups record who started and
    who was on the bench only (matches are tagged "lineup_source": "espn").
    A lineup that already has minutes is never replaced.
    """
    json_dir = find_data_dir()
    cache = {}
    for league in tournaments:
        seasons = [season] if season else seasons_on_disk(json_dir, league)
        for s in seasons:
            stats = enrich_season(league, s, json_dir, dry_run, cache)
            if not stats.get('matches') and not stats.get('no_file'):
                continue
            detail = ', '.join(f"{k}={v}" for k, v in sorted(stats.items()) if k != 'matches')
            click.echo(f"{league} {s}: {stats.get('matches', 0)} results; {detail or 'nothing to do'}")


@data.command(name='score-mismatches')
@click.option('--tournament', '-t', 'tournaments', multiple=True, required=True,
              type=click.Choice(list(ESPN_LEAGUES.keys())), help='Competition to check (repeatable).')
@click.option('--season', default=None, help='One season, e.g. "2012-2013". Default: every season on disk.')
@click.option('--json', 'as_json', is_flag=True, help='Print the mismatches as JSON instead of a table.')
def score_mismatches(tournaments, season, as_json):
    """List matches whose score or date disagrees with ESPN.

    Teams must agree (and the date, within a day, for a score mismatch). Nothing
    is changed: these are the matches enrich-lineups skips as "score_mismatch".
    "ev" is what our own scoring events add up to, to show which score our data
    supports (- when the match has no events).
    """
    import json as _json
    json_dir = find_data_dir()
    cache, found = {}, []
    for league in tournaments:
        for s in ([season] if season else seasons_on_disk(json_dir, league)):
            found += season_mismatches(league, s, json_dir, cache)
    if as_json:
        click.echo(_json.dumps(found, indent=2))
        return
    fmt = lambda t: '-'.join('?' if x is None else str(x) for x in t) if t and any(x is not None for x in t) else '-'
    for r in found:
        when = r['date'] if r['kind'] == 'score' and r['date'] == r['espn_date'] else f"{r['date']} (ESPN {r['espn_date']})"
        click.echo(f"{r['league']} {r['season']} [{r['kind']}] {when}: {r['home']} v {r['away']}: "
                   f"ours {fmt(r['ours'])}, ESPN {fmt(r['espn'])}, ev {fmt(r['our_events'])}")
    click.echo(f"{len(found)} mismatch(es).")


@data.command(name='event-gaps')
@click.option('--tournament', '-t', 'tournaments', multiple=True, help='File prefix to check, e.g. celtic (repeatable). Default: all.')
@click.option('--season', default=None, help='One season, e.g. "2026-2027". Default: every season on disk.')
@click.option('--json', 'as_json', is_flag=True, help='Print as JSON.')
@click.option('--fail', is_flag=True, help='Exit 1 if any gap is found.')
def event_gaps(tournaments, season, as_json, fail):
    """List played matches whose scoring events are missing or don't add up to the score.

    Offline. "none": no events at all; "partial": events sum to less (or more)
    than the final score. Try counts, bonus points and player scoring for those
    matches can't be trusted. Fix with enrich-events (ESPN) or by hand.
    """
    import json as _json
    from ..event_gaps import directory_gaps
    rows = list(directory_gaps(find_data_dir(), list(tournaments) or None, season))
    gaps = [r for r in rows if r['record'] == 'gap']
    if as_json:
        click.echo(_json.dumps(rows, indent=2))
    else:
        for r in gaps:
            click.echo(f"{r['league']} {r['season']} [{r['kind']}] {r['date']}: {r['home']} v {r['away']}: "
                       f"score {r['score'][0]}-{r['score'][1]}, events add to {r['events'][0]}-{r['events'][1]}")
        seasons = [r for r in rows if r['record'] == 'summary' and r['gaps']]
        for r in seasons:
            click.echo(f"  {r['league']} {r['season']}: {r['gaps']} of {r['played']} played matches have gaps")
        click.echo(f"{len(gaps)} match(es) with event gaps in {len(seasons)} season file(s).")
    if fail and gaps:
        sys.exit(1)


@data.command(name='fix-penalty-tries')
@click.option('--tournament', '-t', 'tournaments', multiple=True, required=True, help='File prefix, e.g. celtic (repeatable).')
@click.option('--season', default=None, help='One season, e.g. "2026-2027". Default: every season on disk.')
@click.option('--dry-run', is_flag=True, help='Report what would change without writing.')
def fix_penalty_tries(tournaments, season, dry_run):
    """Add the automatic conversion after a penalty try where it is all that is missing.

    ESPN's play-by-play records a penalty try as 5 points, so such matches' events
    fall 2 short. Only matches whose shortfall is exactly that (see event-gaps,
    kind "penalty_try") change; each is tagged "events_fix".
    """
    from ..espn_sync import load_matches, save_matches
    from ..event_gaps import fix_penalty_try_conversions
    json_dir = find_data_dir()
    for league in tournaments:
        for s in ([season] if season else seasons_on_disk(json_dir, league)):
            path = json_dir / f'{league}-{s}.json'
            matches = load_matches(path)
            if matches is None:
                continue
            n = fix_penalty_try_conversions(matches)
            if n:
                click.echo(f"{league} {s}: {n} match(es) fixed" + (" (dry run)" if dry_run else ""))
                if not dry_run:
                    save_matches(path, matches)


@data.command(name='enrich-events')
@click.option('--tournament', '-t', 'tournaments', multiple=True, required=True,
              type=click.Choice(list(ESPN_LEAGUES) + list(ESPN_DETAIL_ONLY)), help='Competition to enrich (repeatable).')
@click.option('--season', default=None, help='One season, e.g. "2010-2011". Default: every season on disk.')
@click.option('--add-missing', is_flag=True, help='Also add completed matches ESPN has and the file lacks.')
@click.option('--dry-run', is_flag=True, help='Report what would change without writing.')
def enrich_events(tournaments, season, add_missing, dry_run):
    """Add scoring events and minute-stamped lineups from ESPN's play-by-play.

    Only fills gaps: events a match already has, and lineups that already
    record substitution minutes, are kept. Events that don't add up to the
    final score are not written. Filled matches are tagged
    "events_source": "espn" (and "lineup_source": "espn").
    """
    if add_missing and set(tournaments) & set(ESPN_DETAIL_ONLY):
        raise click.UsageError('--add-missing is not available for ' + ', '.join(ESPN_DETAIL_ONLY))
    json_dir = find_data_dir()
    cache = {}
    for league in tournaments:
        seasons = [season] if season else seasons_on_disk(json_dir, league)
        for s in seasons:
            stats = sync_season(league, s, json_dir, dry_run=dry_run, add_missing=add_missing, events_cache=cache)
            if stats.get('no_file'):
                continue
            detail = ', '.join(f"{k}={v}" for k, v in sorted(stats.items()))
            click.echo(f"{league} {s}: {detail or 'nothing to do'}")


@data.command(name='fix-dates')
@click.option('--dry-run', is_flag=True, help='Report what would change without writing or renaming.')
@click.option('--no-espn', is_flag=True, help='Only the offline rule (autumn dates a year late); skip ESPN lookups.')
def fix_dates(dry_run, no_espn):
    """Repair match dates that are in the wrong year.

    Autumn matches a year late are moved back; Top 14 files whose dates are
    all wrong get their year rebuilt from the season ESPN identifies (and are renamed if labelled a year early).
    """
    report = fix_directory(find_data_dir(), dry_run=dry_run, use_espn=not no_espn)
    for r in report:
        bits = []
        if r['shifted']:
            bits.append(f"{r['shifted']} autumn dates moved back a year")
        if r['redated']:
            bits.append(f"{r['redated']} years corrected ({r['confirmed']} confirmed by ESPN, {r['disagree']} disagree)")
        if r['renamed_to']:
            bits.append(f"renamed to {r['renamed_to']}")
        click.echo(f"  {r['file']}: " + '; '.join(bits))
    click.echo(f"{len(report)} file(s) {'would change' if dry_run else 'updated'}.")


@data.command(name='join-players')
@click.option('--propose', 'add', is_flag=True,
              help='Add newly found joins to rugby/player_names.json and list the names that cannot be settled.')
@click.option('--check', is_flag=True, help='Report what would change and exit 1 if anything would; write no match files.')
def join_players(add, check):
    """Give players recorded by initial or surname ("S Simmonds") their full name, and one spelling to names
    differing only in accents, capitals, punctuation or spacing.

    Applies the reviewed tables rugby/player_names.json and rugby/player_spellings.json. Safe to re-run.
    """
    directory = find_data_dir()
    rows = player_names.load_table()
    if add:
        joins, unresolved = player_names.propose(directory)
        known = {(r['team'], r['name'], r['first_season']) for r in rows}
        new = [j for j in joins if (j['team'], j['name'], j['first_season']) not in known]
        for r in unresolved:
            click.echo(f"  unresolved: {r['name']} ({r['team']}, {r['first_season']}-{r['last_season']}, "
                       f"{r['appearances']}): {r['reason']} {', '.join(r['candidates'])}")
        click.echo(f"{len(new)} new join(s), {len(unresolved)} unresolved.")
        rows = rows + new
        if not check:
            lines = ',\n'.join(' ' + json.dumps(r, ensure_ascii=False) for r in rows)
            player_names.TABLE.write_text(f'[\n{lines}\n]\n', encoding='utf-8')
    report = player_names.apply_table(directory, rows, check=check)

    spellings = player_names.load_table(player_names.SPELLINGS)
    if add:
        joins, unresolved = player_names.propose_spellings(directory)
        by_name = {(r['name'], r['full']): r for r in spellings}
        for j in joins:
            old = by_name.get((j['name'], j['full']))
            if old:
                old['teams'] = sorted(set(old['teams']) | set(j['teams']))
            else:
                # Rows that led to a spelling now being replaced must lead to its replacement.
                for r in spellings:
                    if r['full'] == j['name'] and set(r['teams']) & set(j['teams']):
                        r['full'], r['teams'] = j['full'], sorted(set(r['teams']) | set(j['teams']))
                for r in rows:
                    if r['full'] == j['name'] and r['team'] in j['teams']:
                        r['full'] = j['full']
                spellings.append(j)
        for names in unresolved:
            click.echo(f"  unresolved spellings: {', '.join(names)}")
        if not check:
            lines = ',\n'.join(' ' + json.dumps(r, ensure_ascii=False) for r in spellings)
            spellings = [r for r in spellings if r['name'] != r['full']]
            table = ',\n'.join(' ' + json.dumps(r, ensure_ascii=False) for r in rows)
            player_names.TABLE.write_text(f'[\n{table}\n]\n', encoding='utf-8')
            player_names.SPELLINGS.write_text(f'[\n{lines}\n]\n', encoding='utf-8')
    for name, n in player_names.apply_spellings(directory, spellings, check=check).items():
        report[name] = report.get(name, 0) + n
    for name, n in report.items():
        click.echo(f"  {name}: {n} name(s) changed")
    click.echo(f"{sum(report.values())} name(s) in {len(report)} file(s) {'would change' if check else 'updated'}.")
    if check and report:
        sys.exit(1)


@data.command()
@click.option('--check', is_flag=True, help='Report what would change and exit 1 if anything would; write nothing.')
def clean(check):
    """Drop duplicate matches and mark placeholder 0-0 fixtures as void.

    Void fixtures (0-0, no scorers or lineups: cancelled or never played) get
    null scores and "status": "void". Safe to re-run.
    """
    report = clean_directory(find_data_dir(), check=check)
    for name, c in report.items():
        click.echo(f"  {name}: {c['duplicates']} duplicate(s) removed, {c['void']} marked void")
    if not report:
        click.echo("No duplicates or placeholder results.")
        return
    click.echo(f"{len(report)} file(s) {'need changes' if check else 'updated'}.")
    if check:
        sys.exit(1)


@data.command()
@click.option('--against', default='HEAD', show_default=True,
              help='Git ref to compare with; only matches new or changed since then are checked.')
@click.option('--all', 'every_match', is_flag=True,
              help='Audit every match (report only; historical problems are expected).')
@click.option('--strict', is_flag=True, help='Fail on warnings too.')
def validate(against, every_match, strict):
    """Check matches the last update added or changed for obvious problems.

    Exits 1 on errors (blank/duplicate/non-canonical teams, half results, ...),
    so a scheduled job stops before committing them. Warnings (e.g. 0-0) are
    reported. A markdown summary is written to $GITHUB_STEP_SUMMARY when set.
    """
    import os

    issues = validate_directory(find_data_dir(), against=against, every_match=every_match)
    errors = [i for i in issues if i.severity == ERROR]
    for i in issues:
        click.echo(f"{i.severity.upper():7s} {i.rule:15s} {i.file}: {i.match} -- {i.message}")
    scope = 'every match' if every_match else f"matches new or changed since {against}"
    click.echo(f"{len(errors)} error(s), {len(issues) - len(errors)} warning(s) in {scope}.")
    summary_file = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_file:
        with open(summary_file, 'a') as f:
            f.write("### Data validation\n" + summarise(issues))
    if not every_match and (errors or (strict and issues)):
        sys.exit(1)


@data.command()
@click.option('--season', default=None, help='Season to update (e.g., "2024-2025"). Defaults to current season.')
@click.option('--tournaments', '-t', multiple=True,
              type=click.Choice(list(LEAGUE_CONFIGS.keys()) + ['all'], case_sensitive=False),
              default=['urc'],
              help='Which tournaments to update')
@click.option('--dry-run', is_flag=True, help='Show what would be updated without saving')
def update(season, tournaments, dry_run):
    """Update rugby data from various sources."""
    explicit_season = season
    now = datetime.now()

    json_dir = find_data_dir()

    if explicit_season:
        click.echo(f"Updating data for season {explicit_season}")
    else:
        click.echo("Updating data for the current season (per-league)")
    if dry_run:
        click.echo("DRY RUN - No changes will be saved")
    click.echo()

    total_stats = {'new_matches': 0, 'updated_matches': 0, 'total_matches': 0, 'errors': [], 'warnings': []}

    if 'all' in tournaments:
        tournaments = list(LEAGUE_CONFIGS.keys())

    for tournament in tournaments:
        # Each league's season is computed independently - leagues starting
        # in different months (e.g. Japan League One in December vs European
        # leagues in August) must not share one global "current season".
        config = LEAGUE_CONFIGS[tournament]
        # Besides the current season, also refresh the previous one while it
        # still has finished matches with no result (see seasons_to_update).
        seasons = [explicit_season] if explicit_season else seasons_to_update(
            config, now, json_dir, config['filename_prefix'])
        for season in seasons:
            stats = update_league_data(tournament, season, json_dir, dry_run)
            for key in ['new_matches', 'updated_matches', 'total_matches']:
                total_stats[key] += stats.get(key, 0)
            total_stats['errors'].extend(stats.get('errors', []))
            total_stats['warnings'].extend(stats.get('warnings', []))

    click.echo()
    click.echo("=" * 50)
    click.echo("Summary:")
    click.echo(f"  New matches: {total_stats['new_matches']}")
    click.echo(f"  Updated matches: {total_stats['updated_matches']}")
    click.echo(f"  Total matches: {total_stats['total_matches']}")

    if total_stats['warnings']:
        click.echo(f"  Warnings: {len(total_stats['warnings'])}")
        for warning in total_stats['warnings'][:MAX_ERRORS_TO_DISPLAY]:
            click.echo(f"    - {warning}")
        if len(total_stats['warnings']) > MAX_ERRORS_TO_DISPLAY:
            click.echo(f"    ... and {len(total_stats['warnings']) - MAX_ERRORS_TO_DISPLAY} more")

    if total_stats['errors']:
        click.echo(f"  Errors: {len(total_stats['errors'])}")
        for error in total_stats['errors'][:MAX_ERRORS_TO_DISPLAY]:
            click.echo(f"    - {error}")
        if len(total_stats['errors']) > MAX_ERRORS_TO_DISPLAY:
            click.echo(f"    ... and {len(total_stats['errors']) - MAX_ERRORS_TO_DISPLAY} more")
        sys.exit(1)


@data.command(name='scrape-squads')
@click.option('--year', type=int, required=True, help='Tournament year (e.g., 2026)')
@click.option('--tournament', type=str, required=True,
              help='Tournament name (e.g., "Six Nations Championship", "Rugby World Cup")')
@click.option('--page-title', type=str, default=None,
              help='Custom Wikipedia page title (overrides year/tournament)')
@click.option('--output', '-o', type=str, default=None,
              help='Output file path (default: squads/{year}_{tournament}_squads.{format})')
@click.option('--format', 'output_format', type=click.Choice(['json', 'csv']),
              default='json', help='Output format (default: json)')
@click.option('--verbose', '-v', is_flag=True, help='Print verbose output')
def scrape_squads_cmd(year, tournament, page_title, output, output_format, verbose):
    """Scrape squad information from Wikipedia."""
    title = page_title or get_page_title(year, tournament)
    click.echo(f"Scraping squads from: {title}")

    squads = scrape_squads(year, tournament, page_title=page_title)

    if not squads:
        click.echo("No squads found.", err=True)
        sys.exit(1)

    click.echo(f"Found {len(squads)} teams:")
    for team_name, team_data in squads.items():
        coach_info = f" (Coach: {team_data['head_coach']})" if team_data.get('head_coach') else ""
        click.echo(f"  {team_name}: {team_data['squad_size']} players{coach_info}")

    if verbose:
        for team_name, team_data in list(squads.items())[:2]:
            click.echo(f"\n{team_name}:")
            for player in team_data['players'][:5]:
                cap_str = " (c)" if player.get('captain') else ""
                click.echo(f"  - {player['name']}{cap_str} - {player.get('position', '?')}")

    if not output:
        tournament_slug = tournament.replace(' ', '_').lower()
        output = f"squads/{year}_{tournament_slug}_squads.{output_format}"

    from ..scrapers.squads import save_squads
    save_squads(squads, output, output_format)
    click.echo(f"Saved to {output}")


@data.command()
@click.option('--season', '-s', default=None, help='Filter by season')
@click.option('--league', '-l', default=None, help='Filter by league')
def info(season, league):
    """Display data coverage statistics."""
    data_dir = find_data_dir()
    output = show_data_info(data_dir, league, season)
    click.echo(output)
