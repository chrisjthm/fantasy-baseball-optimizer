from fantasy_optimizer.yahoo_owned_players import (
    build_players_url,
    extract_players_from_response_json,
    parse_players_curl_command,
    to_tsv_rows,
)


def test_extract_players_from_response_json_reads_owner_and_positions():
    payload = {
        "content": """
        <section id="players-table-wrapper"><div class="players"><div id="players-table">
        <table><tbody>
          <tr>
            <td></td>
            <td></td>
            <td class="Alt Ta-start player Bdrend">
              <div>
                <a class="Nowrap name F-link playernote" data-ys-playerid="9877" title="Aaron Judge">Aaron Judge</a>
                <span class="Fz-xxs">NYY - LF,CF,RF</span>
              </div>
            </td>
            <td></td>
            <td class="Alt Ta-start Nowrap Bdrend"><div><a href="/b1/1225/8">Put It On The Board</a></div></td>
          </tr>
        </tbody></table>
        </div></div></section>
        """
    }

    players = extract_players_from_response_json(payload)

    assert len(players) == 1
    assert players[0].name == "Aaron Judge"
    assert players[0].positions == "LF,CF,RF"
    assert players[0].owner_team == "Put It On The Board"
    assert players[0].owner_team_id == "8"


def test_to_tsv_rows_includes_expected_columns():
    payload = {
        "content": """
        <section id="players-table-wrapper"><div class="players"><div id="players-table">
        <table><tbody>
          <tr>
            <td></td><td></td>
            <td><a class="Nowrap name F-link playernote" data-ys-playerid="1" title="A">A</a><span class="Fz-xxs">NYM - 2B</span></td>
            <td></td>
            <td><div><a href="/b1/1225/3">Team A</a></div></td>
          </tr>
        </tbody></table>
        </div></div></section>
        """
    }

    rows = to_tsv_rows(extract_players_from_response_json(payload))

    assert rows[0] == ["Player", "Positions", "Owner Team", "Owner Team ID", "MLB Team", "Player ID"]
    assert rows[1] == ["A", "2B", "Team A", "3", "NYM", "1"]


def test_parse_players_curl_command_detects_seed_request_query():
    request = parse_players_curl_command(
        "curl 'https://baseball.fantasysports.yahoo.com/b1/1225/players?pos=P&sort=OR&sdir=1&status=A&eteam=ALL&fteam=NONE&stat1=S_S_2025&jsenabled=1' "
        "-H 'Cookie: abc=123'"
    )

    assert request.seed_pos == "P"
    assert request.seed_status == "A"
    assert request.headers == {"Cookie": "abc=123"}


def test_build_players_url_rewrites_pos_status_and_count_from_any_seed_request():
    seed_url = (
        "https://baseball.fantasysports.yahoo.com/b1/1225/players?"
        "pos=B&sort=OR&sdir=1&status=T&eteam=ALL&fteam=NONE&stat1=S_S_2025&jsenabled=1"
    )

    rewritten = build_players_url(seed_url, pos="P", status="T", count=50)

    assert "pos=P" in rewritten
    assert "status=T" in rewritten
    assert "count=50" in rewritten
    assert "sort=OR" in rewritten
