# Fantasy Baseball Optimizer

Fantasy Baseball Optimizer is a local-first tool for refreshing Yahoo and FanGraphs data, maintaining a legal fantasy roster configuration, and ranking hitter, pitcher, or combined roster moves.

The project now supports three ways to use it:

- macOS desktop launcher: the most user-friendly path on Mac
- Streamlit UI: the main cross-platform interface
- CLI and helper scripts: useful for automation, debugging, and advanced workflows

## What it can do

- refresh Yahoo-derived eligibility, taken-player, and team lineup data using a dedicated browser profile
- refresh FanGraphs hitter and pitcher projections with Playwright
- model hitter-only, pitcher-only, or combined roster analysis
- evaluate one-player and optional two-player upgrades
- respect legal lineup construction and optionally rebuild the best lineup from your current roster
- support multiple objective modes and candidate filtering
- export ranked recommendations to CSV and richer reports to Markdown

## Recommended workflow

The intended happy path is:

1. Install the project and Playwright Chromium.
2. Launch the desktop app or Streamlit UI.
3. Bootstrap a dedicated Yahoo browser profile once.
4. Refresh Yahoo prerequisite files and FanGraphs projections.
5. Review or edit the generated lineup and objective config.
6. Run hitter, pitcher, or combined analysis from the UI.

## Requirements

- Python 3.11+
- macOS for the desktop launcher
- a Chromium-family browser for Yahoo login/bootstrap

Install dependencies:

```bash
python3 -m pip install -e .
python3 -m playwright install chromium
```

## Primary path: desktop app

The desktop launcher is the easiest way to use the project on macOS.

Start it for local development:

```bash
make desktop
```

What it does:

- creates a runtime home in `~/Library/Application Support/Fantasy Baseball Optimizer`
- seeds default local config files on first run
- starts the Streamlit UI from that runtime directory
- opens the UI in your browser automatically
- keeps the managed local server tied to the launcher lifecycle

First-run behavior:

- if Playwright Chromium is missing, the launcher prompts to install it
- after the first setup, normal use is essentially one click

To build a `.app` bundle locally:

```bash
make desktop-build
```

That writes:

- `dist/Fantasy Baseball Optimizer.app`

## Primary path: Streamlit UI

If you are not using the macOS launcher, the Streamlit UI is the main interface.

Start it directly:

```bash
PYTHONPATH=src streamlit run app.py
```

The UI is organized around the weekly workflow:

- bootstrap or re-open the dedicated Yahoo browser profile
- refresh Yahoo prerequisite files
- refresh FanGraphs projection files
- review and edit lineup and objective YAML
- run hitters, pitchers, or combined analysis
- view results inline and export reports

## Setup and initialization

### 1. Use a dedicated Yahoo browser profile

Yahoo refresh is designed around a dedicated Chromium-family profile for this app. Do not point it at your everyday browser profile.

Why:

- profile locking makes shared live profiles unreliable for automation
- keeping a dedicated profile makes the workflow more repeatable
- it isolates Yahoo session state for this tool

The browser config lives in `config/yahoo_browser.yaml` when running from the repo, or in the seeded runtime config when using the desktop app.

### 2. Bootstrap Yahoo login once

The preferred way is through the UI. If you need the script directly:

```bash
PYTHONPATH=src python3 scripts/bootstrap_yahoo_profile.py \
  --config config/yahoo_browser.yaml
```

This opens the dedicated browser profile so you can log into Yahoo manually once.

### 3. Refresh Yahoo prerequisite files

Again, the UI is the recommended path. Script equivalent:

```bash
PYTHONPATH=src python3 scripts/refresh_yahoo_data.py \
  --config config/yahoo_browser.yaml
```

This can refresh:

- `yahoo_position_eligibility.tsv`
- `all_taken_batters.tsv`
- `all_taken_pitchers.tsv`
- `league_settings.tsv`
- `config/current_lineup.yaml` when `team_name` is configured

### 4. Refresh FanGraphs projections

Use the UI when possible. Script equivalent:

```bash
PYTHONPATH=src python3 scripts/refresh_fangraphs_projections.py \
  --headless
```

This refreshes:

- `hitter_projections_thebatx.tsv`
- `pitcher_projections_atc.tsv`

## Key local files

The exact paths may live in the repo or in the desktop runtime directory, but the main files are:

- `config/yahoo_browser.yaml`: Yahoo/browser bootstrap settings
- `config/current_lineup.yaml`: current roster layout and bench
- `config/objective.yaml`: category weights and scoring mode
- `config/candidates.yaml`: optional hitter candidate filters
- `yahoo_position_eligibility.tsv`: Yahoo eligibility export
- `all_taken_batters.tsv`: Yahoo taken hitters export
- `all_taken_pitchers.tsv`: Yahoo taken pitchers export
- `league_settings.tsv`: Yahoo league settings used for lineup generation
- `hitter_projections_thebatx.tsv`: hitter projections
- `pitcher_projections_atc.tsv`: pitcher projections
- `output/`: exported reports and recommendation files

## Objective modes

Objective mode is configured in the weights YAML.

- `raw_gain`: maximize weighted normalized gains
- `need_based`: emphasize categories where your current lineup is weaker
- `balance`: prefer gains without overconcentrating in one area
- `target_shape`: move toward explicit category targets

Examples:

- `config/objective.yaml`
- `config/objective_need_based.yaml`
- `config/objective_balance.yaml`

## Candidate filters

Candidate filtering is optional and configured in `config/candidates.yaml`.

Supported fields:

- `source`: `all`, `bench`, or `free_agents`
- `min_pa`
- `positions`
- `allow`
- `block`
- `limit`

Behavior notes:

- if `--current-team` is provided, `source: all` excludes your rostered hitters by default
- if `--player-pool available` is used, hitters from `--taken-hitters` and pitchers from `--taken-pitchers` are excluded

## CLI reference

The CLI is fully supported, but it is documented here as a secondary interface rather than the recommended one.

General form:

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli [options]
```

### Analysis modes

- `--analysis-mode hitters`: hitter analysis only
- `--analysis-mode pitchers`: pitcher analysis only
- `--analysis-mode combined`: hitter and pitcher analysis in one run

Default is `hitters`.

### Core hitter inputs

- `--hitters`: hitter projection TSV/CSV
- `--roster`: hitter eligibility TSV/CSV used to supplement projections
- `--lineup`: hitter lineup YAML or JSON
- `--weights`: hitter objective YAML

Required for hitter or combined analysis.

### Core pitcher inputs

- `--pitchers`: pitcher projection TSV/CSV
- `--pitcher-roster`: pitcher eligibility TSV/CSV used to supplement projections
- `--pitcher-lineup`: pitcher lineup YAML or JSON
- `--pitcher-weights`: pitcher objective YAML

Required for pitcher or combined analysis.

### Optional roster and availability inputs

- `--current-team`: names of your currently rostered hitters
- `--current-pitching-team`: names of your currently rostered pitchers
- `--taken-hitters`: taken-hitter TSV/CSV used to exclude unavailable hitters
- `--taken-pitchers`: taken-pitcher TSV/CSV used to exclude unavailable pitchers
- `--player-pool {all,available}`: search all candidates or only available ones
- `--available-only`: deprecated alias for `--player-pool available`

### Optional config inputs

- `--aliases`: YAML mapping alternate names to canonical names
- `--candidates`: YAML candidate-filter config
- `--candidate-file`: extra hitter candidate projection file, repeatable

### Recommendation controls

- `--top-n`: number of recommendations to print
- `--include-two-player`: enable slower two-player replacement search
- `--two-player-limit`: candidate cap for two-player search
- `--auto-best-lineup`: also compute the best legal lineup from your current roster

### Pitcher candidate pruning

- `--pitcher-sp-limit`: cap SP candidates while preserving file order
- `--pitcher-rp-limit`: cap RP candidates while preserving file order
- `--pitcher-drop-sp-limit`: cap droppable SPs
- `--pitcher-drop-rp-limit`: cap droppable RPs

### Output and logging

- `--export-csv`: CSV export path prefix for recommendations
- `--export-markdown`: Markdown report output path
- `--log-level`: Python logging level such as `INFO`

## CLI examples

### Hitter analysis

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --analysis-mode hitters \
  --hitters hitter_projections_thebatx.tsv \
  --roster yahoo_position_eligibility.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --current-team current_team.tsv \
  --taken-hitters all_taken_batters.tsv \
  --player-pool available \
  --candidates config/candidates.yaml \
  --auto-best-lineup \
  --top-n 10
```

### Pitcher analysis

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --analysis-mode pitchers \
  --pitchers pitcher_projections_atc.tsv \
  --pitcher-roster yahoo_position_eligibility.tsv \
  --pitcher-lineup config/current_lineup.yaml \
  --pitcher-weights config/objective.yaml \
  --current-pitching-team current_team.tsv \
  --taken-pitchers all_taken_pitchers.tsv \
  --player-pool available \
  --top-n 10
```

### Combined analysis

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --analysis-mode combined \
  --hitters hitter_projections_thebatx.tsv \
  --roster yahoo_position_eligibility.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective.yaml \
  --pitchers pitcher_projections_atc.tsv \
  --pitcher-roster yahoo_position_eligibility.tsv \
  --pitcher-lineup config/current_lineup.yaml \
  --pitcher-weights config/objective.yaml \
  --taken-hitters all_taken_batters.tsv \
  --taken-pitchers all_taken_pitchers.tsv \
  --player-pool available \
  --export-markdown output/combined_report.md
```

### Export recommendations

```bash
PYTHONPATH=src python3 -m fantasy_optimizer.cli \
  --analysis-mode hitters \
  --hitters hitter_projections_thebatx.tsv \
  --roster yahoo_position_eligibility.tsv \
  --lineup config/current_lineup.yaml \
  --weights config/objective_need_based.yaml \
  --current-team current_team.tsv \
  --candidates config/candidates.yaml \
  --export-csv output/recommendations.csv \
  --export-markdown output/report.md
```

If `--include-two-player` is enabled, additional two-player CSV files are also written.

## Helper scripts

These scripts power the UI workflow and are also available directly.

### Bootstrap Yahoo profile

```bash
PYTHONPATH=src python3 scripts/bootstrap_yahoo_profile.py \
  --config config/yahoo_browser.yaml
```

Important flags:

- `--config`
- `--browser-family`
- `--browser-channel`
- `--user-data-dir`
- `--profile-directory`
- `--league-id`
- `--headless`

### Refresh Yahoo data

```bash
PYTHONPATH=src python3 scripts/refresh_yahoo_data.py \
  --config config/yahoo_browser.yaml
```

Important flags:

- `--config`
- `--browser-family`
- `--browser-channel`
- `--user-data-dir`
- `--profile-directory`
- `--league-id`
- `--league-key`
- `--team-name`
- `--page-size`
- `--max-pages`
- `--headless`
- `--eligibility-output`
- `--taken-batters-output`
- `--taken-pitchers-output`
- `--lineup-output`
- `--league-settings`
- `--objective`
- `--hitters`
- `--pitchers`
- `--aliases`

### Refresh FanGraphs projections

```bash
PYTHONPATH=src python3 scripts/refresh_fangraphs_projections.py \
  --headless
```

Important flags:

- `--browser-family`
- `--browser-channel`
- `--headless`
- `--timeout-ms`
- `--settle-ms`
- `--max-pages`
- `--hitter-url`
- `--pitcher-url`
- `--hitter-output`
- `--pitcher-output`

### Populate current lineup from a Yahoo team name

```bash
PYTHONPATH=src python3 scripts/populate_current_lineup_from_team.py \
  --team-name "My Team Name" \
  --league-settings league_settings.tsv \
  --weights-config config/objective.yaml \
  --hitters hitter_projections_thebatx.tsv \
  --pitchers pitcher_projections_atc.tsv \
  --taken-batters all_taken_batters.tsv \
  --taken-pitchers all_taken_pitchers.tsv
```

Important flags:

- `--team-name`
- `--lineup-config`
- `--league-settings`
- `--weights-config`
- `--hitters`
- `--pitchers`
- `--taken-batters`
- `--taken-pitchers`
- `--aliases`
- `--output`

### Legacy Yahoo eligibility conversion

If you have a saved Yahoo XML response:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --xml yahoo_players.xml \
  --output yahoo_position_eligibility.tsv
```

If you only have a DevTools request:

```bash
PYTHONPATH=src python3 scripts/yahoo_position_eligibility_to_tsv.py \
  --curl-file yahoo_request.curl \
  --insecure \
  --output yahoo_position_eligibility.tsv
```

## Input data contract

### Hitter projections

Expected columns:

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

Notes:

- `AVG` is recomputed from `H / AB`
- position eligibility can come from the projection file itself or a separate roster file

### Pitcher projections

Expected columns:

- `Name`
- `IP`
- `ER` or `ERA`
- `BASERUNNERS` or `WHIP`
- `W`
- `SV`
- `HLD`
- `K`
- `QS`

Notes:

- `ERA` and `WHIP` are recomputed from innings, earned runs, and baserunners
- pitcher eligibility can come from the projection file itself or a separate roster file

## Understanding score

`Score` is an internal ranking number used to compare lineup changes within the same run. It is not a standings point total or player value estimate.

High-level interpretation:

- `<= 0.0`: not an upgrade under the current objective
- `0.0` to `0.5`: very small edge
- `0.5` to `1.5`: modest but real upgrade
- `1.5` to `3.0`: strong upgrade candidate
- `3.0+`: major upgrade under the current settings

Important caveats:

- compare scores within the same run, not across different setups
- different objective modes are not directly comparable
- hitter and pitcher scores are not directly comparable
- changing weights, candidate pools, or availability filters can move scores a lot

## Development shortcuts

```bash
make test
make run
make run-phase2
make ui
make desktop
make desktop-build
```
