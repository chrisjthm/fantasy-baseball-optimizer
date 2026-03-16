from fantasy_optimizer.yahoo_positions import merge_players, parse_yahoo_fantasy_players_xml


SAMPLE_XML = """\
<fantasy_content xml:lang="en-US" yahoo:uri="http://example.test" time="1ms" copyright="test" refresh_rate="30">
  <leagues count="1">
    <league>
      <players count="2">
        <player>
          <player_key>469.p.8875</player_key>
          <player_id>8875</player_id>
          <name>
            <full>Bryce Harper</full>
          </name>
          <editorial_team_abbr>PHI</editorial_team_abbr>
          <display_position>1B</display_position>
          <eligible_positions>
            <position>1B</position>
            <position>Util</position>
          </eligible_positions>
        </player>
        <player>
          <player_key>469.p.9999</player_key>
          <player_id>9999</player_id>
          <name>
            <full>Chase Jaworsky</full>
          </name>
          <editorial_team_abbr>MIA</editorial_team_abbr>
          <display_position>2B,SS</display_position>
          <eligible_positions>
            <position>2B</position>
            <position>SS</position>
            <position>Util</position>
          </eligible_positions>
        </player>
      </players>
    </league>
  </leagues>
</fantasy_content>
"""


def test_parse_yahoo_fantasy_players_xml_extracts_name_team_and_positions():
    players = parse_yahoo_fantasy_players_xml(SAMPLE_XML)

    assert len(players) == 2
    assert players[0].name == "Bryce Harper"
    assert players[0].team == "PHI"
    assert players[0].eligible_positions == ("1B", "UTIL")
    assert players[1].display_position == "2B,SS"


def test_merge_players_combines_positions_by_player_id():
    first = parse_yahoo_fantasy_players_xml(SAMPLE_XML)[0]
    duplicate = type(first)(
        player_id="8875",
        name="Bryce Harper",
        team="PHI",
        display_position="1B",
        eligible_positions=("UTIL", "OF"),
    )

    merged = merge_players([first, duplicate])

    assert len(merged) == 1
    assert merged[0].eligible_positions == ("1B", "UTIL", "OF")


def test_parse_yahoo_fantasy_players_xml_supports_default_namespace():
    xml_with_namespace = """\
    <fantasy_content xmlns="http://fantasysports.yahooapis.com/fantasy/v2/base.rng" xml:lang="en-US">
      <leagues count="1">
        <league>
          <players count="1">
            <player>
              <player_id>8875</player_id>
              <name><full>Bryce Harper</full></name>
              <editorial_team_abbr>PHI</editorial_team_abbr>
              <display_position>1B</display_position>
              <eligible_positions>
                <position>1B</position>
                <position>Util</position>
              </eligible_positions>
            </player>
          </players>
        </league>
      </leagues>
    </fantasy_content>
    """

    players = parse_yahoo_fantasy_players_xml(xml_with_namespace)

    assert len(players) == 1
    assert players[0].name == "Bryce Harper"
