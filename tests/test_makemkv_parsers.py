import pytest

from bdrip.backends.makemkv import key_problem, parse_info, parse_robot, split_line
from bdrip.errors import MakeMKVKeyError


def test_split_line_handles_quoted_commas():
    tag, fields = split_line('TINFO:0,30,0,"Movie - 24 chapter(s) , 31.4 GB"')
    assert tag == "TINFO"
    assert fields == ["0", "30", "0", "Movie - 24 chapter(s) , 31.4 GB"]


def test_split_line_rejects_noise():
    assert split_line("random text") is None
    assert split_line("") is None


def test_parse_info_movie(fixture):
    disc = parse_info(fixture("makemkv_info_movie.txt"), "/dev/sr0")
    assert disc.backend == "makemkv"
    assert disc.name == "Example Movie"
    assert disc.volume_id == "EXAMPLE_MOVIE_2010"
    assert [t.number for t in disc.titles] == [1, 2, 3]
    main = disc.titles[0]
    assert main.id == "0"
    assert main.playlist == "00800.mpls"
    assert main.duration == 7827
    assert main.chapters == 24
    assert main.size_bytes == 33719083008 and not main.size_is_estimate
    assert main.clips == ("55",)
    assert [s.kind for s in main.streams] == ["video", "audio", "audio", "audio", "subtitle", "subtitle"]
    assert [s.language for s in main.streams_of("audio")] == ["eng", "eng", "fra"]
    assert main.streams_of("audio")[0].description == "TrueHD 7.1"
    assert main.streams_of("audio")[0].channels == 8
    assert main.streams[0].resolution == "1920x1080"
    assert main.count("subtitle") == 2


def test_parse_info_expired_key(fixture):
    with pytest.raises(MakeMKVKeyError) as exc:
        parse_info(fixture("makemkv_info_expired.txt"), "/dev/sr0")
    assert "Evaluation period has expired" in str(exc.value)
    assert "does not manage MakeMKV keys" in exc.value.hint


def test_key_problem_ignores_normal_messages(fixture):
    robot = parse_robot(fixture("makemkv_probe_ok.txt"))
    assert key_problem(robot.messages) is None
    assert robot.messages[0].code == 1005


@pytest.mark.parametrize("text", [
    "This application version is too old. Please download the latest version",
    "The program can't be used because the registration key has expired",
])
def test_key_problem_by_text(text):
    robot = parse_robot(f'MSG:9999,0,0,"{text}","{text}"')
    assert key_problem(robot.messages) == text
