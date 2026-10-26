from pathlib import Path

import pytest

from bdrip import config, naming
from bdrip.errors import ConfigError
from bdrip.units import format_hms, format_size, parse_length

OUT = Path("/lib")


@pytest.mark.parametrize("text,title,year", [
    ("Movie (2010)", "Movie", 2010),
    ("  Spaced Out (1999) ", "Spaced Out", 1999),
    ("No Year", "No Year", None),
    ("2001: A Space Odyssey (1968)", "2001: A Space Odyssey", 1968),
])
def test_parse_name(text, title, year):
    m = naming.parse_name(text)
    assert (m.title, m.year) == (title, year)


@pytest.mark.parametrize("disc_name,volume,expected", [
    ("Example Movie", "EXAMPLE_MOVIE_2010", "Example Movie"),
    ("", "EXAMPLE_MOVIE_2010", "Example Movie (2010)"),
    ("", "SOME_FILM_BLURAY", "Some Film"),
    ("", "", "Unknown Disc"),
    ("Iron Man Disc 1", "IRON_MAN_D1", "Iron Man"),
    ("Some Show: Season 2 - Disc 3", "", "Some Show: Season 2"),
    ("Toy Story 3", "", "Toy Story 3"),
])
def test_suggest_name(disc_name, volume, expected):
    assert naming.suggest_name(disc_name, volume).name == expected


def test_movie_path_sanitises_and_keeps_dots():
    media = naming.parse_name("2001: A Space Odyssey (1968)")
    p = naming.movie_path(OUT, media, config.Config().movie_template)
    assert p == OUT / "2001 - A Space Odyssey (1968)" / "2001 - A Space Odyssey (1968).mkv"
    p = naming.movie_path(OUT, naming.parse_name("Mr. Smith (1939)"), "{name}/{name}")
    assert p.name == "Mr. Smith (1939).mkv"


def test_slash_in_title_does_not_create_directories():
    p = naming.movie_path(OUT, naming.MediaName("AC/DC Live", 1991), "{name}/{name}")
    assert p == OUT / "ACDC Live (1991)" / "ACDC Live (1991).mkv"


def test_multi_and_tv_paths():
    media = naming.MediaName("Show")
    cfg = config.Config()
    assert naming.multi_path(OUT, naming.MediaName("Movie", 2010), cfg.multi_template, 3) == \
        OUT / "Movie (2010)" / "Movie (2010) - t03.mkv"
    assert naming.tv_path(OUT, media, cfg.tv_template, 2, 5) == OUT / "Show" / "Season 02" / "Show - S02E05.mkv"


def test_bad_template():
    with pytest.raises(ConfigError):
        naming.render("{nope}", OUT, name="x")
    with pytest.raises(ConfigError):
        naming.render("../{name}", OUT, name="x")


@pytest.mark.parametrize("text,seconds", [
    ("20m", 1200), ("1h30m", 5400), ("90s", 90), ("1:30:00", 5400), ("600", 600), ("0", 0), (45, 45),
])
def test_parse_length(text, seconds):
    assert parse_length(text) == seconds


def test_parse_length_rejects_garbage():
    with pytest.raises(ValueError):
        parse_length("twenty")


def test_formatting():
    assert format_hms(7827) == "2:10:27"
    assert format_size(33719083008) == "33.7 GB"
    assert format_size(None) == "?"


def test_config_defaults_when_missing(tmp_path):
    cfg = config.load(tmp_path / "none.toml")
    assert cfg.backend == "auto"
    assert cfg.output_path == Path("~/Videos/Movies").expanduser()
    assert cfg.compress.quality == 21


def test_config_file_overrides(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('backend = "libbluray"\nmin_length = "30m"\n[compress]\nquality = 20\nencoder = "ffmpeg"\n')
    cfg = config.load(f)
    assert cfg.backend == "libbluray"
    assert cfg.min_length_seconds == 1800
    assert cfg.compress.quality == 20 and cfg.compress.encoder == "ffmpeg"
    assert cfg.compress.preset == "slow"


def test_default_config_text_parses_to_defaults(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text(config.DEFAULT_CONFIG_TOML)
    assert config.load(f) == config.Config()


@pytest.mark.parametrize("toml", [
    'backend = "vlc"', 'bogus = 1', 'eject = "yes"', 'min_length = "soon"', '[compress]\nencoder = "x"',
    'read_retries = -1', 'not toml',
])
def test_config_errors(tmp_path, toml):
    f = tmp_path / "config.toml"
    f.write_text(toml)
    with pytest.raises(ConfigError):
        config.load(f)
