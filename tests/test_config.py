import pytest
from surfalindo.config import load_config, ConfigError

VALID = """
recipient: you@example.com
timezone: UTC
thresholds:
  min_wave_m: 0.6
  min_period_s: 4.0
  min_session_hours: 2
  horizon_days: 3
spots:
  - name: North Beach
    lat: 40.0
    lon: 1.0
    shore_normal_deg: 155
    confidence: high
    notes: Wants east swell.
"""


def test_loads_valid_config(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text(VALID)
    cfg = load_config(p)
    assert cfg.recipient == "you@example.com"
    assert cfg.thresholds.min_wave_m == 0.6
    assert len(cfg.spots) == 1
    assert cfg.spots[0].name == "North Beach"
    assert cfg.spots[0].notes == "Wants east swell."


def test_defaults_fill_in_missing_thresholds(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    cfg = load_config(p)
    assert cfg.thresholds.min_wave_m == 0.6
    assert cfg.thresholds.horizon_days == 3
    assert cfg.spots[0].confidence == "high"
    assert cfg.spots[0].notes == ""


def test_missing_file_is_actionable(tmp_path):
    with pytest.raises(ConfigError) as e:
        load_config(tmp_path / "nope.yaml")
    assert "spots.example.yaml" in str(e.value)


def test_rejects_empty_spot_list(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("recipient: you@example.com\nspots: []\n")
    with pytest.raises(ConfigError):
        load_config(p)


def test_rejects_out_of_range_bearing(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 400}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "shore_normal_deg" in str(e.value)


def test_config_is_frozen(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text(VALID)
    cfg = load_config(p)
    with pytest.raises(Exception):
        cfg.spots[0].name = "changed"


def test_rejects_unparseable_lat(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - {name: A, lat: "40.0 N", lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    msg = str(e.value)
    assert "A" in msg
    assert "lat" in msg


def test_rejects_non_mapping_spot_entry(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - "just a string, not a mapping"
""")
    with pytest.raises(ConfigError):
        load_config(p)


def test_rejects_invalid_timezone(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
timezone: Europe/Barcelona
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "Europe/Barcelona" in str(e.value)


def test_accepts_valid_timezone(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
timezone: Europe/Madrid
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    cfg = load_config(p)
    assert cfg.timezone == "Europe/Madrid"


def test_rejects_horizon_days_too_large(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  horizon_days: 30
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "horizon_days" in str(e.value)


def test_rejects_horizon_days_zero(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  horizon_days: 0
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError):
        load_config(p)


def test_accepts_horizon_days_eight(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  horizon_days: 8
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    cfg = load_config(p)
    assert cfg.thresholds.horizon_days == 8


def test_rejects_pipe_in_spot_name(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - {name: "Cala | Rock", lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "|" in str(e.value)


def test_rejects_duplicate_spot_names(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - {name: Beach, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
  - {name: Beach, lat: 41.0, lon: 2.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "Beach" in str(e.value)


def test_rejects_non_numeric_threshold(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  min_wave_m: "not a number"
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError):
        load_config(p)


def test_rejects_negative_min_wave_m(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  min_wave_m: -1
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError):
        load_config(p)


def test_daylight_only_false_loads_and_is_respected(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  daylight_only: false
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    cfg = load_config(p)
    assert cfg.thresholds.daylight_only is False


def test_rejects_negative_daylight_margin_min(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  daylight_margin_min: -5
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError):
        load_config(p)


# --- min_score: the quality gate -------------------------------------------


def test_min_score_parses_from_yaml(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  min_score: 65
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    cfg = load_config(p)
    assert cfg.thresholds.min_score == 65.0


def test_default_min_score_is_fifty(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    cfg = load_config(p)
    assert cfg.thresholds.min_score == 50.0


def test_rejects_min_score_above_hundred(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  min_score: 150
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError):
        load_config(p)


def test_rejects_negative_min_score(tmp_path):
    p = tmp_path / "spots.yaml"
    p.write_text("""
recipient: you@example.com
thresholds:
  min_score: -1
spots:
  - {name: A, lat: 40.0, lon: 1.0, shore_normal_deg: 155}
""")
    with pytest.raises(ConfigError):
        load_config(p)
