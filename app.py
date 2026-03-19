from __future__ import annotations

from pathlib import Path

import streamlit as st
import yaml

from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.report import (
    format_best_fit_markdown,
    format_baseline_score_comparison_markdown_table,
    format_player_markdown_table,
    format_recommendations_markdown_table,
    format_strength_chart,
    format_totals_markdown_table,
    pick_best_fit_recommendation,
)
from fantasy_optimizer.services import (
    AnalysisRequest,
    LineupGenerationRequest,
    ProjectionRefreshRequest,
    RefreshRequest,
    TransactionImpactResult,
    analyze_transaction_impact,
    bootstrap_yahoo_login,
    generate_lineup_from_team,
    refresh_projection_prereqs,
    refresh_yahoo_prereqs,
    run_analysis,
)
from fantasy_optimizer.fangraphs_projections import FangraphsScrapeError
from fantasy_optimizer.ui_config import load_text_file, load_yaml_mapping, save_text_file, save_yaml_mapping
from fantasy_optimizer.yahoo_browser import YahooSessionError


YAHOO_CONFIG_PATH = "config/yahoo_browser.yaml"
LINEUP_CONFIG_PATH = "config/current_lineup.yaml"
OBJECTIVE_CONFIG_PATH = "config/objective.yaml"


def main() -> None:
    st.set_page_config(
        page_title="Fantasy Baseball Optimizer",
        page_icon="ballot_box_with_check",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    _inject_styles()
    _initialize_state()

    overview_col, pulse_col = st.columns([1.8, 1.2], gap="large")
    with overview_col:
        _render_workflow_overview()
    with pulse_col:
        _render_readiness_panel()

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    top_left, top_right = st.columns([1.25, 1.0], gap="large")
    with top_left:
        _yahoo_section()
    with top_right:
        _config_section()

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    _transaction_impact_section()

    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

    _analysis_section()


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

        :root {
          --bg: #f3efe4;
          --surface: rgba(255, 252, 246, 0.82);
          --surface-strong: #fffaf0;
          --ink: #1f2933;
          --muted: #5c6b73;
          --accent: #0f766e;
          --accent-soft: #d7f0e8;
          --accent-warm: #c46c2b;
          --line: rgba(31, 41, 51, 0.12);
          --shadow: 0 18px 48px rgba(32, 47, 54, 0.10);
          --radius: 22px;
        }

        .stApp {
          background:
            radial-gradient(circle at top left, rgba(15,118,110,0.10), transparent 34%),
            radial-gradient(circle at top right, rgba(196,108,43,0.12), transparent 26%),
            linear-gradient(180deg, #f7f2e8 0%, #f3efe4 100%);
          color: var(--ink);
        }

        .block-container {
          padding-top: 1.4rem;
          padding-bottom: 3rem;
        }

        h1, h2, h3 {
          font-family: "Fraunces", serif;
          letter-spacing: -0.02em;
          color: #13202a;
        }

        .stMarkdown, .stText, .stAlert, p, li, label, .stButton button, .stDownloadButton button {
          font-family: "IBM Plex Sans", sans-serif;
        }

        .section-divider {
          height: 1px;
          margin: 1.35rem 0;
          background: linear-gradient(90deg, transparent, rgba(31,41,51,0.14), transparent);
        }

        .panel {
          padding: 1.15rem 1.2rem;
          border-radius: var(--radius);
          background: var(--surface);
          border: 1px solid rgba(255,255,255,0.55);
          box-shadow: var(--shadow);
          backdrop-filter: blur(6px);
        }

        .panel h3 {
          margin-top: 0;
          margin-bottom: 0.35rem;
        }

        .panel p {
          color: var(--muted);
          margin-bottom: 0;
        }

        .workflow-grid {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: 0.8rem;
        }

        .workflow-card {
          padding: 1rem;
          border-radius: 18px;
          background: rgba(255,255,255,0.68);
          border: 1px solid rgba(31,41,51,0.08);
        }

        .workflow-step {
          color: var(--accent-warm);
          font-size: 0.76rem;
          text-transform: uppercase;
          letter-spacing: 0.12em;
          font-weight: 700;
        }

        .workflow-card strong {
          display: block;
          margin: 0.25rem 0 0.35rem 0;
          color: var(--ink);
        }

        .workflow-card p {
          margin: 0;
          color: var(--muted);
          font-size: 0.92rem;
        }

        .readiness-list {
          display: grid;
          gap: 0.65rem;
          margin-top: 0.85rem;
        }

        .readiness-row {
          display: flex;
          justify-content: space-between;
          align-items: center;
          padding: 0.75rem 0.85rem;
          border-radius: 16px;
          background: rgba(255,255,255,0.7);
          border: 1px solid rgba(31,41,51,0.08);
          gap: 0.75rem;
        }

        .readiness-row span {
          color: var(--muted);
          font-size: 0.92rem;
        }

        .pill {
          display: inline-flex;
          align-items: center;
          padding: 0.28rem 0.7rem;
          border-radius: 999px;
          font-size: 0.78rem;
          font-weight: 700;
          letter-spacing: 0.04em;
        }

        .pill.ready {
          color: #0f5132;
          background: #d7f0e8;
        }

        .pill.missing {
          color: #8a4b17;
          background: #f8e3d0;
        }

        .section-title {
          margin-bottom: 0.35rem;
        }

        .section-caption {
          color: var(--muted);
          margin-bottom: 1rem;
        }

        .result-shell {
          padding: 1rem 1.1rem;
          border-radius: 20px;
          background: rgba(255,255,255,0.72);
          border: 1px solid rgba(31,41,51,0.08);
          margin-bottom: 1rem;
        }

        .result-kicker {
          color: var(--accent);
          text-transform: uppercase;
          letter-spacing: 0.12em;
          font-size: 0.76rem;
          font-weight: 700;
          margin-bottom: 0.35rem;
        }

        .stTabs [data-baseweb="tab-list"] {
          gap: 0.5rem;
        }

        .stTabs [data-baseweb="tab"] {
          border-radius: 999px;
          background: rgba(255,255,255,0.68);
          border: 1px solid rgba(31,41,51,0.08);
          padding: 0.4rem 1rem;
          height: auto;
          color: var(--ink) !important;
        }

        .stTabs [aria-selected="true"] {
          background: rgba(15,118,110,0.14) !important;
          border-color: rgba(15,118,110,0.22) !important;
          color: #10222c !important;
        }

        .stButton button, .stDownloadButton button {
          border-radius: 14px;
          border: 1px solid rgba(19, 32, 42, 0.12);
          background: linear-gradient(180deg, #f7f1e5, #efe6d7);
          color: #13202a !important;
          padding: 0.65rem 1rem;
          font-weight: 600;
        }

        .stButton button:hover, .stDownloadButton button:hover {
          border-color: rgba(19, 32, 42, 0.18);
          color: #13202a !important;
          background: linear-gradient(180deg, #fbf7ef, #f1e9db);
        }

        label, .stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
          color: #13202a !important;
        }

        div[data-testid="stToggle"] label,
        div[data-testid="stToggle"] label *,
        div[data-testid="stWidgetLabel"],
        div[data-testid="stWidgetLabel"] *,
        div[data-testid="stToggle"] p,
        div[data-testid="stToggle"] span {
          color: #13202a !important;
        }

        div[data-testid="stToggle"] [data-baseweb="switch"] > div {
          background: #d7ddd8 !important;
        }

        div[data-testid="stToggle"] input:checked + div,
        div[data-testid="stToggle"] [aria-checked="true"] {
          background: #7fb8ab !important;
        }

        div[data-testid="stFormSubmitButton"] button {
          background: linear-gradient(180deg, #f0e6d5, #e6d8c2) !important;
          color: #13202a !important;
          border-color: rgba(19, 32, 42, 0.16) !important;
        }

        div[data-testid="stMetric"] {
          background: rgba(255,255,255,0.72);
          border: 1px solid rgba(31,41,51,0.08);
          padding: 0.9rem 1rem;
          border-radius: 18px;
        }

        div[data-testid="stMetric"] label,
        div[data-testid="stMetric"] [data-testid="stMetricLabel"],
        div[data-testid="stMetric"] [data-testid="stMetricValue"],
        div[data-testid="stMetric"] [data-testid="stMetricDelta"] {
          color: #13202a !important;
        }

        div[data-testid="stMetric"] [data-testid="stMetricLabel"] p,
        div[data-testid="stMetric"] [data-testid="stMetricValue"] div,
        div[data-testid="stMetric"] [data-testid="stMetricValue"] p {
          color: #13202a !important;
        }

        [data-testid="stAlert"] {
          border-radius: 16px;
        }

        [data-testid="stAlert"] * {
          color: #173122 !important;
        }

        [data-testid="stAlert"][kind="success"] {
          background: #dff3e7 !important;
          border: 1px solid #b7dfc5 !important;
        }

        [data-testid="stAlert"][kind="info"] {
          background: #edf4f7 !important;
          border: 1px solid #d2e1e8 !important;
        }

        .stTextArea textarea, .stTextInput input, .stNumberInput input, .stSelectbox div[data-baseweb="select"] > div {
          border-radius: 14px !important;
        }
        @media (max-width: 980px) {
          .workflow-grid {
            grid-template-columns: 1fr;
          }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _initialize_state() -> None:
    if "lineup_text" not in st.session_state:
        st.session_state["lineup_text"] = load_text_file(LINEUP_CONFIG_PATH)
    if "objective_text" not in st.session_state:
        st.session_state["objective_text"] = load_text_file(OBJECTIVE_CONFIG_PATH)
    if "team_name_override" not in st.session_state:
        yahoo_config = load_yaml_mapping(YAHOO_CONFIG_PATH)
        st.session_state["team_name_override"] = (
            yahoo_config.get("yahoo", {}).get("team_name", "") if isinstance(yahoo_config.get("yahoo"), dict) else ""
        )
    st.session_state.setdefault("analysis_result", None)
    st.session_state.setdefault("refresh_result", None)
    st.session_state.setdefault("projection_refresh_result", None)
    st.session_state.setdefault("fangraphs_headless", False)


def _render_workflow_overview() -> None:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown('<h3 class="section-title">Weekly workflow</h3>', unsafe_allow_html=True)
    st.markdown(
        '<p class="section-caption">The app keeps the existing local-file workflow, but makes the path from Yahoo refresh to recommendation review much smoother.</p>',
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class="workflow-grid">
          <div class="workflow-card">
            <div class="workflow-step">Step 1</div>
            <strong>Connect Yahoo</strong>
            <p>Use the dedicated browser profile once, then reuse it for future refreshes.</p>
          </div>
          <div class="workflow-card">
            <div class="workflow-step">Step 2</div>
            <strong>Refresh League Data</strong>
            <p>Update eligibility and ownership TSVs without copying cURL requests.</p>
          </div>
          <div class="workflow-card">
            <div class="workflow-step">Step 3</div>
            <strong>Tune Strategy</strong>
            <p>Edit your lineup snapshot and category weights directly inside the app.</p>
          </div>
          <div class="workflow-card">
            <div class="workflow-step">Step 4</div>
            <strong>Run Analysis</strong>
            <p>Explore hitter, pitcher, or combined recommendations and export markdown if needed.</p>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)


def _render_readiness_panel() -> None:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown('<h3 class="section-title">Data readiness</h3>', unsafe_allow_html=True)
    st.markdown(
        '<p class="section-caption">A quick pulse check for the core files the optimizer relies on.</p>',
        unsafe_allow_html=True,
    )

    checks = [
        ("Yahoo eligibility", "yahoo_position_eligibility.tsv"),
        ("Taken batters", "all_taken_batters.tsv"),
        ("Taken pitchers", "all_taken_pitchers.tsv"),
        ("Hitter projections", "hitter_projections_thebatx.tsv"),
        ("Pitcher projections", "pitcher_projections_atc.tsv"),
        ("Lineup config", LINEUP_CONFIG_PATH),
        ("Objective config", OBJECTIVE_CONFIG_PATH),
    ]
    rows = []
    for label, path in checks:
        exists = Path(path).exists()
        status_class = "ready" if exists else "missing"
        status_text = "Ready" if exists else "Missing"
        rows.append(
            f'<div class="readiness-row"><span>{label}</span><span class="pill {status_class}">{status_text}</span></div>'
        )
    st.markdown(f'<div class="readiness-list">{"".join(rows)}</div>', unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


def _yahoo_section() -> None:
    config = load_yaml_mapping(YAHOO_CONFIG_PATH)
    browser = config.get("browser", {})
    yahoo = config.get("yahoo", {})

    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown("## Data Sync")
    st.caption("Refresh Yahoo roster data and FanGraphs projections without leaving the app.")

    info_left, info_right = st.columns(2, gap="medium")
    with info_left:
        st.metric("League ID", str(yahoo.get("league_id", "Not set")))
        st.caption(f"Profile path: `{browser.get('user_data_dir', 'Not set')}`")
    with info_right:
        st.metric("Team Name", str(yahoo.get("team_name", "Not set")))
        st.caption(f"Browser channel: `{browser.get('channel', 'chromium')}`")

    button_left, button_mid, button_right = st.columns(3, gap="medium")
    with button_left:
        if st.button("Bootstrap/Login Yahoo Profile", use_container_width=True):
            _run_with_feedback(
                "Dedicated Yahoo browser profile launched. Log in there if needed, then return here to refresh data.",
                lambda: bootstrap_yahoo_login(
                    RefreshRequest(
                        config_path=YAHOO_CONFIG_PATH,
                        overrides={"wait_for_confirmation": False},
                    )
                ),
            )
    with button_mid:
        if st.button("Refresh Yahoo Data", use_container_width=True):
            try:
                with st.status("Starting Yahoo refresh...", expanded=True) as status:
                    result = refresh_yahoo_prereqs(
                        RefreshRequest(
                            config_path=YAHOO_CONFIG_PATH,
                            overrides={
                                "progress_callback": lambda message: status.update(label=message, state="running"),
                            },
                        )
                    )
                    status.update(label="Yahoo prerequisite files refreshed.", state="complete")
                st.success("Yahoo prerequisite files refreshed.")
                st.session_state["refresh_result"] = result
            except (DataValidationError, YahooSessionError, FangraphsScrapeError, FileNotFoundError, ValueError) as exc:
                st.error(str(exc))
    with button_right:
        if st.button("Refresh FanGraphs Projections", use_container_width=True):
            result = _run_with_feedback(
                "FanGraphs projection files refreshed.",
                lambda: refresh_projection_prereqs(
                    ProjectionRefreshRequest(headless=bool(st.session_state.get("fangraphs_headless", False)))
                ),
            )
            if result is not None:
                st.session_state["projection_refresh_result"] = result

    st.toggle(
        "Run FanGraphs refresh headlessly",
        key="fangraphs_headless",
        help="Leave this off if FanGraphs only loads reliably when the browser is visible.",
    )

    refresh_result = st.session_state.get("refresh_result")
    if refresh_result:
        st.markdown("### Latest refresh outputs")
        for label, path in refresh_result.outputs.items():
            st.markdown(f"- `{label}` -> `{path}`")

    projection_refresh_result = st.session_state.get("projection_refresh_result")
    if projection_refresh_result:
        st.markdown("### Latest projection refresh outputs")
        for label, path in projection_refresh_result.outputs.items():
            st.markdown(f"- `{label}` -> `{path}`")

    st.markdown("</div>", unsafe_allow_html=True)


def _config_section() -> None:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown("## Config Studio")
    st.caption("Review the lineup snapshot and objective YAML side by side, then save or regenerate from team ownership data.")

    lineup_tab, objective_tab, tools_tab = st.tabs(["Lineup YAML", "Objective YAML", "Roster Tools"])

    with lineup_tab:
        lineup_text = st.text_area(
            "config/current_lineup.yaml",
            value=st.session_state["lineup_text"],
            key="lineup_editor",
            height=380,
        )
        if st.button("Save Lineup Config", key="save_lineup_button"):
            _save_yaml_text(LINEUP_CONFIG_PATH, lineup_text, "Saved lineup config.")
            st.session_state["lineup_text"] = lineup_text

    with objective_tab:
        objective_text = st.text_area(
            "config/objective.yaml",
            value=st.session_state["objective_text"],
            key="objective_editor",
            height=380,
        )
        if st.button("Save Objective Config", key="save_objective_button"):
            _save_yaml_text(OBJECTIVE_CONFIG_PATH, objective_text, "Saved objective config.")
            st.session_state["objective_text"] = objective_text

    with tools_tab:
        st.markdown("#### Regenerate lineup from Yahoo ownership exports")
        st.caption("This rebuilds the lineup config from `all_taken_batters.tsv`, `all_taken_pitchers.tsv`, and `league_settings.tsv`.")
        team_name = st.text_input(
            "Yahoo team name",
            value=st.session_state["team_name_override"],
            key="team_name_input",
        )
        if st.button("Generate Lineup From Team", use_container_width=True):
            result = _run_with_feedback(
                "Lineup config regenerated from ownership data.",
                lambda: generate_lineup_from_team(
                    LineupGenerationRequest(
                        team_name=team_name,
                        lineup_config_path=LINEUP_CONFIG_PATH,
                    )
                ),
            )
            if result is not None:
                st.session_state["team_name_override"] = team_name
                st.session_state["lineup_text"] = load_text_file(LINEUP_CONFIG_PATH)
                st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)


def _analysis_section() -> None:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown("## Analysis Console")
    st.caption("Choose the run shape, control player-pool assumptions, and render the result inline before exporting.")

    with st.form("analysis_form", border=False):
        control_left, control_mid, control_right = st.columns(3, gap="large")
        with control_left:
            analysis_mode = st.selectbox("Analysis mode", ["hitters", "pitchers", "combined"], index=2)
            player_pool = st.selectbox("Player pool", ["all", "available"], index=1)
            top_n = st.slider("Top recommendations", min_value=3, max_value=20, value=10)
        with control_mid:
            include_two_player = st.toggle("Include two-player search", value=False)
            export_markdown = st.toggle("Export markdown report", value=True)
            export_csv = st.toggle("Export CSV bundle", value=False)
        with control_right:
            pitcher_sp_limit = st.number_input("Pitcher SP add limit", min_value=1, value=18, step=1)
            pitcher_rp_limit = st.number_input("Pitcher RP add limit", min_value=1, value=10, step=1)
            pitcher_drop_sp_limit = st.number_input("Pitcher SP drop limit", min_value=1, value=6, step=1)
            pitcher_drop_rp_limit = st.number_input("Pitcher RP drop limit", min_value=1, value=4, step=1)

        run_submitted = st.form_submit_button("Run Optimizer", use_container_width=True)

    if run_submitted:
        request = AnalysisRequest(
            analysis_mode=analysis_mode,
            hitters="hitter_projections_thebatx.tsv",
            roster="yahoo_position_eligibility.tsv",
            lineup=LINEUP_CONFIG_PATH,
            weights=OBJECTIVE_CONFIG_PATH,
            pitchers="pitcher_projections_atc.tsv",
            taken_hitters="all_taken_batters.tsv",
            taken_pitchers="all_taken_pitchers.tsv",
            player_pool=player_pool,
            top_n=top_n,
            include_two_player=include_two_player,
            pitcher_sp_limit=int(pitcher_sp_limit),
            pitcher_rp_limit=int(pitcher_rp_limit),
            pitcher_drop_sp_limit=int(pitcher_drop_sp_limit),
            pitcher_drop_rp_limit=int(pitcher_drop_rp_limit),
            export_markdown="output/ui_report.md" if export_markdown else None,
            export_csv="output/ui_recommendations.csv" if export_csv else None,
        )
        result = _run_with_feedback("Analysis complete.", lambda: run_analysis(request))
        if result is not None:
            st.session_state["analysis_result"] = result

    result = st.session_state.get("analysis_result")
    if not result:
        st.info("Run an analysis to populate inline results, exports, and recommendation tables.")
        st.markdown("</div>", unsafe_allow_html=True)
        return

    st.success("Latest analysis result loaded below.")

    if result.markdown_report:
        st.download_button(
            "Download markdown report",
            data=result.markdown_report,
            file_name="fantasy_optimizer_report.md",
            mime="text/markdown",
        )
    if result.exported_csv_paths:
        st.markdown("### Exported CSV files")
        for path in result.exported_csv_paths:
            st.markdown(f"- `{path}`")

    section_tabs = st.tabs([section["title"] for section in result.sections])
    for tab, section in zip(section_tabs, result.sections, strict=True):
        with tab:
            _render_section(section, top_n=10)

    with st.expander("Console output", expanded=False):
        st.code(result.console_output, language="text")

    with st.expander("Markdown report preview", expanded=False):
        st.markdown(result.markdown_report or "_No markdown generated for this run._")

    st.markdown("</div>", unsafe_allow_html=True)


def _transaction_impact_section() -> None:
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.markdown("## Transaction Impact")
    st.caption("Compare a manual add/drop move against your latest optimizer snapshot.")

    result = st.session_state.get("analysis_result")
    if not result:
        st.info("Run the optimizer once in Analysis Console to load the roster snapshot and available-player pool for this tool.")
        st.markdown("</div>", unsafe_allow_html=True)
        return

    section_tabs = st.tabs([section["title"] for section in result.sections])
    for tab, section in zip(section_tabs, result.sections, strict=True):
        with tab:
            _render_transaction_impact(section)

    st.markdown("</div>", unsafe_allow_html=True)


def _render_section(section: dict[str, object], *, top_n: int) -> None:
    categories = section["categories"]
    lower_is_better = section.get("lower_is_better", ())

    st.markdown('<div class="result-shell">', unsafe_allow_html=True)
    st.markdown(f'<div class="result-kicker">{section["title"]}</div>', unsafe_allow_html=True)
    summary_cols = st.columns(3, gap="medium")
    strength_scores = section["strength_scores"]
    strongest = max(strength_scores, key=strength_scores.get)
    weakest = min(strength_scores, key=strength_scores.get)
    best_fit = pick_best_fit_recommendation(
        section["one_player"],
        section["weights"],
        section["player_pool"],
        section["lineup_size"],
        categories=categories,
        lower_is_better=lower_is_better,
    )
    summary_cols[0].metric("Strongest category", f"{strongest} ({strength_scores[strongest]:+.2f})")
    summary_cols[1].metric("Softest category", f"{weakest} ({strength_scores[weakest]:+.2f})")
    summary_cols[2].metric("Top score", f"{section['one_player'][0].score:.4f}" if section["one_player"] else "None")
    st.markdown("</div>", unsafe_allow_html=True)

    overview_tab, lineup_tab, recommendations_tab, best_fit_tab = st.tabs(
        ["Overview", "Lineups", "Recommendations", "Best Fit"]
    )

    with overview_tab:
        overview_left, overview_right = st.columns([1.15, 0.85], gap="large")
        with overview_left:
            st.markdown("### Projected totals")
            st.markdown(format_totals_markdown_table(section["current_totals"], categories))
            if section.get("totals_note"):
                st.caption(str(section["totals_note"]))
            st.markdown("### Category summary")
            st.markdown(str(section["category_summary"]).replace("\n", "  \n"))
        with overview_right:
            st.markdown("### Category baseline visual")
            st.code(format_strength_chart(strength_scores, lower_is_better=lower_is_better), language="text")
            st.markdown("### Positional bottlenecks")
            for message in section["positional_bottlenecks"]:
                st.markdown(f"- {message}")

    with lineup_tab:
        lineup_left, lineup_right = st.columns(2, gap="large")
        with lineup_left:
            st.markdown("### Current lineup snapshot")
            st.markdown(format_player_markdown_table(section["current_lineup_rows"], categories))
        with lineup_right:
            if section.get("best_roster_lineup_rows") and section.get("best_roster_totals"):
                st.markdown("### Best lineup from current roster")
                st.markdown(format_player_markdown_table(section["best_roster_lineup_rows"], categories))
                st.markdown("### Best-roster totals")
                st.markdown(format_totals_markdown_table(section["best_roster_totals"], categories))
                if section.get("best_roster_totals_note"):
                    st.caption(str(section["best_roster_totals_note"]))
            else:
                st.info("No best-roster lineup was generated for this section.")

    with recommendations_tab:
        st.markdown("### Best one-player upgrades")
        st.markdown(
            format_recommendations_markdown_table(
                section["one_player"],
                top_n,
                categories,
                weights=section["weights"],
                player_pool=section["player_pool"],
                lineup_size=section["lineup_size"],
                lower_is_better=lower_is_better,
            )
        )
        if section["one_player"]:
            st.markdown("### Current vs top recommendation")
            st.markdown(
                format_baseline_score_comparison_markdown_table(
                    current_totals=section["current_totals"],
                    candidate_totals=section["one_player"][0].new_totals,
                    weights=section["weights"],
                    player_pool=section["player_pool"],
                    lineup_size=section["lineup_size"],
                    categories=categories,
                    lower_is_better=lower_is_better,
                )
            )
        if section["two_player"]:
            st.markdown("### Best two-player upgrades")
            st.markdown(
                format_recommendations_markdown_table(
                    section["two_player"],
                    top_n,
                    categories,
                    weights=section["weights"],
                    player_pool=section["player_pool"],
                    lineup_size=section["lineup_size"],
                    lower_is_better=lower_is_better,
                )
            )

    with best_fit_tab:
        st.markdown("### Best fit recommendation")
        st.markdown(
            format_best_fit_markdown(
                recommendation=best_fit,
                weights=section["weights"],
                player_pool=section["player_pool"],
                lineup_size=section["lineup_size"],
                current_totals=section["current_totals"],
                categories=categories,
                lower_is_better=lower_is_better,
            )
        )


def _render_transaction_impact(section: dict[str, object]) -> None:
    slug = str(section["slug"])
    available_players = list(section["available_players"])
    current_team_pool = list(section["current_team_pool"])

    if not current_team_pool:
        st.info("No current roster snapshot is available for this section yet.")
        return
    if not available_players:
        st.info("No available free agents were found for this section.")
        return

    added_key = f"transaction_add_{slug}"
    removed_key = f"transaction_remove_{slug}"
    result_key = f"transaction_result_{slug}"

    st.caption("Model a manual add/drop and see how it changes your per-category baseline scores.")
    with st.form(f"transaction_form_{slug}", border=False):
        add_col, drop_col = st.columns(2, gap="large")
        with add_col:
            st.selectbox(
                "Unowned player",
                options=[player.name for player in available_players],
                index=None,
                placeholder="Type to search free agents...",
                key=added_key,
                accept_new_options=True,
            )
        with drop_col:
            st.selectbox(
                "Owned player",
                options=[player.name for player in sorted(current_team_pool, key=lambda player: player.name)],
                index=None,
                placeholder="Choose someone from your roster snapshot...",
                key=removed_key,
            )
        submitted = st.form_submit_button("Analyze transaction", use_container_width=True)

    if submitted:
        added_player_name = st.session_state.get(added_key)
        removed_player_name = st.session_state.get(removed_key)
        if not added_player_name or not removed_player_name:
            st.error("Choose both an unowned player and an owned player to analyze the swap.")
        else:
            try:
                st.session_state[result_key] = analyze_transaction_impact(
                    section,
                    added_player_name=str(added_player_name),
                    removed_player_name=str(removed_player_name),
                )
            except DataValidationError as exc:
                st.error(str(exc))

    result = st.session_state.get(result_key)
    if result is None:
        return

    _render_transaction_result(section, result)


def _render_transaction_result(section: dict[str, object], result: TransactionImpactResult) -> None:
    categories = section["categories"]
    lower_is_better = section.get("lower_is_better", ())
    recommendation = _transaction_recommendation(result, categories)

    st.markdown(
        f"### {result.added_player_name} for {result.removed_player_name}"
    )
    verdict_fn = st.success if recommendation["decision"] == "Do It" else st.warning
    verdict_fn(
        f"{recommendation['decision']}: {recommendation['summary']}"
    )

    metric_cols = st.columns(3, gap="medium")
    metric_cols[0].metric("Objective score delta", f"{result.score:+.4f}")
    metric_cols[1].metric(
        "Baseline total delta",
        f"{sum(result.new_strength_scores.values()) - sum(result.current_strength_scores.values()):+.2f}",
    )
    metric_cols[2].metric(
        "Weakest-category delta",
        f"{min(result.new_strength_scores.values()) - min(result.current_strength_scores.values()):+.2f}",
    )

    st.markdown("### Per-category baseline score impact")
    st.markdown(
        format_baseline_score_comparison_markdown_table(
            current_totals=result.current_totals,
            candidate_totals=result.new_totals,
            weights=section["weights"],
            player_pool=section["player_pool"],
            lineup_size=section["lineup_size"],
            categories=categories,
            lower_is_better=lower_is_better,
        )
    )
    st.markdown("### Raw category delta")
    delta_lines = [
        "| Category | Delta |",
        "| --- | --- |",
        *[f"| {category} | {_format_transaction_delta(category, result.raw_deltas[category])} |" for category in categories],
    ]
    st.markdown("\n".join(delta_lines))
    st.markdown("### Resulting lineup")
    st.markdown(format_player_markdown_table(result.lineup_rows, categories))
    if result.benched_names:
        st.caption(f"Bench after swap: {', '.join(result.benched_names)}")


def _format_transaction_delta(category: str, value: float) -> str:
    if category in {"AVG", "ERA", "WHIP"}:
        return f"{value:+.3f}"
    return f"{value:+.1f}"


def _transaction_recommendation(
    result: TransactionImpactResult,
    categories: tuple[str, ...],
) -> dict[str, str]:
    improved = [category for category in categories if result.strength_score_changes[category] > 0]
    worsened = [category for category in categories if result.strength_score_changes[category] < 0]
    flat = [category for category in categories if result.strength_score_changes[category] == 0]
    baseline_total_delta = sum(result.new_strength_scores.values()) - sum(result.current_strength_scores.values())
    weakest_delta = min(result.new_strength_scores.values()) - min(result.current_strength_scores.values())

    if not worsened and baseline_total_delta > 0 and weakest_delta >= 0:
        summary = (
            "this swap improves or holds every category baseline score, which is the strongest signal that it raises your "
            "week-over-week chance to compete across the full matchup."
        )
        return {"decision": "Do It", "summary": summary}

    if baseline_total_delta > 0 and weakest_delta > 0 and len(improved) > len(worsened):
        worsened_text = ", ".join(worsened[:3])
        summary = (
            f"it improves your overall category profile and raises the floor of your weakest category, even though it gives "
            f"back some ground in {worsened_text}."
        )
        return {"decision": "Do It", "summary": summary}

    if baseline_total_delta <= 0 or weakest_delta < 0:
        worsened_text = ", ".join(worsened[:3]) if worsened else ", ".join(flat[:3]) or "multiple categories"
        summary = (
            f"it weakens your overall category outlook or lowers your weakest-category floor, so it likely hurts your "
            f"week-over-week chances despite any gains elsewhere. Watch {worsened_text}."
        )
        return {"decision": "Don't Do It", "summary": summary}

    worsened_text = ", ".join(worsened[:3]) if worsened else "your category floor"
    summary = (
        f"the gains are too mixed to clearly improve your full-category matchup odds, and the downside in {worsened_text} "
        "makes this a pass."
    )
    return {"decision": "Don't Do It", "summary": summary}


def _save_yaml_text(path: str, text: str, success_message: str) -> None:
    try:
        parsed = yaml.safe_load(text) or {}
        if not isinstance(parsed, dict):
            raise DataValidationError(f"{path} must contain a YAML mapping.")
        save_yaml_mapping(path, parsed)
        save_text_file(path, text)
        st.success(success_message)
    except (yaml.YAMLError, DataValidationError) as exc:
        st.error(str(exc))


def _run_with_feedback(success_message: str, fn):
    try:
        with st.spinner("Working..."):
            result = fn()
        st.success(success_message)
        return result
    except (DataValidationError, YahooSessionError, FangraphsScrapeError, FileNotFoundError, ValueError) as exc:
        st.error(str(exc))
        return None


if __name__ == "__main__":
    main()
