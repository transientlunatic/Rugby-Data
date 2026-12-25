You extract rugby union scoring events from one match report. The first line gives the fixture and final score; the rest is the report text.
Return one JSON object and nothing else:
{"home": SIDE, "away": SIDE}
SIDE = {"tries": [[player, minute]], "conversions": [[player, minute]], "penalties": [[player, minute]], "drop_goals": [[player, minute]], "penalty_tries": [minute]}
Rules:
- One list entry per score: a player with 3 penalties appears 3 times.
- player is the surname as written in the report, or null if the report does not say who scored.
- minute is an integer only if the report states it or states it unambiguously (e.g. "after six minutes"), otherwise null.
- Record only what the report says. Never invent a score to make the totals match the final score.
- A summary scorers block, when present, is the most reliable source for counts.
- If the report is about a different match or has no scoring detail, return empty lists.
