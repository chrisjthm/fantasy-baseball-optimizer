from fantasy_optimizer.cli import main


def test_player_pool_available_requires_taken_hitters(tmp_path, capsys):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter A\t600\t500\t140\t80\t25\t2\t20\t75\t10\t60\t0.280\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter A\t1B\n", encoding="utf-8")
    lineup_path = tmp_path / "lineup.yaml"
    lineup_path.write_text("1B: Starter A\n", encoding="utf-8")
    weights_path = tmp_path / "weights.yaml"
    weights_path.write_text("weights:\n  HR: 1.0\n", encoding="utf-8")

    exit_code = main(
        [
            "--hitters",
            str(hitters_path),
            "--roster",
            str(roster_path),
            "--lineup",
            str(lineup_path),
            "--weights",
            str(weights_path),
            "--player-pool",
            "available",
        ]
    )

    assert exit_code == 2
    assert "--player-pool available requires --taken-hitters" in capsys.readouterr().err
