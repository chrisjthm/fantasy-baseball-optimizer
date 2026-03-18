from fantasy_optimizer.services import AnalysisRequest, ProjectionRefreshRequest, refresh_projection_prereqs, run_analysis


def test_run_analysis_returns_structured_result(tmp_path):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t140\t80\t25\t2\t20\t75\t10\t60\t0.280\n"
        "Upgrade Bat\t620\t510\t150\t90\t30\t3\t28\t88\t12\t70\t0.294\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter Bat\t1B\nUpgrade Bat\t1B\n", encoding="utf-8")
    lineup_path = tmp_path / "lineup.yaml"
    lineup_path.write_text("1B: Starter Bat\n", encoding="utf-8")
    weights_path = tmp_path / "weights.yaml"
    weights_path.write_text("weights:\n  HR: 1.0\n", encoding="utf-8")
    markdown_path = tmp_path / "report.md"

    result = run_analysis(
        AnalysisRequest(
            analysis_mode="hitters",
            hitters=str(hitters_path),
            roster=str(roster_path),
            lineup=str(lineup_path),
            weights=str(weights_path),
            export_markdown=str(markdown_path),
            top_n=3,
        )
    )

    assert len(result.sections) == 1
    assert "Hitter Analysis" in result.console_output
    assert result.markdown_report is not None
    assert markdown_path.read_text(encoding="utf-8").startswith("# Fantasy Baseball Optimizer Report")


def test_refresh_projection_prereqs_returns_output_paths(tmp_path, monkeypatch):
    captured = {}

    def fake_refresh(config):
        captured["config"] = config
        return {
            "hitters_output": str(tmp_path / "hitters.tsv"),
            "pitchers_output": str(tmp_path / "pitchers.tsv"),
        }

    monkeypatch.setattr("fantasy_optimizer.services.refresh_fangraphs_projections", fake_refresh)

    result = refresh_projection_prereqs(
        ProjectionRefreshRequest(
            headless=False,
            hitter_output=str(tmp_path / "hitters.tsv"),
            pitcher_output=str(tmp_path / "pitchers.tsv"),
        )
    )

    assert result.outputs["hitters_output"].endswith("hitters.tsv")
    assert result.outputs["pitchers_output"].endswith("pitchers.tsv")
    assert captured["config"].headless is False
