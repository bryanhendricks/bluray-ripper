import pytest

from bdrip.backends.libbluray import (
    classify_ffmpeg_failure,
    decryption_problem,
    parse_bd_info,
    parse_bd_list_titles,
)
from bdrip.errors import DecryptionError, ReadError


def test_bd_list_titles_movie(fixture):
    titles = parse_bd_list_titles(fixture("bd_list_titles_movie.txt"), size_mbps=40)
    assert [t.number for t in titles] == [1, 2, 3, 4, 5]
    main = titles[0]
    assert main.playlist == "00800.mpls"
    assert main.id == "800"
    assert main.duration == 2 * 3600 + 10 * 60 + 27
    assert main.chapters == 24
    assert main.clips == ("00055",)
    assert (main.video_count, main.audio_count, main.subtitle_count) == (1, 4, 6)
    assert main.size_is_estimate and main.size_bytes == int(main.duration * 40e6 / 8)


def test_bd_list_titles_ignores_secondary_stream_counts():
    line = "index: 1 duration: 01:00:00 chapters: 1 angles: 1 clips: 1 (playlist: 00001.mpls) V:2 A:3 PG:1 IG:0 SV:9 SA:8"
    (t,) = parse_bd_list_titles(line)
    assert (t.video_count, t.audio_count) == (2, 3)


def test_bd_list_titles_tolerates_other_clip_formats():
    text = ("index: 1 duration: 01:00:00 chapters: 1 angles: 1 clips: 2 (playlist: 00001.mpls)\n"
            "\tclip: 1, clip id: 00010, duration 00:30:00\n"
            "\tclip: 2, 00011.m2ts\n")
    (t,) = parse_bd_list_titles(text)
    assert t.clips == ("00010", "00011")


def test_bd_list_titles_garbage_gives_nothing():
    assert parse_bd_list_titles("bd_open(/dev/sr0) failed\n") == []


def test_bd_info_ok(fixture):
    info = parse_bd_info(fixture("bd_info_ok.txt"))
    assert info.volume_id == "EXAMPLE_MOVIE_2010"
    assert info.disc_name == "Example Movie"
    assert info.aacs_detected and info.libaacs_detected and info.aacs_handled
    assert info.bdplus_detected is False
    assert decryption_problem(info) is None


def test_bd_info_aacs_failure_mentions_makemkv(fixture):
    err = decryption_problem(parse_bd_info(fixture("bd_info_aacs_fail.txt")))
    assert isinstance(err, DecryptionError)
    assert "isn't readable with the open-source stack" in str(err)
    assert "disc key" in str(err)
    assert "makemkv" in err.hint.lower()


def test_bd_info_without_libaacs(fixture):
    err = decryption_problem(parse_bd_info(fixture("bd_info_no_libaacs.txt")))
    assert isinstance(err, DecryptionError)
    assert "libaacs is not installed" in str(err)


def test_ffmpeg_aacs_failure(fixture):
    err = classify_ffmpeg_failure(fixture("ffmpeg_stderr_aacs.txt"), position=0)
    assert isinstance(err, DecryptionError)


def test_ffmpeg_read_error_reports_position(fixture):
    err = classify_ffmpeg_failure(fixture("ffmpeg_stderr_readerror.txt"), position=3723.4)
    assert isinstance(err, ReadError)
    assert err.position == "1:02:03"
    assert "1:02:03" in str(err)


@pytest.mark.parametrize("text", ["", "something odd happened"])
def test_ffmpeg_unknown_failure(text):
    err = classify_ffmpeg_failure(text, None)
    assert not isinstance(err, (ReadError, DecryptionError))
