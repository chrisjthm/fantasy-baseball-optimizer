# Fantasy Baseball Lineup Optimizer — Python Implementation Spec

## Purpose

Build a local Python program that can be rerun against updated fantasy baseball data exports to evaluate a team’s projected category totals, diagnose categorical and positional strengths / weaknesses, and recommend mathematically beneficial player replacements under configurable optimization models.

The program should begin with a hitter-focused MVP and evolve into a more configurable, trustworthy, and user-friendly tool.

---

## Goals

### Primary goals
- Load local projection and roster data from TSV/CSV files.
- Represent league lineup rules and player position eligibility.
- Calculate projected totals for a user-defined starting lineup.
- Recommend improved legal lineups using one-player and later two-player swap models.
- Make the optimization objective configurable so different strategic preferences can be tested.
- Keep the tool fully local and rerunnable.

### Non-goals for initial versions
- Direct Yahoo API integration.
- Live web scraping.
- Dynasty / keeper valuation.
- Injury modeling.
- Auction value generation.
- Prospect forecasting.
- Full UI beyond lightweight optional tooling.

---

## Core product principles

- **Deterministic**: same inputs and config should produce the same outputs.
- **Transparent**: outputs should show exact before/after category deltas.
- **Modular**: lineup logic, data loading, aggregation, and optimization should be independently testable.
- **Config-driven**: lineup slots, categories, and optimization parameters should not be hardcoded where avoidable.
- **Incremental**: each phase should deliver a usable program, not just scaffolding.

---

## Example use cases

1. Load current roster and hitter projections, then print projected starting lineup totals.
2. Given a current lineup, identify the top 10 one-player hitter swaps that improve weak categories.
3. Compare one-player vs two-player optimization outputs.
4. Restrict candidate pool to watchlist players only.
5. Re-run the same analysis next week after replacing the projection file.
6. Change the objective weights to value HR/RBI more heavily than SB.

---

## Inputs

### Required initial inputs
- `current_team.tsv` or equivalent roster file
- `hitter_projections.tsv`
- user-supplied starting lineup mapping
- user-supplied lineup slot definitions

### Likely later inputs
- `pitcher_projections.tsv`
- `watch_list_hitters.tsv`
- `watch_list_pitchers.tsv`
- `league_settings.tsv`
- optional exclusions / locks list

---

## Core domain concepts

### Player
Represents one row of projection or roster data.

Suggested fields:
- name
- mlb_team
- eligible_positions
- projected stats
- playing time indicator (PA for hitters, later IP for pitchers)
- roster source tag (`rostered`, `watchlist`, `free_agent_candidate`, etc.)

### Lineup slot
Represents a required starting position.

Examples:
- `C`
- `1B`
- `2B`
- `3B`
- `SS`
- `LF`
- `CF`
- `RF`
- `UTIL`

### Legal lineup
A lineup where each slot is filled by exactly one eligible player and no player is used twice.

### Candidate pool
The set of players eligible to be considered as additions or replacements.

### Objective function
A scoring function that measures how desirable a resulting lineup is.

---

## Suggested repository layout

```text
fantasy-baseball-optimizer/
  README.md
  pyproject.toml
  requirements.txt
  data/
    sample/
  config/
    lineup.yaml
    categories.yaml
    objective.yaml
  src/
    fantasy_optimizer/
      __init__.py
      models.py
      load_data.py
      normalize.py
      eligibility.py
      lineup.py
      aggregate.py
      objective.py
      optimize.py
      report.py
      cli.py
  tests/
    test_eligibility.py
    test_lineup.py
    test_aggregate.py
    test_objective.py
    test_optimize.py
```

---

## Technology choices

### Recommended stack
- Python 3.11+
- `pandas` for data ingestion / manipulation
- `pydantic` or `dataclasses` for internal models
- `pyyaml` for config loading
- `typer` or `argparse` for CLI
- `pytest` for tests

### Optional later additions
- `rich` for prettier console output
- `streamlit` for lightweight local UI
- `pulp` or `ortools` if optimization logic eventually needs a solver

---

# Phase 1 — Basic Version / MVP

## Phase 1 goal

Produce a local hitter-only command-line tool that:
- loads a hitter projection file and roster file,
- accepts a user-defined legal starting lineup,
- computes projected lineup totals,
- evaluates one-player replacement scenarios,
- outputs ranked recommendations with exact before/after deltas.

This phase should be useful immediately, even if some assumptions are still manual.

---

## Phase 1 scope

### Included
- Hitter-only analysis
- Manually defined starting lineup
- One-player replacement model
- Legal lineup validation
- Summed category totals
- Simple configurable category weights
- Console and/or markdown table output

### Excluded
- Pitchers
- Two-player optimization
- Automatic best-lineup construction from full roster
- Sophisticated balance metrics
- UI

---

## Phase 1 implementation tasks

### 1. Define the data contract
Create a documented required schema for hitter projections.

Required columns should include at least:
- player name
- eligible positions
- R
- 2B
- 3B
- HR
- RBI
- SB
- BB
- AVG
- PA if available

Tasks:
- Define canonical internal field names.
- Document accepted aliases from raw TSV exports.
- Decide how position eligibility is encoded and parsed.

### 2. Build data loading layer
Implement file readers for TSV and CSV.

Tasks:
- Read files into pandas DataFrames.
- Normalize column names.
- Strip whitespace and standardize player names.
- Parse eligible positions into a Python list/set.
- Validate required columns and raise readable errors.

### 3. Build lineup input format
Choose a simple format for the current starting lineup.

Recommended MVP approach:
- YAML or JSON mapping of slot -> player name

Example:
```yaml
C: Ivan Herrera
1B: Vladimir Guerrero Jr.
2B: Marcus Semien
3B: Jazz Chisholm Jr.
SS: Mookie Betts
LF: Steven Kwan
CF: Chandler Simpson
RF: Andy Pages
UTIL: Bryce Harper
```

Tasks:
- Load lineup config.
- Verify every named player exists in projection data.
- Verify the lineup is legal according to position eligibility.

### 4. Build eligibility logic
Implement functions to answer:
- Is player X eligible for slot Y?
- Is lineup L legal?

Tasks:
- Support exact positions like LF/CF/RF.
- Support `UTIL` as “any hitter”.
- Prevent duplicate usage of the same player.
- Return actionable validation errors.

### 5. Build aggregation layer
Aggregate projected totals for a legal lineup.

Tasks:
- Sum counting stats directly.
- Handle AVG explicitly.
- Decide MVP AVG handling method:
  - if H/AB available, compute weighted AVG correctly, or
  - if not, document approximate approach and required assumptions.

Preferred approach:
- require enough hitting volume columns to compute weighted AVG accurately.

### 6. Build baseline reporting
Print or save:
- current lineup
- projected totals by category
- per-player contribution table

Tasks:
- Implement a readable tabular report.
- Include before-analysis summary of strongest and weakest categories by raw totals.

### 7. Build one-player optimization engine
Given a candidate pool, evaluate all legal one-player replacements.

Tasks:
- Define candidate set rules:
  - all projected hitters,
  - watchlist only,
  - or user-provided subset.
- For each candidate:
  - identify which current slot(s) the player can fill,
  - create resulting legal lineup(s),
  - compute new totals,
  - compute category deltas,
  - score the new lineup.
- Rank recommendations by score.

### 8. Build simple objective scoring
Implement a basic weighted sum model.

Example:
- normalize category deltas
- multiply by user-defined category weights
- sum to produce recommendation score

Tasks:
- Support user config like:
```yaml
weights:
  R: 1.0
  2B: 1.0
  3B: 1.0
  HR: 1.2
  RBI: 1.2
  SB: 0.8
  BB: 1.0
  AVG: 1.0
```
- Decide how AVG delta is normalized against counting stats.

### 9. Build CLI entry point
Provide a runnable command.

Example:
```bash
python -m fantasy_optimizer.cli \
  --hitters data/hitters.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml
```

Tasks:
- Add command-line args.
- Print summary output.
- Optionally export recommendations to CSV.

### 10. Add minimum test coverage
Tasks:
- Test position eligibility.
- Test legal lineup validation.
- Test aggregation on a known lineup.
- Test one-player swap logic with a tiny toy dataset.

---

## Phase 1 deliverables
- Working local CLI
- Readable README with run instructions
- Example config files
- One-player hitter optimization output
- Basic tests

---

## Phase 1 success criteria
- User can swap projection files and rerun analysis without changing code.
- Program rejects illegal lineups clearly.
- Program returns ranked legal one-player recommendations with exact category deltas.
- Output is trustworthy enough for weekly usage.

---

# Phase 2 — Good Version

## Phase 2 goal

Upgrade the MVP into a more robust analysis tool with richer optimization, configurable strategies, and better lineup intelligence.

This phase should feel like a genuinely reusable personal tool rather than a prototype.

---

## Phase 2 scope

### Included
- Two-player hitter optimization
- Better objective models
- Internal lineup reshuffling
- Candidate filtering rules
- Better reporting
- Stronger tests
- More reliable AVG handling
- Optional automatic best-lineup search from roster

### Still excluded
- Full pitcher integration if trying to keep scope contained
- Dynasty valuation
- Live sync integrations

---

## Phase 2 implementation tasks

### 1. Add internal lineup reshuffling
When a candidate is added, the best legal arrangement may require moving incumbents across slots.

Example:
- add an RF-eligible player,
- move current RF to CF,
- bench current CF.

Tasks:
- Represent lineup assignment as a search problem.
- For a given player pool, enumerate or solve for the best legal slot assignment.
- Ensure one-player and two-player models both use this logic.

### 2. Add two-player optimization
Evaluate combinations of two additions/replacements.

Tasks:
- Generate candidate pairs efficiently.
- Avoid combinatorial explosion with filters such as:
  - minimum PA
  - top-N candidate subset
  - position-relevant filtering
- Compute resulting lineups and scores.
- Rank top two-player changes.

### 3. Improve objective function design
Support multiple optimization modes.

Recommended modes:
- `raw_gain`: maximize weighted category improvement
- `need_based`: emphasize weakest current categories
- `balance`: reward improvement while penalizing category overconcentration
- `target_shape`: optimize toward a user-defined target category profile

Tasks:
- Implement pluggable objective functions.
- Normalize categories more carefully.
- Allow baseline-relative scoring such as z-scores or percentile-style normalization.

### 4. Add candidate pool controls
Tasks:
- Exclude already-rostered players by default.
- Allow inclusion of bench players only, watchlist only, or all hitters.
- Add allow/block lists.
- Add PA threshold filter.
- Add positional filter to narrow candidate search.

### 5. Add automatic best-lineup mode
Instead of only evaluating a user-provided lineup, optionally compute the best lineup from current roster.

Tasks:
- Given roster + slot definitions + objective, choose the best legal lineup.
- Compare user’s manual lineup to program-selected optimal lineup.

### 6. Improve reporting layer
Output should become easier to interpret and save.

Tasks:
- Export markdown and CSV reports.
- Include sections for:
  - baseline totals
  - strongest / weakest categories
  - best one-player upgrades
  - best two-player upgrades
  - positional bottlenecks
- Add per-recommendation legal lineup after the move.
- Add “who gets benched” explicitly.

### 7. Strengthen data normalization
Tasks:
- Add more robust name matching.
- Support alias mapping file for difficult player-name inconsistencies.
- Add position normalization rules for Yahoo-style exports.

### 8. Strengthen testing
Tasks:
- Add tests for internal reshuffling.
- Add tests for objective modes.
- Add snapshot tests for expected recommendation output on sample data.

### 9. Improve developer ergonomics
Tasks:
- Add logging.
- Add linting / formatting with `ruff` and `black`.
- Add Makefile or simple task runner commands.

---

## Phase 2 deliverables
- Reliable one-player and two-player hitter optimizer
- Legal-lineup reshuffling support
- Multiple objective modes
- CSV/markdown report generation
- Better config model
- Stronger tests and docs

---

## Phase 2 success criteria
- Recommendations feel strategically smarter, not just mathematically louder.
- Legal lineup construction works correctly for multi-position and OF-slot constraints.
- Tool is fast enough to run comfortably on large hitter pools.
- User can compare multiple strategy profiles by changing config only.

---

# Phase 3 — Polished Version

## Phase 3 goal

Turn the tool into a polished local analysis system that is comfortable to use repeatedly over a season and flexible enough to support richer fantasy workflows.

This phase is about refinement, usability, and expansion.

---

## Phase 3 scope

### Included
- Pitcher support
- Combined hitter + pitcher reporting
- Better UX
- More advanced optimization controls
- Optional lightweight UI
- Better artifact generation / exports

### Optional stretch features
- Dynasty overlays
- historical run comparisons
- saved scenarios
- transaction journaling

---

## Phase 3 implementation tasks

### 1. Add pitcher analysis
Support projected pitching totals and pitcher replacement optimization.

Required pitching categories for this league example:
- W
- SV
- HLD
- K
- ERA
- WHIP
- QS

Tasks:
- Define pitcher projection schema.
- Aggregate counting stats.
- Compute ERA and WHIP correctly from volume stats.
- Support RP vs SP eligibility if relevant.
- Add pitcher-only optimization mode.

### 2. Add combined team analysis
Tasks:
- Produce full team strength/weakness report across both hitters and pitchers.
- Allow hitter-only, pitcher-only, or combined optimization runs.
- Keep objectives separated where helpful.

### 3. Add scenario management
Tasks:
- Save named analysis scenarios.
- Support alternate lineups and alternate weight sets.
- Allow quick reruns such as:
  - “one-player hitter model”
  - “two-player hitter model”
  - “pitcher holds-focused model”

### 4. Add richer reporting and visualization
Tasks:
- Add category radar / bar charts.
- Add before/after comparison visuals.
- Add markdown report templates suitable for archival or sharing.

### 5. Add optional local UI
Recommended option: `streamlit`

Possible UI features:
- upload files
- edit lineup slots
- select candidate pool
- choose objective mode
- run one-player / two-player optimization
- download CSV / markdown report

### 6. Add solver-backed optimization if needed
If brute force becomes too slow or feature requirements become more complex, consider formal optimization.

Possible cases:
- larger N-player swap models
- full roster construction
- simultaneous hitter + pitcher optimization under roster limits

Tasks:
- Evaluate whether `pulp` or `ortools` meaningfully simplifies the search.
- Keep the brute force path if it remains sufficient.

### 7. Add quality-of-life features
Tasks:
- configurable exclusions for injured players
- lock players in current lineup
- compare current lineup to projected optimal lineup
- emit “top add by position” summaries
- add “why this player” rationale templates from raw deltas

### 8. Add packaging and documentation polish
Tasks:
- polished README with examples
- sample datasets
- changelog
- reproducible environment setup
- optional packaged CLI entry point

---

## Phase 3 deliverables
- Full local fantasy optimizer supporting hitters and pitchers
- polished CLI and optional UI
- scenario-based reruns
- strong reporting output
- expanded tests and documentation

---

## Phase 3 success criteria
- Tool is pleasant enough to use weekly without friction.
- New projection files can be dropped in and rerun in minutes.
- Output is transparent, explainable, and easy to compare over time.
- Feature set supports most real fantasy decision workflows without manual spreadsheet work.

---

# Cross-phase implementation notes

## AVG / ratio stat handling
This is one of the most important correctness risks.

### Hitters
Do not average player AVG values naïvely.
Preferred solutions:
- use H and AB if available, or
- derive weighted AVG using sufficient underlying projection columns.

### Pitchers
Do not average ERA/WHIP naïvely.
Preferred solutions:
- use ER, IP, hits allowed, walks allowed, or equivalent volume stats.

---

## Position eligibility handling
This is the most important logic risk.

Implementation guidance:
- keep a clear single source of truth for slot rules
- make utility functions small and testable
- write explicit tests for players eligible at multiple OF spots
- handle `UTIL` separately from positional slots

---

## Optimization strategy guidance
Start simple and only add complexity when it improves decisions.

Suggested order:
1. weighted raw gain
2. need-based weighting
3. balance-aware penalties
4. target profile optimization

---

## Performance guidance
For likely personal usage volumes, brute force is acceptable for early phases.

Suggested safeguards:
- filter low-PA candidates early
- cap candidate pool for two-player models when needed
- memoize lineup aggregation where useful
- profile before introducing solver complexity

---

## Suggested config files

### `lineup.yaml`
Defines lineup slots and current starters.

### `categories.yaml`
Defines active scoring categories and stat field mappings.

### `objective.yaml`
Defines optimization mode and weights.

### `candidates.yaml` (optional)
Defines candidate pool filters, exclusions, and locks.

---

# Open design questions

These should be resolved early, ideally before Phase 1 coding is far along.

1. What exact columns are available in the chosen projection files?
2. How will player name mismatches be handled?
3. Should the tool optimize against all projected players, watchlist only, or a curated candidate pool by default?
4. What is the preferred default objective function?
5. Should bench players automatically count as valid candidate replacements?
6. How should AVG be handled if raw AB/H data is unavailable?
7. Is automatic best-lineup generation required in Phase 1 or deferred to Phase 2?

---

# Recommended implementation order

## Week 1 / initial build
- finalize schema assumptions
- build loader
- build lineup validation
- build aggregator
- build CLI
- build one-player optimizer

## Week 2 / refinement
- improve config
- improve reporting
- add tests
- validate outputs on real data

## Next iteration
- add reshuffling
- add two-player model
- add better objective modes

---

# Definition of done by phase

## Phase 1 done
A local command can be run against current files and produce trusted one-player hitter recommendations.

## Phase 2 done
The tool supports legal reshuffling, two-player models, and configurable strategy modes with clean reports.

## Phase 3 done
The tool supports hitters and pitchers, scenario reruns, and polished local usage through CLI and optionally a lightweight UI.

---

## Final recommendation

Implement this as a **local Python CLI first**, with careful attention to:
- position eligibility,
- correct rate-stat aggregation,
- and configurable objective scoring.

That path minimizes build complexity while maximizing transparency, trust, and rerunnability.

