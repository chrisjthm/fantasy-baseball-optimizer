# Fantasy Baseball Optimizer

Phase 1 MVP for local hitter-only lineup analysis and one-player replacement recommendations.

## What it does

- loads hitter projections from TSV or CSV
- supplements missing position eligibility from your roster file
- validates a manually defined starting lineup
- computes projected lineup totals with correctly weighted AVG
- ranks legal one-player swap recommendations with exact deltas

## Current Phase 1 assumptions

- the starting lineup is provided manually in YAML or JSON
- one-player swaps do not reshuffle the rest of the lineup
- the default candidate pool is projected hitters on your roster who are not already starting
- extra candidate files are supported if they include the same stat schema and position data

## Required hitter schema

Canonical internal fields:

- `name`
- `team`
- `eligible_positions`
- `PA`
- `AB`
- `H`
- `R`
- `2B`
- `3B`
- `HR`
- `RBI`
- `SB`
- `BB`
- `AVG`

Accepted aliases include:

- `name`: `Name`, `Player`, `player name`
- `team`: `Team`, `MLB Team`
- `eligible_positions`: `Positions`, `Eligible Positions`, `Position`
- stats: exact category names plus common lowercase variants

`AVG` is always recomputed from `H / AB` during lineup aggregation. If a file contains `AVG` but not both `H` and `AB`, the loader rejects it.

## Run

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --hitters hitter_projections_thebatx.tsv \
  --roster current_team.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --top-n 10
```

To include extra external candidates:

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --hitters hitter_projections_thebatx.tsv \
  --roster current_team.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --candidate-file my_extra_candidates.tsv
```

To export recommendations:

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --hitters hitter_projections_thebatx.tsv \
  --roster current_team.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --export-csv output/recommendations.csv
```

## Test

```bash
PYTHONPATH=src pytest -q
```

## Yahoo Eligibility Export

If you capture Yahoo Fantasy player XML from the browser or can hit the league players XML endpoint directly, convert it into a roster-style TSV with:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --xml yahoo_players.xml \
  --output yahoo_position_eligibility.tsv
```

Or fetch directly from the API endpoint:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --url "https://pub-api-ro.fantasysports.yahoo.com/fantasy/v2/leagues;league_keys=469.l.1225/players;show_hd_images=1;images_width=96;images_height=96;out=ranks;ranks=season,last7days,projected_week;ranks_by_position=season" \
  --header "Cookie: <your browser cookie here>" \
  --output yahoo_position_eligibility.tsv
```

If your local Python install throws a certificate verification error, retry with:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --url "https://pub-api-ro.fantasysports.yahoo.com/fantasy/v2/leagues;league_keys=469.l.1225/players;show_hd_images=1;images_width=96;images_height=96;out=ranks;ranks=season,last7days,projected_week;ranks_by_position=season" \
  --header "Cookie: <your browser cookie here>" \
  --insecure \
  --output yahoo_position_eligibility.tsv
```

The output TSV includes `Player` and `Positions`, so it can be passed to the optimizer anywhere a roster-style position file is accepted.

If Yahoo returns `401 Unauthorized`, export the working browser request from DevTools with `Copy as cURL`, save it to a text file, and run:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --curl-file yahoo_request.curl \
  --insecure \
  --output yahoo_position_eligibility.tsv
```

The script will extract the URL and headers from that cURL command automatically.
