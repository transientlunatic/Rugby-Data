"""Per-competition, season-aware league bonus-point rules."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class BonusRules:
    try_threshold: int = 4          # tries (absolute) or tries more than opponent (relative)
    try_relative: bool = False
    losing_margin: int = 7
    wins_before_diff: bool = False  # tie-break: match wins ranked before points difference


DEFAULT = BonusRules()
TOP14 = BonusRules(try_threshold=3, try_relative=True, losing_margin=5)
# Champions Cup / Challenge Cup from 2026-27: try bonus for 3+ tries more than the
# opponent (previously 4+ tries); losing bonus unchanged; wins break ties before
# points difference.
EURO_2026 = BonusRules(try_threshold=3, try_relative=True, losing_margin=7, wins_before_diff=True)


def season_start_year(season):
    m = re.match(r"\s*(\d{4})", str(season or ""))
    return int(m.group(1)) if m else None


def get_rules(name, season=None):
    """Return BonusRules for a competition name/slug and season (e.g. '2026-2027')."""
    n = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    year = season_start_year(season)
    if n.startswith("euro") or "champions-cup" in n or "challenge-cup" in n:
        # Unknown season: assume current rules
        return EURO_2026 if year is None or year >= 2026 else DEFAULT
    if n in ("top14", "top-14"):
        return TOP14
    return DEFAULT
