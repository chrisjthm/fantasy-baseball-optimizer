from pathlib import Path

from fantasy_optimizer.fangraphs_projections import (
    FangraphsProjectionConfig,
    dedupe_rows,
    parse_total_results,
    refresh_fangraphs_projections,
    write_projection_tsv,
)


def test_parse_total_results():
    assert parse_total_results("1 - 30 of 689 results") == 689
    assert parse_total_results("No result summary here") is None


def test_dedupe_rows_preserves_order():
    rows = [["1", "Aaron Judge"], ["2", "Bobby Witt Jr."], ["1", "Aaron Judge"]]
    assert dedupe_rows(rows) == [["1", "Aaron Judge"], ["2", "Bobby Witt Jr."]]


def test_write_projection_tsv(tmp_path):
    output_path = tmp_path / "hitters.tsv"
    write_projection_tsv(output_path, ["#", "Name", "Team"], [["1", "Aaron Judge", "NYY"]])
    assert output_path.read_text(encoding="utf-8") == "#\tName\tTeam\n1\tAaron Judge\tNYY\n"


def test_refresh_fangraphs_projections_writes_both_outputs(tmp_path):
    config = FangraphsProjectionConfig(
        headless=True,
        hitter_output=str(tmp_path / "hitters.tsv"),
        pitcher_output=str(tmp_path / "pitchers.tsv"),
    )

    class FakeSession:
        def __init__(self, passed_config):
            self.config = passed_config

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return None

        def scrape_table(self, url: str, *, max_pages: int):
            assert max_pages == config.max_pages
            if "stats=bat" in url:
                return ["#", "Name", "Team", "PA", "AB", "H"], [["1", "Aaron Judge", "NYY", "638", "518", "149"]]
            return ["#", "Name", "Team", "IP", "W", "ER", "WHIP"], [["1", "Tarik Skubal", "DET", "188.0", "14", "57", "0.97"]]

    outputs = refresh_fangraphs_projections(config, session_factory=FakeSession)

    assert outputs["hitters_output"] == str(tmp_path / "hitters.tsv")
    assert outputs["pitchers_output"] == str(tmp_path / "pitchers.tsv")
    assert "Aaron Judge" in Path(outputs["hitters_output"]).read_text(encoding="utf-8")
    assert "Tarik Skubal" in Path(outputs["pitchers_output"]).read_text(encoding="utf-8")
