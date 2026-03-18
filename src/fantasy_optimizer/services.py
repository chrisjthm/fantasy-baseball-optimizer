from __future__ import annotations

import io
import logging
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path

from fantasy_optimizer.aggregate import (
    aggregate_lineup,
    aggregate_pitcher_lineup,
    pitcher_contribution_rows,
    player_contribution_rows,
)
from fantasy_optimizer.fangraphs_projections import (
    DEFAULT_HITTER_URL,
    DEFAULT_PITCHER_URL,
    FangraphsProjectionConfig,
    refresh_fangraphs_projections,
)
from fantasy_optimizer.lineup import build_lineup, find_best_lineup
from fantasy_optimizer.load_data import (
    DataValidationError,
    load_candidate_filter_config,
    load_hitter_projections,
    load_lineup_config,
    load_name_aliases,
    load_name_list,
    load_objective_config,
    load_pitcher_projections,
    load_roster_positions,
    resolve_name,
)
from fantasy_optimizer.models import HITTER_CATEGORIES, PITCHER_CATEGORIES, PITCHER_NEGATIVE_CATEGORIES
from fantasy_optimizer.objective import build_category_context, build_pitcher_category_context
from fantasy_optimizer.optimize import (
    build_candidate_pool,
    positional_bottlenecks,
    rank_one_player_replacements,
    rank_two_player_replacements,
)
from fantasy_optimizer.pitcher_model import (
    aggregate_pitcher_staff,
    find_best_pitcher_active_lineup,
    prune_pitcher_candidates,
    prune_pitcher_drop_candidates,
    rank_pitcher_one_player_replacements,
    rank_pitcher_two_player_replacements,
)
from fantasy_optimizer.report import (
    build_markdown_report_text,
    build_strength_scores,
    export_recommendations_csv,
    format_delta_chart,
    format_player_table,
    format_recommendations,
    format_strength_chart,
    format_strengths_and_weaknesses,
    format_totals_table,
    summarize_strength_scores,
)
from fantasy_optimizer.team_config import populate_lineup_config_for_team
from fantasy_optimizer.yahoo_browser import (
    bootstrap_yahoo_profile,
    load_yahoo_browser_config,
    refresh_yahoo_data,
)


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class RefreshRequest:
    config_path: str | None = None
    overrides: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class RefreshResult:
    outputs: dict[str, str]


@dataclass(frozen=True)
class ProjectionRefreshRequest:
    browser_family: str = "chromium"
    browser_channel: str | None = None
    headless: bool = True
    timeout_ms: int = 30_000
    settle_ms: int = 1_250
    max_pages: int = 50
    hitter_url: str | None = None
    pitcher_url: str | None = None
    hitter_output: str = "hitter_projections_thebatx.tsv"
    pitcher_output: str = "pitcher_projections_atc.tsv"


@dataclass(frozen=True)
class LineupGenerationRequest:
    team_name: str
    weights_config_path: str = "config/objective.yaml"
    hitter_projections_path: str = "hitter_projections_thebatx.tsv"
    pitcher_projections_path: str = "pitcher_projections_atc.tsv"
    taken_batters_path: str = "all_taken_batters.tsv"
    taken_pitchers_path: str = "all_taken_pitchers.tsv"
    lineup_config_path: str | None = None
    league_settings_path: str = "league_settings.tsv"
    aliases_path: str | None = None
    output_path: str | None = None


@dataclass(frozen=True)
class LineupGenerationResult:
    output_path: str
    config: dict


@dataclass(frozen=True)
class AnalysisRequest:
    analysis_mode: str = "hitters"
    hitters: str | None = None
    roster: str | None = None
    lineup: str | None = None
    weights: str | None = None
    pitchers: str | None = None
    pitcher_roster: str | None = None
    pitcher_lineup: str | None = None
    pitcher_weights: str | None = None
    current_team: str | None = None
    current_pitching_team: str | None = None
    taken_hitters: str | None = None
    taken_pitchers: str | None = None
    player_pool: str = "all"
    available_only: bool = False
    aliases: str | None = None
    candidates: str | None = None
    candidate_file: list[str] = field(default_factory=list)
    top_n: int = 10
    include_two_player: bool = False
    two_player_limit: int = 30
    pitcher_sp_limit: int | None = None
    pitcher_rp_limit: int | None = None
    pitcher_drop_sp_limit: int | None = None
    pitcher_drop_rp_limit: int | None = None
    export_csv: str | None = None
    export_markdown: str | None = None
    auto_best_lineup: bool = False
    log_level: str = "WARNING"


@dataclass(frozen=True)
class AnalysisResult:
    sections: list[dict[str, object]]
    console_output: str
    markdown_report: str | None
    exported_csv_paths: list[str]
    exported_markdown_path: str | None


def bootstrap_yahoo_login(request: RefreshRequest) -> None:
    config = load_yahoo_browser_config(request.config_path, request.overrides)
    wait_for_confirmation = bool(request.overrides.get("wait_for_confirmation", False))
    bootstrap_yahoo_profile(config, wait_for_confirmation=wait_for_confirmation)


def refresh_yahoo_prereqs(request: RefreshRequest) -> RefreshResult:
    config = load_yahoo_browser_config(request.config_path, request.overrides)
    progress_callback = request.overrides.get("progress_callback")
    return RefreshResult(outputs=refresh_yahoo_data(config, progress_callback=progress_callback))


def refresh_projection_prereqs(request: ProjectionRefreshRequest) -> RefreshResult:
    config = FangraphsProjectionConfig(
        browser_family=request.browser_family,
        browser_channel=request.browser_channel,
        headless=request.headless,
        timeout_ms=request.timeout_ms,
        settle_ms=request.settle_ms,
        max_pages=request.max_pages,
        hitter_url=request.hitter_url or DEFAULT_HITTER_URL,
        pitcher_url=request.pitcher_url or DEFAULT_PITCHER_URL,
        hitter_output=request.hitter_output,
        pitcher_output=request.pitcher_output,
    )
    return RefreshResult(outputs=refresh_fangraphs_projections(config))


def generate_lineup_from_team(request: LineupGenerationRequest) -> LineupGenerationResult:
    config = populate_lineup_config_for_team(
        team_name=request.team_name,
        weights_config_path=request.weights_config_path,
        hitter_projections_path=request.hitter_projections_path,
        pitcher_projections_path=request.pitcher_projections_path,
        taken_batters_path=request.taken_batters_path,
        taken_pitchers_path=request.taken_pitchers_path,
        lineup_config_path=request.lineup_config_path,
        league_settings_path=request.league_settings_path,
        aliases_path=request.aliases_path,
        output_path=request.output_path,
    )
    return LineupGenerationResult(output_path=request.output_path or request.lineup_config_path or "config/current_lineup.yaml", config=config)


def run_analysis(request: AnalysisRequest) -> AnalysisResult:
    logging.basicConfig(level=getattr(logging, request.log_level.upper(), logging.WARNING))
    aliases = load_name_aliases(request.aliases)
    candidate_filters = load_candidate_filter_config(request.candidates)
    sections = []

    if request.analysis_mode in {"hitters", "combined"}:
        _require_request_args(request, "hitters", "roster", "lineup", "weights")
        sections.append(_run_hitter_analysis(request, aliases, candidate_filters))
    if request.analysis_mode in {"pitchers", "combined"}:
        _require_pitcher_request_args(request)
        sections.append(_run_pitcher_analysis(request, aliases, candidate_filters))

    console_output = _render_console_output(request, sections)
    exported_csv_paths = []
    if request.export_csv:
        exported_csv_paths = _export_csv_bundle(request.export_csv, sections)
    markdown_report = build_markdown_report_text(sections=sections) if request.export_markdown else None
    if request.export_markdown:
        Path(request.export_markdown).parent.mkdir(parents=True, exist_ok=True)
        Path(request.export_markdown).write_text(markdown_report or "", encoding="utf-8")

    LOGGER.info("Optimizer analysis complete.")
    return AnalysisResult(
        sections=sections,
        console_output=console_output,
        markdown_report=markdown_report,
        exported_csv_paths=exported_csv_paths,
        exported_markdown_path=request.export_markdown,
    )


def _run_hitter_analysis(request: AnalysisRequest, aliases: dict[str, str], candidate_filters) -> dict[str, object]:
    roster_positions = load_roster_positions(request.roster, aliases)
    projected_players = load_hitter_projections(
        request.hitters,
        source="primary_projections",
        fallback_positions=roster_positions,
        aliases=aliases,
    )
    for candidate_file in request.candidate_file:
        projected_players.update(
            load_hitter_projections(
                candidate_file,
                source="candidate_file",
                fallback_positions=roster_positions,
                aliases=aliases,
            )
        )

    lineup_path = _resolve_shared_path(request.lineup, None)
    weights_path = _resolve_shared_path(request.weights, None)
    slots, lineup_config, bench_entries = load_lineup_config(lineup_path, section="hitters")
    objective = load_objective_config(weights_path, categories=HITTER_CATEGORIES, section="hitters")
    lineup_entries = build_lineup(slots, lineup_config, projected_players)
    starter_names = {entry.player.normalized_name for entry in lineup_entries}
    validated_bench = _validate_bench_entries(bench_entries, projected_players, aliases, starter_names)
    totals = aggregate_lineup(lineup_entries)
    category_context = build_category_context(list(projected_players.values()))
    rostered_names = load_name_list(request.current_team, aliases) if request.current_team else set()
    unavailable_names = load_name_list(request.taken_hitters, aliases) if request.taken_hitters else set()
    player_pool = "available" if request.available_only else request.player_pool
    if player_pool == "available" and not request.taken_hitters:
        raise DataValidationError("--player-pool available requires --taken-hitters so unavailable players can be filtered.")

    candidate_pool = build_candidate_pool(
        projected_players,
        lineup_entries,
        candidate_filters,
        rostered_names,
        excluded_names=unavailable_names if player_pool == "available" else set(),
    )
    one_player = rank_one_player_replacements(
        slots,
        lineup_entries,
        candidate_pool,
        totals,
        objective,
        category_context,
        categories=HITTER_CATEGORIES,
    )
    two_player = []
    if request.include_two_player:
        two_player = rank_two_player_replacements(
            slots,
            lineup_entries,
            candidate_pool,
            totals,
            objective,
            category_context,
            candidate_pair_limit=request.two_player_limit,
            categories=HITTER_CATEGORIES,
        )
    bottlenecks = positional_bottlenecks(slots, list(projected_players.values()))
    current_team_pool = _resolve_current_team_pool(
        request.current_team,
        aliases,
        projected_players,
        lineup_entries,
        validated_bench,
    )
    best_roster_lineup, best_roster_totals = _maybe_best_roster_lineup(
        request.auto_best_lineup or bool(validated_bench),
        current_team_pool,
        slots,
        objective.weights,
        list(projected_players.values()),
        categories=HITTER_CATEGORIES,
        lineup_size=len(lineup_entries),
        aggregate_fn=aggregate_lineup,
    )
    current_rows = player_contribution_rows(lineup_entries)
    category_summary = format_strengths_and_weaknesses(
        totals,
        objective.weights,
        list(projected_players.values()),
        len(lineup_entries),
        categories=HITTER_CATEGORIES,
    )
    strength_scores = build_strength_scores(
        totals,
        objective.weights,
        list(projected_players.values()),
        len(lineup_entries),
        categories=HITTER_CATEGORIES,
    )
    return {
        "slug": "hitters",
        "title": "Hitter Analysis",
        "categories": HITTER_CATEGORIES,
        "lower_is_better": (),
        "objective_mode": objective.mode,
        "current_totals": totals,
        "category_context": category_context,
        "weights": objective.weights,
        "player_pool": list(projected_players.values()),
        "lineup_size": len(lineup_entries),
        "current_lineup_rows": current_rows,
        "category_summary": category_summary,
        "strength_scores": strength_scores,
        "positional_bottlenecks": bottlenecks,
        "one_player": one_player,
        "two_player": two_player,
        "best_roster_lineup": best_roster_lineup,
        "best_roster_totals": best_roster_totals,
        "best_roster_lineup_rows": player_contribution_rows(best_roster_lineup) if best_roster_lineup else None,
    }


def _run_pitcher_analysis(request: AnalysisRequest, aliases: dict[str, str], candidate_filters) -> dict[str, object]:
    roster_path = _resolve_shared_path(request.pitcher_roster, request.roster)
    lineup_path = _resolve_shared_path(request.pitcher_lineup, request.lineup)
    weights_path = _resolve_shared_path(request.pitcher_weights, request.weights)
    roster_positions = load_roster_positions(roster_path, aliases)
    projected_players = load_pitcher_projections(
        request.pitchers,
        source="primary_pitcher_projections",
        fallback_positions=roster_positions,
        aliases=aliases,
    )
    slots, lineup_config, bench_entries = load_lineup_config(lineup_path, section="pitchers")
    objective = load_objective_config(weights_path, categories=PITCHER_CATEGORIES, section="pitchers")
    lineup_entries = build_lineup(slots, lineup_config, projected_players)
    starter_names = {entry.player.normalized_name for entry in lineup_entries}
    validated_bench = _validate_bench_entries(bench_entries, projected_players, aliases, starter_names)
    category_context = build_pitcher_category_context(list(projected_players.values()))
    current_team_pool = _resolve_current_team_pool(
        request.current_pitching_team,
        aliases,
        projected_players,
        lineup_entries,
        validated_bench,
    )
    rostered_names = {player.normalized_name for player in current_team_pool}
    totals, usage = aggregate_pitcher_staff(current_team_pool, lineup_entries, slots)
    unavailable_names = load_name_list(request.taken_pitchers, aliases) if request.taken_pitchers else set()
    player_pool = "available" if request.available_only else request.player_pool
    if player_pool == "available" and not request.taken_pitchers:
        raise DataValidationError("--player-pool available requires --taken-pitchers so unavailable pitchers can be filtered.")

    candidate_pool = build_candidate_pool(
        projected_players,
        lineup_entries,
        candidate_filters,
        rostered_names,
        excluded_names=unavailable_names if player_pool == "available" else set(),
        sort_results=False,
    )
    candidate_pool = prune_pitcher_candidates(
        candidate_pool,
        sp_limit=request.pitcher_sp_limit,
        rp_limit=request.pitcher_rp_limit,
    )
    drop_pool = prune_pitcher_drop_candidates(
        current_team_pool,
        sp_limit=request.pitcher_drop_sp_limit,
        rp_limit=request.pitcher_drop_rp_limit,
    )
    one_player = rank_pitcher_one_player_replacements(
        slots=slots,
        current_roster_pool=current_team_pool,
        current_active_lineup=lineup_entries,
        candidates=candidate_pool,
        baseline_totals=totals,
        objective=objective,
        context=category_context,
        player_pool=list(projected_players.values()),
        drop_pool=drop_pool,
    )
    two_player = []
    if request.include_two_player:
        two_player = rank_pitcher_two_player_replacements(
            slots=slots,
            current_roster_pool=current_team_pool,
            current_active_lineup=lineup_entries,
            candidates=candidate_pool,
            baseline_totals=totals,
            objective=objective,
            context=category_context,
            player_pool=list(projected_players.values()),
            candidate_pair_limit=request.two_player_limit,
            drop_pool=drop_pool,
        )
    bottlenecks = positional_bottlenecks(slots, list(projected_players.values()))
    best_roster_lineup, _ = _maybe_best_roster_lineup(
        request.auto_best_lineup or bool(validated_bench),
        current_team_pool,
        slots,
        objective.weights,
        list(projected_players.values()),
        categories=PITCHER_CATEGORIES,
        lineup_size=len(lineup_entries),
        lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
        aggregate_fn=aggregate_pitcher_lineup,
        lineup_finder=find_best_pitcher_active_lineup,
    )
    best_roster_totals = None
    best_roster_usage = None
    if best_roster_lineup:
        best_roster_totals, best_roster_usage = aggregate_pitcher_staff(current_team_pool, best_roster_lineup, slots)
    current_rows = pitcher_contribution_rows(lineup_entries)
    category_summary = format_strengths_and_weaknesses(
        totals,
        objective.weights,
        list(projected_players.values()),
        usage.effective_lineup_size,
        categories=PITCHER_CATEGORIES,
        lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
    )
    strength_scores = build_strength_scores(
        totals,
        objective.weights,
        list(projected_players.values()),
        usage.effective_lineup_size,
        categories=PITCHER_CATEGORIES,
        lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
    )
    return {
        "slug": "pitchers",
        "title": "Pitcher Analysis",
        "categories": PITCHER_CATEGORIES,
        "lower_is_better": PITCHER_NEGATIVE_CATEGORIES,
        "objective_mode": objective.mode,
        "current_totals": totals,
        "category_context": category_context,
        "weights": objective.weights,
        "player_pool": list(projected_players.values()),
        "lineup_size": usage.effective_lineup_size,
        "current_lineup_rows": current_rows,
        "category_summary": category_summary,
        "strength_scores": strength_scores,
        "positional_bottlenecks": bottlenecks,
        "one_player": one_player,
        "two_player": two_player,
        "best_roster_lineup": best_roster_lineup,
        "best_roster_totals": best_roster_totals,
        "best_roster_lineup_rows": pitcher_contribution_rows(best_roster_lineup) if best_roster_lineup else None,
        "totals_note": "Projected totals reflect season-effective pitcher usage with daily SP substitutions from the full roster.",
        "best_roster_totals_note": (
            "Projected totals reflect season-effective pitcher usage from the full roster behind this active snapshot."
            if best_roster_usage
            else None
        ),
    }


def _render_console_output(request: AnalysisRequest, sections: list[dict[str, object]]) -> str:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        if request.analysis_mode == "combined":
            print("Combined team snapshot")
            for section in sections:
                print(f"  - {section['title']}: {summarize_strength_scores(section['strength_scores'])}")
            print()
        for section in sections:
            _print_section(section, top_n=request.top_n)
    return buffer.getvalue()


def _print_section(section: dict[str, object], *, top_n: int) -> None:
    categories = section["categories"]
    lower_is_better = section["lower_is_better"]
    print(section["title"])
    print(format_player_table(section["current_lineup_rows"], categories))
    print()
    print(format_totals_table(section["current_totals"], categories))
    if section.get("totals_note"):
        print(section["totals_note"])
    print(section["category_summary"])
    print(format_strength_chart(section["strength_scores"], lower_is_better=lower_is_better))
    print()
    print("Positional bottlenecks")
    for message in section["positional_bottlenecks"][: len(section["current_lineup_rows"])]:
        print(f"  - {message}")
    if section["best_roster_lineup"] and section["best_roster_totals"]:
        print()
        print("Current best lineup from team roster")
        print(format_player_table(_lineup_rows_for_section(section, section["best_roster_lineup"]), categories))
        print(format_totals_table(section["best_roster_totals"], categories))
        if section.get("best_roster_totals_note"):
            print(section["best_roster_totals_note"])
    print()
    print(f"Top one-player replacements ({section['objective_mode']})")
    print(format_recommendations(section["one_player"], top_n, categories))
    if section["one_player"]:
        print()
        print("Top recommendation delta visual")
        print(format_delta_chart(section["one_player"][0].deltas, categories=categories, lower_is_better=lower_is_better))
    if section["two_player"]:
        print()
        print(f"Top two-player replacements ({section['objective_mode']})")
        print(format_recommendations(section["two_player"], top_n, categories))
        print()


def _lineup_rows_for_section(section: dict[str, object], lineup_entries):
    if section["slug"] == "pitchers":
        return pitcher_contribution_rows(lineup_entries)
    return player_contribution_rows(lineup_entries)


def _export_csv_bundle(path: str, sections: list[dict[str, object]]) -> list[str]:
    base_path = Path(path)
    exported_paths: list[str] = []
    for section in sections:
        prefix = base_path.with_name(f"{base_path.stem}.{section['slug']}{base_path.suffix or '.csv'}")
        export_recommendations_csv(prefix, section["one_player"])
        exported_paths.append(str(prefix))
        if section["two_player"]:
            two_player_path = prefix.with_name(f"{prefix.stem}.two_player{prefix.suffix}")
            export_recommendations_csv(two_player_path, section["two_player"])
            exported_paths.append(str(two_player_path))
    return exported_paths


def _maybe_best_roster_lineup(
    auto_best_lineup: bool,
    current_team_pool: list,
    slots: list[str],
    weights: dict[str, float],
    player_pool: list,
    *,
    categories: tuple[str, ...],
    lineup_size: int,
    lower_is_better: tuple[str, ...] = (),
    aggregate_fn,
    lineup_finder=None,
):
    if not auto_best_lineup or not current_team_pool:
        return None, None
    score_fn = lambda candidate_totals: sum(  # noqa: E731
        build_strength_scores(
            candidate_totals,
            weights,
            player_pool,
            lineup_size,
            categories=categories,
            lower_is_better=lower_is_better,
        ).values()
    )
    if lineup_finder:
        best_roster_lineup, _ = lineup_finder(slots, current_team_pool, weights, player_pool)
    else:
        best_roster_lineup, _ = find_best_lineup(slots, current_team_pool, score_fn, aggregate_fn=aggregate_fn)
    return best_roster_lineup, aggregate_fn(best_roster_lineup)


def _resolve_current_team_pool(
    roster_path: str | None,
    aliases: dict[str, str],
    projected_players: dict,
    lineup_entries,
    bench_entries: list[dict[str, str]],
) -> list:
    if roster_path:
        current_team_names = load_name_list(roster_path, aliases)
    else:
        current_team_names = {entry.player.normalized_name for entry in lineup_entries}
        for bench_entry in bench_entries:
            current_team_names.add(bench_entry["normalized_name"])
    return [player for player in projected_players.values() if player.normalized_name in current_team_names]


def _validate_bench_entries(
    bench_entries: list[dict[str, str]],
    player_pool: dict,
    aliases: dict[str, str],
    starter_names: set[str],
) -> list[dict[str, str]]:
    validated = []
    errors: list[str] = []
    seen_players: set[str] = set(starter_names)
    for entry in bench_entries:
        player_name = entry["player"]
        normalized_name = resolve_name(player_name, aliases)
        player = player_pool.get(normalized_name)
        if player is None:
            errors.append(f"Bench player {player_name} was not found in the projection data.")
            continue
        if player.normalized_name in seen_players:
            errors.append(f"Bench player {player.name} is duplicated with another bench or starter entry.")
            continue
        seen_players.add(player.normalized_name)
        validated.append({**entry, "normalized_name": player.normalized_name})
    if errors:
        raise DataValidationError("\n".join(errors))
    return validated


def _require_request_args(request: AnalysisRequest, *names: str) -> None:
    missing = [f"--{name.replace('_', '-')}" for name in names if not getattr(request, name)]
    if missing:
        raise DataValidationError(f"Missing required arguments for {request.analysis_mode} analysis: {', '.join(missing)}")


def _require_pitcher_request_args(request: AnalysisRequest) -> None:
    missing = []
    if not request.pitchers:
        missing.append("--pitchers")
    if not (request.pitcher_roster or request.roster):
        missing.append("--pitcher-roster or --roster")
    if not (request.pitcher_lineup or request.lineup):
        missing.append("--pitcher-lineup or --lineup")
    if not (request.pitcher_weights or request.weights):
        missing.append("--pitcher-weights or --weights")
    if missing:
        raise DataValidationError(f"Missing required arguments for {request.analysis_mode} analysis: {', '.join(missing)}")


def _resolve_shared_path(primary: str | None, fallback: str | None) -> str:
    value = primary or fallback
    if not value:
        raise DataValidationError("Expected a shared or sport-specific config path, but none was provided.")
    return value
