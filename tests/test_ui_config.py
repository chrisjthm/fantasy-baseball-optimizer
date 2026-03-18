from fantasy_optimizer.ui_config import load_text_file, load_yaml_mapping, save_text_file, save_yaml_mapping


def test_yaml_round_trip(tmp_path):
    path = tmp_path / "config.yaml"
    data = {"hitters": {"weights": {"HR": 1.0}}, "pitchers": {"weights": {"K": 1.0}}}

    save_yaml_mapping(path, data)
    loaded = load_yaml_mapping(path)

    assert loaded == data


def test_text_round_trip(tmp_path):
    path = tmp_path / "notes.txt"
    save_text_file(path, "hello")

    assert load_text_file(path) == "hello"
