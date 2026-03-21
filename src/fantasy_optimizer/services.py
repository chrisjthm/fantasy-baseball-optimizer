from __future__ import annotations

import csv
import io
import logging
import math
import subprocess
import sys
import threading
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
from fantasy_optimizer.lineup import build_lineup, canonicalize_slot, find_best_lineup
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
    normalize_name,
    resolve_name,
)
from fantasy_optimizer.models import HITTER_CATEGORIES, PITCHER_CATEGORIES, PITCHER_NEGATIVE_CATEGORIES
from fantasy_optimizer.objective import build_category_context, build_pitcher_category_context, score_lineup_change
from fantasy_optimizer.optimize import (
    compute_best_lineup_from_pool,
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


@dataclass(frozen=True)
class TransactionImpactResult:
    added_player_names: tuple[str, ...]
    removed_player_names: tuple[str, ...]
    score: float
    current_strength_scores: dict[str, float]
    new_strength_scores: dict[str, float]
    strength_score_changes: dict[str, float]
    current_totals: dict[str, float]
    new_totals: dict[str, float]
    raw_deltas: dict[str, float]
    lineup_rows: list[dict[str, float | str]]
    benched_names: tuple[str, ...]


@dataclass(frozen=True)
class TradeTargetCandidateResult:
    candidate_name: str
    candidate_team: str
    candidate_positions: tuple[str, ...]
    candidate_value_score: float
    value_gap_pct: float
    objective_score_delta: float
    baseline_total_delta: float
    weakest_category_delta: float
    player_deltas: dict[str, float]
    post_swap_strength_scores: dict[str, float]
    transaction_result: TransactionImpactResult


@dataclass(frozen=True)
class TradeTargetDiscoveryResult:
    selected_player_name: str
    selected_player_team: str
    selected_player_positions: tuple[str, ...]
    selected_player_value_score: float
    candidates: tuple[TradeTargetCandidateResult, ...]


@dataclass(frozen=True)
class WinWinTeamImpact:
    team_name: str
    objective_score_delta: float
    baseline_total_delta: float
    weakest_category_delta: float
    transaction_result: TransactionImpactResult


@dataclass(frozen=True)
class WinWinTradeCandidateResult:
    my_player_name: str
    target_player_name: str
    target_team_name: str
    target_positions: tuple[str, ...]
    value_gap_pct: float
    my_team_impact: WinWinTeamImpact
    opponent_team_impact: WinWinTeamImpact


@dataclass(frozen=True)
class WinWinTradeDiscoveryResult:
    section_slug: str
    ranking_mode_label: str
    candidates: tuple[WinWinTradeCandidateResult, ...]


def bootstrap_yahoo_login(request: RefreshRequest) -> None:
    wait_for_confirmation = bool(request.overrides.get("wait_for_confirmation", False))
    if not wait_for_confirmation:
        if getattr(sys, "frozen", False):
            _launch_bootstrap_thread(request)
            return
        _launch_bootstrap_helper(request)
        return
    config = load_yahoo_browser_config(request.config_path, request.overrides)
    bootstrap_yahoo_profile(config, wait_for_confirmation=wait_for_confirmation)


def refresh_yahoo_prereqs(request: RefreshRequest) -> RefreshResult:
    config = load_yahoo_browser_config(request.config_path, request.overrides)
    progress_callback = request.overrides.get("progress_callback")
    return RefreshResult(outputs=refresh_yahoo_data(config, progress_callback=progress_callback))


def _launch_bootstrap_helper(request: RefreshRequest) -> None:
    command = _bootstrap_helper_command(request.config_path)
    subprocess.Popen(
        command,
        cwd=str(Path.cwd()),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _launch_bootstrap_thread(request: RefreshRequest) -> None:
    config = load_yahoo_browser_config(request.config_path, request.overrides)
    thread = threading.Thread(
        target=bootstrap_yahoo_profile,
        kwargs={"config": config, "wait_for_confirmation": True},
        name="yahoo-bootstrap-login",
        daemon=False,
    )
    thread.start()


def _bootstrap_helper_command(config_path: str | None) -> list[str]:
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve().parents[1] / "Frameworks" / "Python.framework" / "Versions" / "3.12" / "Python"
        helper_script = Path(__file__).resolve().parents[2] / "Frameworks" / "yahoo_bootstrap_helper.py"
        command = [str(executable), str(helper_script)]
    else:
        repo_root = Path(__file__).resolve().parents[2]
        command = [sys.executable, str(repo_root / "yahoo_bootstrap_helper.py")]
    if config_path:
        command.extend(["--config", config_path])
    return command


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


def build_transaction_snapshot(request: AnalysisRequest) -> AnalysisResult:
    logging.basicConfig(level=getattr(logging, request.log_level.upper(), logging.WARNING))
    aliases = load_name_aliases(request.aliases)
    candidate_filters = load_candidate_filter_config(request.candidates)
    sections = []

    if request.analysis_mode in {"hitters", "combined"}:
        _require_request_args(request, "hitters", "roster", "lineup", "weights")
        sections.append(_run_hitter_analysis(request, aliases, candidate_filters, snapshot_only=True))
    if request.analysis_mode in {"pitchers", "combined"}:
        _require_pitcher_request_args(request)
        sections.append(_run_pitcher_analysis(request, aliases, candidate_filters, snapshot_only=True))

    return AnalysisResult(
        sections=sections,
        console_output="",
        markdown_report=None,
        exported_csv_paths=[],
        exported_markdown_path=None,
    )


def discover_trade_targets(
    section: dict[str, object],
    *,
    selected_player_name: str,
    similarity_tolerance_pct: float = 15.0,
    result_limit: int = 10,
    like_for_like_only: bool = False,
    prioritize_overall_team_fit: bool = False,
) -> TradeTargetDiscoveryResult:
    categories = tuple(section["categories"])
    lower_is_better = tuple(section.get("lower_is_better", ()))
    current_team_pool = list(section["current_team_pool"])
    transaction_candidates = list(section.get("transaction_candidates", section["available_players"]))
    selected_player = _find_player_by_name(current_team_pool, selected_player_name)
    if selected_player is None:
        raise DataValidationError(f"{selected_player_name} was not found on the current roster snapshot for this section.")

    objective_weights = dict(section["weights"])
    context = section["category_context"]
    selected_value_score = _weighted_player_value_score(
        selected_player,
        objective_weights,
        context,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    current_team_names = {player.normalized_name for player in current_team_pool}
    candidate_results: list[TradeTargetCandidateResult] = []

    for candidate in transaction_candidates:
        if candidate.normalized_name == selected_player.normalized_name:
            continue
        if candidate.normalized_name in current_team_names:
            continue
        if like_for_like_only and not _is_like_for_like_candidate(
            section,
            selected_player,
            candidate,
            slug=str(section["slug"]),
        ):
            continue
        candidate_value_score = _weighted_player_value_score(
            candidate,
            objective_weights,
            context,
            categories=categories,
            lower_is_better=lower_is_better,
        )
        value_gap_pct = _value_gap_pct(selected_value_score, candidate_value_score)
        if value_gap_pct > similarity_tolerance_pct:
            continue
        try:
            transaction_result = analyze_transaction_impact(
                section,
                added_player_name=candidate.name,
                removed_player_name=selected_player.name,
            )
        except DataValidationError:
            continue
        baseline_total_delta = (
            sum(transaction_result.new_strength_scores.values()) - sum(transaction_result.current_strength_scores.values())
        )
        weakest_category_delta = (
            min(transaction_result.new_strength_scores.values()) - min(transaction_result.current_strength_scores.values())
        )
        candidate_results.append(
            TradeTargetCandidateResult(
                candidate_name=candidate.name,
                candidate_team=candidate.team,
                candidate_positions=tuple(candidate.eligible_positions),
                candidate_value_score=candidate_value_score,
                value_gap_pct=value_gap_pct,
                objective_score_delta=transaction_result.score,
                baseline_total_delta=baseline_total_delta,
                weakest_category_delta=weakest_category_delta,
                player_deltas={
                    category: _player_category_value(candidate, category) - _player_category_value(selected_player, category)
                    for category in categories
                },
                post_swap_strength_scores=dict(transaction_result.new_strength_scores),
                transaction_result=transaction_result,
            )
        )

    candidate_results.sort(
        key=lambda result: _trade_target_sort_key(
            result,
            prioritize_overall_team_fit=prioritize_overall_team_fit,
        ),
        reverse=True,
    )
    return TradeTargetDiscoveryResult(
        selected_player_name=selected_player.name,
        selected_player_team=selected_player.team,
        selected_player_positions=tuple(selected_player.eligible_positions),
        selected_player_value_score=selected_value_score,
        candidates=tuple(candidate_results[:result_limit]),
    )


def discover_win_win_trades(
    section: dict[str, object],
    *,
    similarity_tolerance_pct: float = 15.0,
    result_limit: int = 10,
    like_for_like_only: bool = False,
    prioritize_overall_team_fit: bool = False,
) -> WinWinTradeDiscoveryResult:
    categories = tuple(section["categories"])
    lower_is_better = tuple(section.get("lower_is_better", ()))
    current_team_pool = list(section["current_team_pool"])
    if not current_team_pool:
        raise DataValidationError("No current roster snapshot is available for this section.")

    owner_by_name = dict(section.get("fantasy_owner_by_name", {}))
    if not owner_by_name:
        raise DataValidationError("Win-win trade discovery requires Owner Team data in the taken-player files.")
    my_team_name = _infer_current_fantasy_team(section, owner_by_name)
    if not my_team_name:
        raise DataValidationError("Could not determine your fantasy team from the current roster snapshot.")

    objective_weights = dict(section["weights"])
    context = section["category_context"]
    candidate_results: list[WinWinTradeCandidateResult] = []
    seen_pairs: set[tuple[str, str]] = set()

    for my_player in current_team_pool:
        my_value_score = _weighted_player_value_score(
            my_player,
            objective_weights,
            context,
            categories=categories,
            lower_is_better=lower_is_better,
        )
        for candidate in section.get("transaction_candidates", section["available_players"]):
            if candidate.normalized_name == my_player.normalized_name:
                continue
            candidate_owner = owner_by_name.get(candidate.normalized_name, "").strip()
            if not candidate_owner or normalize_name(candidate_owner) == normalize_name(my_team_name):
                continue
            if like_for_like_only and not _is_like_for_like_candidate(
                section,
                my_player,
                candidate,
                slug=str(section["slug"]),
            ):
                continue
            pair_key = (my_player.normalized_name, candidate.normalized_name)
            if pair_key in seen_pairs:
                continue
            candidate_value_score = _weighted_player_value_score(
                candidate,
                objective_weights,
                context,
                categories=categories,
                lower_is_better=lower_is_better,
            )
            value_gap_pct = _value_gap_pct(my_value_score, candidate_value_score)
            if value_gap_pct > similarity_tolerance_pct:
                continue
            try:
                opponent_section = _build_team_section_snapshot(section, candidate_owner, owner_by_name)
            except DataValidationError:
                continue
            if opponent_section is None:
                continue
            try:
                my_result = analyze_transaction_impact(
                    section,
                    added_player_name=candidate.name,
                    removed_player_name=my_player.name,
                )
                opponent_result = analyze_transaction_impact(
                    opponent_section,
                    added_player_name=my_player.name,
                    removed_player_name=candidate.name,
                )
            except DataValidationError:
                continue

            my_impact = _win_win_team_impact(my_team_name, my_result)
            opponent_impact = _win_win_team_impact(candidate_owner, opponent_result)
            if not _is_win_win_trade(
                my_impact,
                opponent_impact,
                prioritize_overall_team_fit=prioritize_overall_team_fit,
            ):
                continue

            candidate_results.append(
                WinWinTradeCandidateResult(
                    my_player_name=my_player.name,
                    target_player_name=candidate.name,
                    target_team_name=candidate_owner,
                    target_positions=tuple(candidate.eligible_positions),
                    value_gap_pct=value_gap_pct,
                    my_team_impact=my_impact,
                    opponent_team_impact=opponent_impact,
                )
            )
            seen_pairs.add(pair_key)

    candidate_results.sort(
        key=lambda result: _win_win_trade_sort_key(
            result,
            prioritize_overall_team_fit=prioritize_overall_team_fit,
        ),
        reverse=True,
    )
    ranking_mode_label = (
        "Prioritize best overall fit" if prioritize_overall_team_fit else "Prioritize weakest category"
    )
    return WinWinTradeDiscoveryResult(
        section_slug=str(section["slug"]),
        ranking_mode_label=ranking_mode_label,
        candidates=tuple(candidate_results[:result_limit]),
    )


def analyze_transaction_impact(
    section: dict[str, object],
    *,
    added_player_name: str | None = None,
    removed_player_name: str | None = None,
    added_player_names: list[str] | tuple[str, ...] | None = None,
    removed_player_names: list[str] | tuple[str, ...] | None = None,
) -> TransactionImpactResult:
    categories = tuple(section["categories"])
    lower_is_better = tuple(section.get("lower_is_better", ()))
    objective = section["objective"]
    slots = list(section["slots"])
    current_totals = dict(section["current_totals"])
    current_strength_scores = dict(section["strength_scores"])
    player_pool = list(section["player_pool"])
    current_team_pool = list(section["current_team_pool"])
    transaction_candidates = list(section.get("transaction_candidates", section["available_players"]))

    added_names = _coerce_transaction_names(added_player_name, added_player_names)
    removed_names = _coerce_transaction_names(removed_player_name, removed_player_names)
    if len(added_names) != len(removed_names):
        raise DataValidationError("Transaction Impact requires the same number of add and drop players.")

    overlapping_names = {normalize_name(name) for name in added_names} & {normalize_name(name) for name in removed_names}
    if overlapping_names:
        raise DataValidationError("Transaction Impact cannot add and drop the same player in a single comparison.")

    added_players = _resolve_transaction_players(
        transaction_candidates,
        added_names,
        missing_message="was not found in the transaction candidate pool for this section.",
    )
    removed_players = _resolve_transaction_players(
        current_team_pool,
        removed_names,
        missing_message="was not found on the current roster snapshot for this section.",
    )

    removed_normalized_names = {player.normalized_name for player in removed_players}
    next_roster = [player for player in current_team_pool if player.normalized_name not in removed_normalized_names]
    next_roster_names = {player.normalized_name for player in next_roster}
    for player in added_players:
        if player.normalized_name not in next_roster_names:
            next_roster.append(player)
            next_roster_names.add(player.normalized_name)

    if section["slug"] == "pitchers":
        next_lineup, _ = find_best_pitcher_active_lineup(slots, next_roster, objective.weights, player_pool)
        new_totals, _ = aggregate_pitcher_staff(next_roster, next_lineup, slots)
        lineup_rows = pitcher_contribution_rows(next_lineup)
    else:
        next_lineup, _ = compute_best_lineup_from_pool(
            slots,
            next_roster,
            current_totals,
            objective,
            section["category_context"],
            categories=categories,
            lower_is_better=lower_is_better,
        )
        new_totals = aggregate_lineup(next_lineup)
        lineup_rows = player_contribution_rows(next_lineup)

    score, raw_deltas = score_lineup_change(
        current_totals,
        new_totals,
        objective,
        section["category_context"],
        categories=categories,
        lower_is_better=lower_is_better,
    )
    new_strength_scores = build_strength_scores(
        new_totals,
        objective.weights,
        player_pool,
        section["lineup_size"],
        categories=categories,
        lower_is_better=lower_is_better,
    )
    strength_score_changes = {
        category: new_strength_scores[category] - current_strength_scores[category] for category in categories
    }
    final_names = {entry.player.normalized_name for entry in next_lineup}
    benched_names = tuple(player.name for player in next_roster if player.normalized_name not in final_names)

    return TransactionImpactResult(
        added_player_names=tuple(player.name for player in added_players),
        removed_player_names=tuple(player.name for player in removed_players),
        score=score,
        current_strength_scores=current_strength_scores,
        new_strength_scores=new_strength_scores,
        strength_score_changes=strength_score_changes,
        current_totals=current_totals,
        new_totals=new_totals,
        raw_deltas=raw_deltas,
        lineup_rows=lineup_rows,
        benched_names=benched_names,
    )


def _run_hitter_analysis(
    request: AnalysisRequest,
    aliases: dict[str, str],
    candidate_filters,
    *,
    snapshot_only: bool = False,
) -> dict[str, object]:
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
    ownership_rows = _load_owned_player_rows(request.taken_hitters, aliases) if request.taken_hitters else []
    fantasy_owner_by_name = _fantasy_owner_by_name(ownership_rows)
    player_pool = "available" if request.available_only else request.player_pool
    if player_pool == "available" and not request.taken_hitters:
        raise DataValidationError("--player-pool available requires --taken-hitters so unavailable players can be filtered.")

    two_player = []
    one_player = []
    bottlenecks = []
    best_roster_lineup = None
    best_roster_totals = None
    if not snapshot_only:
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
    if not snapshot_only:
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
    available_players = _available_players(
        projected_players,
        current_team_pool,
        unavailable_names,
    )
    transaction_candidates = _transaction_candidates(
        projected_players,
        current_team_pool,
    )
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
        "slots": slots,
        "categories": HITTER_CATEGORIES,
        "lower_is_better": (),
        "objective": objective,
        "objective_mode": objective.mode,
        "current_totals": totals,
        "category_context": category_context,
        "weights": objective.weights,
        "player_pool": list(projected_players.values()),
        "lineup_size": len(lineup_entries),
        "current_team_pool": current_team_pool,
        "available_players": available_players,
        "transaction_candidates": transaction_candidates,
        "ownership_rows": ownership_rows,
        "fantasy_owner_by_name": fantasy_owner_by_name,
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


def _run_pitcher_analysis(
    request: AnalysisRequest,
    aliases: dict[str, str],
    candidate_filters,
    *,
    snapshot_only: bool = False,
) -> dict[str, object]:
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
    ownership_rows = _load_owned_player_rows(request.taken_pitchers, aliases) if request.taken_pitchers else []
    fantasy_owner_by_name = _fantasy_owner_by_name(ownership_rows)
    player_pool = "available" if request.available_only else request.player_pool
    if player_pool == "available" and not request.taken_pitchers:
        raise DataValidationError("--player-pool available requires --taken-pitchers so unavailable pitchers can be filtered.")

    two_player = []
    one_player = []
    bottlenecks = []
    best_roster_lineup = None
    if not snapshot_only:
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
    available_players = _available_players(
        projected_players,
        current_team_pool,
        unavailable_names,
    )
    transaction_candidates = _transaction_candidates(
        projected_players,
        current_team_pool,
    )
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
        "slots": slots,
        "categories": PITCHER_CATEGORIES,
        "lower_is_better": PITCHER_NEGATIVE_CATEGORIES,
        "objective": objective,
        "objective_mode": objective.mode,
        "current_totals": totals,
        "category_context": category_context,
        "weights": objective.weights,
        "player_pool": list(projected_players.values()),
        "lineup_size": usage.effective_lineup_size,
        "current_team_pool": current_team_pool,
        "available_players": available_players,
        "transaction_candidates": transaction_candidates,
        "ownership_rows": ownership_rows,
        "fantasy_owner_by_name": fantasy_owner_by_name,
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


def _available_players(
    projected_players: dict,
    current_team_pool: list,
    unavailable_names: set[str],
) -> list:
    current_team_names = {player.normalized_name for player in current_team_pool}
    available = [
        player
        for player in projected_players.values()
        if player.normalized_name not in current_team_names and player.normalized_name not in unavailable_names
    ]
    return sorted(available, key=lambda player: player.name)


def _transaction_candidates(
    projected_players: dict,
    current_team_pool: list,
) -> list:
    del current_team_pool
    return sorted(projected_players.values(), key=lambda player: player.name)


def _load_owned_player_rows(path: str | None, aliases: dict[str, str]) -> list[dict[str, str]]:
    if not path:
        return []
    file_path = Path(path)
    delimiter = "\t" if file_path.suffix.lower() == ".tsv" else ","
    with file_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        rows = []
        for row in reader:
            player_name = (row.get("Player") or row.get("Name") or "").strip()
            owner_team = (row.get("Owner Team") or "").strip()
            if not player_name or not owner_team:
                continue
            rows.append(
                {
                    "player_name": player_name,
                    "normalized_name": resolve_name(player_name, aliases),
                    "positions": (row.get("Positions") or "").strip(),
                    "owner_team": owner_team,
                }
            )
    return rows


def _fantasy_owner_by_name(rows: list[dict[str, str]]) -> dict[str, str]:
    return {str(row["normalized_name"]): str(row["owner_team"]) for row in rows}


def _infer_current_fantasy_team(section: dict[str, object], owner_by_name: dict[str, str]) -> str | None:
    counts: dict[str, int] = {}
    for player in section["current_team_pool"]:
        owner_team = owner_by_name.get(player.normalized_name, "").strip()
        if not owner_team:
            continue
        counts[owner_team] = counts.get(owner_team, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda item: item[1])[0]


def _build_team_section_snapshot(
    section: dict[str, object],
    owner_team: str,
    owner_by_name: dict[str, str],
) -> dict[str, object] | None:
    team_players = [
        player
        for player in section["player_pool"]
        if normalize_name(owner_by_name.get(player.normalized_name, "")) == normalize_name(owner_team)
    ]
    if len(team_players) < len(section["slots"]):
        return None

    objective = section["objective"]
    slots = list(section["slots"])
    categories = tuple(section["categories"])
    lower_is_better = tuple(section.get("lower_is_better", ()))
    player_pool = list(section["player_pool"])

    if section["slug"] == "pitchers":
        current_lineup, _ = find_best_pitcher_active_lineup(slots, team_players, objective.weights, player_pool)
        current_totals, usage = aggregate_pitcher_staff(team_players, current_lineup, slots)
        current_rows = pitcher_contribution_rows(current_lineup)
        lineup_size = usage.effective_lineup_size
    else:
        score_fn = lambda totals: sum(  # noqa: E731
            build_strength_scores(
                totals,
                objective.weights,
                player_pool,
                len(slots),
                categories=categories,
                lower_is_better=lower_is_better,
            ).values()
        )
        current_lineup, _ = find_best_lineup(slots, team_players, score_fn, aggregate_fn=aggregate_lineup)
        current_totals = aggregate_lineup(current_lineup)
        current_rows = player_contribution_rows(current_lineup)
        lineup_size = len(current_lineup)

    return {
        "slug": section["slug"],
        "title": section["title"],
        "slots": slots,
        "categories": categories,
        "lower_is_better": lower_is_better,
        "objective": objective,
        "objective_mode": section["objective_mode"],
        "current_totals": current_totals,
        "category_context": section["category_context"],
        "weights": objective.weights,
        "player_pool": player_pool,
        "lineup_size": lineup_size,
        "current_team_pool": team_players,
        "available_players": [],
        "transaction_candidates": list(section.get("transaction_candidates", section["available_players"])),
        "ownership_rows": list(section.get("ownership_rows", [])),
        "fantasy_owner_by_name": owner_by_name,
        "current_lineup_rows": current_rows,
        "category_summary": "",
        "strength_scores": build_strength_scores(
            current_totals,
            objective.weights,
            player_pool,
            lineup_size,
            categories=categories,
            lower_is_better=lower_is_better,
        ),
        "positional_bottlenecks": [],
        "one_player": [],
        "two_player": [],
        "best_roster_lineup": None,
        "best_roster_totals": None,
        "best_roster_lineup_rows": None,
        "fantasy_team_name": owner_team,
    }


def _win_win_team_impact(team_name: str, transaction_result: TransactionImpactResult) -> WinWinTeamImpact:
    return WinWinTeamImpact(
        team_name=team_name,
        objective_score_delta=transaction_result.score,
        baseline_total_delta=(
            sum(transaction_result.new_strength_scores.values()) - sum(transaction_result.current_strength_scores.values())
        ),
        weakest_category_delta=(
            min(transaction_result.new_strength_scores.values()) - min(transaction_result.current_strength_scores.values())
        ),
        transaction_result=transaction_result,
    )


def _selected_team_gain(team_impact: WinWinTeamImpact, *, prioritize_overall_team_fit: bool) -> float:
    return team_impact.baseline_total_delta if prioritize_overall_team_fit else team_impact.weakest_category_delta


def _is_win_win_trade(
    my_impact: WinWinTeamImpact,
    opponent_impact: WinWinTeamImpact,
    *,
    prioritize_overall_team_fit: bool,
) -> bool:
    return (
        _selected_team_gain(my_impact, prioritize_overall_team_fit=prioritize_overall_team_fit) > 0.0
        and _selected_team_gain(opponent_impact, prioritize_overall_team_fit=prioritize_overall_team_fit) > 0.0
        and my_impact.objective_score_delta >= 0.0
        and opponent_impact.objective_score_delta >= 0.0
    )


def _win_win_trade_sort_key(
    result: WinWinTradeCandidateResult,
    *,
    prioritize_overall_team_fit: bool,
) -> tuple[float, float, float, float]:
    my_gain = _selected_team_gain(result.my_team_impact, prioritize_overall_team_fit=prioritize_overall_team_fit)
    opponent_gain = _selected_team_gain(result.opponent_team_impact, prioritize_overall_team_fit=prioritize_overall_team_fit)
    return (
        min(my_gain, opponent_gain),
        my_gain + opponent_gain,
        result.my_team_impact.objective_score_delta + result.opponent_team_impact.objective_score_delta,
        -result.value_gap_pct,
    )


def _weighted_player_value_score(
    player,
    weights: dict[str, float],
    context,
    *,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
) -> float:
    score = 0.0
    for category in categories:
        value = _player_category_value(player, category)
        denominator = _category_denominator(context.std_dev[category], category)
        direction = -1.0 if category in lower_is_better else 1.0
        z_score = ((value - context.mean[category]) / denominator) * direction
        score += z_score * weights.get(category, 1.0)
    return score


def _player_category_value(player, category: str) -> float:
    if category == "AVG":
        ab = getattr(player, "ab", 0.0)
        return (player.hits / ab) if ab else 0.0
    if category == "ERA":
        ip = getattr(player, "ip", 0.0)
        return (9.0 * player.earned_runs / ip) if ip else 0.0
    if category == "WHIP":
        ip = getattr(player, "ip", 0.0)
        return (player.baserunners / ip) if ip else 0.0
    return player.stats.get(category, 0.0)


def _category_denominator(std_dev: float, category: str) -> float:
    if category in {"AVG", "ERA", "WHIP"}:
        return max(std_dev, 0.001)
    return std_dev or 1.0


def _value_gap_pct(selected_score: float, candidate_score: float) -> float:
    denominator = max(abs(selected_score), 0.001)
    return abs(candidate_score - selected_score) / denominator * 100.0


def _trade_target_sort_key(
    result: TradeTargetCandidateResult,
    *,
    prioritize_overall_team_fit: bool,
) -> tuple[float, float, float, float]:
    if prioritize_overall_team_fit:
        return (
            result.baseline_total_delta,
            result.weakest_category_delta,
            result.objective_score_delta,
            -result.value_gap_pct,
        )
    return (
        result.weakest_category_delta,
        result.baseline_total_delta,
        result.objective_score_delta,
        -result.value_gap_pct,
    )


def _is_like_for_like_candidate(section: dict[str, object], selected_player, candidate, *, slug: str) -> bool:
    if slug == "pitchers":
        selected_role = _selected_pitcher_trade_role(section, selected_player)
        if selected_role == "SP":
            return "SP" in candidate.eligible_positions
        if selected_role == "RP":
            return "RP" in candidate.eligible_positions
        if selected_role == "P":
            return any(role in {"SP", "RP", "P"} for role in candidate.eligible_positions)
        return bool(set(selected_player.eligible_positions) & set(candidate.eligible_positions))
    return bool(set(selected_player.eligible_positions) & set(candidate.eligible_positions))


def _selected_pitcher_trade_role(section: dict[str, object], selected_player) -> str | None:
    for row in section.get("current_lineup_rows", ()):
        if normalize_name(str(row.get("player", ""))) != selected_player.normalized_name:
            continue
        slot = canonicalize_slot(str(row.get("slot", "")))
        if slot in {"SP", "RP", "P"}:
            return slot
    selected_roles = {position for position in selected_player.eligible_positions if position in {"SP", "RP", "P"}}
    if "SP" in selected_roles and "RP" not in selected_roles:
        return "SP"
    if "RP" in selected_roles and "SP" not in selected_roles:
        return "RP"
    if "P" in selected_roles:
        return "P"
    return None


def _find_player_by_name(players: list, player_name: str):
    normalized_target = normalize_name(player_name)
    for player in players:
        if player.normalized_name == normalized_target:
            return player
    return None


def _coerce_transaction_names(
    single_name: str | None,
    multiple_names: list[str] | tuple[str, ...] | None,
) -> tuple[str, ...]:
    if multiple_names is not None:
        names = tuple(str(name).strip() for name in multiple_names if str(name).strip())
    elif single_name is not None and str(single_name).strip():
        names = (str(single_name).strip(),)
    else:
        names = ()
    if not names:
        raise DataValidationError("Transaction Impact requires at least one add player and one drop player.")
    if len({normalize_name(name) for name in names}) != len(names):
        raise DataValidationError("Transaction Impact does not allow duplicate players on the same side of the swap.")
    return names


def _resolve_transaction_players(players: list, names: tuple[str, ...], *, missing_message: str) -> list:
    resolved = []
    for name in names:
        player = _find_player_by_name(players, name)
        if player is None:
            raise DataValidationError(f"{name} {missing_message}")
        resolved.append(player)
    return resolved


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
