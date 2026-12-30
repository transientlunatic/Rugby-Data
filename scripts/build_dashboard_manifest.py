"""List the per-season files in dashboard/data.

The dashboard is a static page, so it cannot list a directory. Without this
manifest it can only guess which competition/season files exist.

Usage: python scripts/build_dashboard_manifest.py [data_dir]
"""

import json
import sys
from pathlib import Path

# manifest key -> filename prefix
KINDS = {
    "table": "league_table_",
    "predicted": "season_predicted_standings_",
    "positions": "season_position_probs_",
    "playoff": "season_playoff_probs_",
    "heatmap": "team_heatmap_",
    "bracket": "knockout_bracket_",
}


def build(data_dir: Path) -> dict:
    return {
        kind: sorted(p.stem[len(prefix):] for p in data_dir.glob(f"{prefix}*.json"))
        for kind, prefix in KINDS.items()
    }


if __name__ == "__main__":
    data_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "dashboard/data")
    manifest = build(data_dir)
    (data_dir / "index.json").write_text(json.dumps(manifest, separators=(",", ":")) + "\n")
    print({kind: len(files) for kind, files in manifest.items()})
