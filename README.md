# Fantasy Baseball Optimizer

Local hitter-first fantasy baseball optimizer with Phase 2 features:

- legal lineup reshuffling
- one-player and two-player upgrade search
- multiple objective modes
- candidate filtering
- optional best-lineup-from-roster search
- CSV and markdown exports

## Data contract

The optimizer expects hitter projections with:

- `Name`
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

Position eligibility can come from:

- a projection file with `Positions`
- or a separate TSV/CSV with `Player` and `Positions`, such as `yahoo_position_eligibility.tsv`

`AVG` is recomputed from `H / AB` during aggregation.

## Common run

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --hitters hitter_projections_thebatx.tsv \
  --roster yahoo_position_eligibility.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --current-team current_team.tsv \
  --candidates config/candidates.yaml \
  --auto-best-lineup \
  --top-n 10 \
  --two-player-limit 30
```

To exclude already taken hitters from recommendations:

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --hitters hitter_projections_thebatx.tsv \
  --roster yahoo_position_eligibility.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --current-team current_team.tsv \
  --taken-hitters all_taken_hitters.tsv \
  --player-pool available \
  --top-n 10
```

## Objective modes

Configured in the weights YAML with `mode:`:

- `raw_gain`: maximize weighted normalized gains
- `need_based`: emphasize your weaker categories
- `balance`: prefer gains without overconcentrating in one area
- `target_shape`: move toward explicit category targets

Examples:

- [objective.yaml](/Users/christopherjmonsen/dev/fbb-2026/config/objective.yaml)
- [objective_need_based.yaml](/Users/christopherjmonsen/dev/fbb-2026/config/objective_need_based.yaml)
- [objective_balance.yaml](/Users/christopherjmonsen/dev/fbb-2026/config/objective_balance.yaml)

## Understanding score

The recommendation `Score` is not a fantasy standings point total or a dollar value. It is an internal ranking number used to compare lineup changes within the same run.

How it is calculated:

- For `raw_gain`, each category change is normalized by that category's standard deviation across the projected player pool.
- The normalized changes are then multiplied by your configured category weights and summed.
- `need_based` uses the same idea, but gives more credit to improvements in categories where your current lineup is weaker versus the player-pool baseline.
- `balance` starts from `need_based` and applies a small penalty to overly lopsided category profiles.
- `target_shape` is different: scores are usually negative, and values closer to `0` are better because they mean the lineup is closer to your configured targets.

What that means in practice:

- A score of `+1.0` is roughly "one weighted standard deviation of improvement" spread across your categories.
- A score of `+2.0` is a meaningful upgrade.
- A score of `+3.0` or more is usually a strong signal that the move is materially better than your baseline lineup.

Practical interpretation bands for `raw_gain`, `need_based`, and `balance`:

- `<= 0.0`: not an upgrade under the current objective
- `0.0` to `0.5`: very small edge, often noise-level unless the move also fits a roster need
- `0.5` to `1.5`: modest but real upgrade
- `1.5` to `3.0`: strong upgrade candidate
- `3.0+`: major upgrade under the current settings

Important caveats:

- Scores are most useful for comparing recommendations from the same run, with the same projections, player pool, and weights.
- Scores are not reliably comparable across different objective modes.
- Scores can move a lot when you change category weights, candidate pool, or whether taken players are filtered out.
- A recommendation with a slightly lower score may still be preferable if its category deltas fit your strategy better.

## Candidate filters

Candidate pool controls live in [candidates.yaml](/Users/christopherjmonsen/dev/fbb-2026/config/candidates.yaml):

- `source`: `all`, `bench`, or `free_agents`
- `min_pa`
- `positions`
- `allow`
- `block`
- `limit`

If `--current-team` is provided, `source: all` excludes your rostered players and searches non-rostered hitters by default.
If `--player-pool available` is provided, the CLI also excludes any hitter found in `--taken-hitters`.

## Exports

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --hitters hitter_projections_thebatx.tsv \
  --roster yahoo_position_eligibility.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective_need_based.yaml \
  --current-team current_team.tsv \
  --candidates config/candidates.yaml \
  --export-csv output/recommendations.csv \
  --export-markdown output/report.md
```

This writes:

- `output/recommendations.csv` for one-player results
- `output/recommendations.two_player.csv` for two-player results
- `output/report.md` for a full markdown report

## Yahoo position eligibility conversion

If you have a saved Yahoo XML response:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --xml yahoo_players.xml \
  --output yahoo_position_eligibility.tsv
```

If the working request only exists in DevTools, use `Copy as cURL`:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --curl-file yahoo_request.curl \
  --insecure \
  --output yahoo_position_eligibility.tsv
```

## Dev tasks

```bash
make test
make run
make run-phase2
```
