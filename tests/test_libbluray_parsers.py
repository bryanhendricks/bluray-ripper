import pytest

from bdrip.backends.libbluray import (
    classify_ffmpeg_failure,
    decryption_problem,
    parse_bd_info,
    parse_bd_list_titles,
    parse_main_title,
)
from bdrip.errors import DecryptionError, ReadError
from bdrip.heuristics import detect_main_feature, play_all_numbers


# --- real captures: Iron Man (2008) disc 1, libbluray 1.4.1, no KEYDB.cfg ---

def test_real_bd_list_titles(fixture):
    text = fixture("real_ironman_bd_list_titles_all.txt")
    titles = parse_bd_list_titles(text, size_mbps=40)
    assert len(titles) == 97
    assert parse_main_title(text) == 11
    main = titles[10]
    assert (main.number, main.playlist, main.id) == (11, "00000.mpls", "0")
    assert main.duration == 2 * 3600 + 6 * 60 + 1
    assert (main.chapters, main.clip_count) == (15, 1)
    assert (main.count("video"), main.count("audio"), main.count("subtitle")) == (1, 3, 8)
    assert [s.language for s in main.streams_of("audio")] == ["eng", "fra", "spa"]
    assert [s.language for s in main.streams_of("subtitle")] == ["eng", "eng", "fra", "spa", "por", "eng", "fra", "spa"]
    assert main.clips == ()


def test_real_bd_list_titles_without_language_lines(fixture):
    titles = parse_bd_list_titles(fixture("real_ironman_bd_list_titles_nolang.txt"))
    assert len(titles) == 95
    assert all(not t.streams for t in titles)
    assert titles[10].count("audio") == 3


def test_real_disc_main_feature(fixture):
    text = fixture("real_ironman_bd_list_titles_all.txt")
    mf = detect_main_feature(parse_bd_list_titles(text), hint=parse_main_title(text))
    assert mf.title.number == 11 and not mf.ambiguous


def test_real_disc_play_all_extras_detected_by_duration(fixture):
    titles = parse_bd_list_titles(fixture("real_ironman_bd_list_titles_all.txt"))
    by_playlist = {t.playlist: t.number for t in titles}
    flagged = play_all_numbers(titles)
    # 00100 (23:56, 11 clips) plays extras 00101-00111; 00200 (47:04, 7 clips) plays 00201-00208
    assert by_playlist["00100.mpls"] in flagged
    assert by_playlist["00200.mpls"] in flagged
    assert by_playlist["00000.mpls"] not in flagged


def test_real_bd_info_without_keydb(fixture):
    info = parse_bd_info(fixture("real_ironman_bd_info.txt"))
    assert info.volume_id == "IRON_MAN_D1"
    assert info.disc_name == "Iron Man Disc 1"
    assert info.aacs_detected and info.libaacs_detected and info.aacs_handled is False
    assert info.aacs_reason == "AACS configuration file missing"
    assert info.aacs_error_code == -2
    assert info.bdplus_detected is False
    err = decryption_problem(info)
    assert isinstance(err, DecryptionError)
    assert "isn't readable with the open-source stack" in str(err)
    assert "KEYDB.cfg" in str(err)
    assert "makemkv" in err.hint.lower()


# --- format variants ---

def test_bd_list_titles_movie(fixture):
    titles = parse_bd_list_titles(fixture("bd_list_titles_movie.txt"), size_mbps=40)
    assert [t.number for t in titles] == [1, 2, 3, 4]
    main = titles[0]
    assert main.playlist == "00800.mpls" and main.id == "800"
    assert main.duration == 2 * 3600 + 10 * 60 + 27
    assert (main.video_count, main.audio_count, main.subtitle_count) == (1, 4, 6)
    assert main.size_is_estimate and main.size_bytes == int(main.duration * 40e6 / 8)


def test_bd_list_titles_ignores_secondary_stream_counts():
    line = "index: 1 duration: 01:00:00 chapters: 1 angles: 1 clips: 1 (playlist: 00001.mpls) V:2 A:3 PG:1 IG:0 SV:9 SA:8"
    (t,) = parse_bd_list_titles(line)
    assert (t.video_count, t.audio_count) == (2, 3)


def test_bd_list_titles_collects_clip_ids_if_a_build_prints_them():
    text = ("index: 1 duration: 01:00:00 chapters: 1 angles: 1 clips: 2 (playlist: 00001.mpls)\n"
            "\tclip: 1, clip id: 00010, duration 00:30:00\n"
            "\tclip: 2, 00011.m2ts\n")
    (t,) = parse_bd_list_titles(text)
    assert t.clips == ("00010", "00011")


def test_bd_list_titles_open_failure_gives_nothing(fixture):
    assert parse_bd_list_titles(fixture("bd_info_udf_fail.txt")) == []


def test_bd_info_aacs_failure_code_from_log(fixture):
    info = parse_bd_info(fixture("bd_info_aacs_fail.txt"))
    assert info.aacs_error_code == -3 and info.aacs_reason == "no matching processing key"
    err = decryption_problem(info)
    assert "processing key" in str(err)


def test_bd_info_without_libaacs(fixture):
    err = decryption_problem(parse_bd_info(fixture("bd_info_no_libaacs.txt")))
    assert isinstance(err, DecryptionError)
    assert "libaacs is not installed" in str(err)


def test_ffmpeg_aacs_failure(fixture):
    assert isinstance(classify_ffmpeg_failure(fixture("ffmpeg_stderr_aacs.txt"), position=0), DecryptionError)


def test_ffmpeg_read_error_reports_position(fixture):
    err = classify_ffmpeg_failure(fixture("ffmpeg_stderr_readerror.txt"), position=3723.4)
    assert isinstance(err, ReadError)
    assert err.position == "1:02:03"
    assert "1:02:03" in str(err)


@pytest.mark.parametrize("text", ["", "something odd happened"])
def test_ffmpeg_unknown_failure(text):
    err = classify_ffmpeg_failure(text, None)
    assert not isinstance(err, (ReadError, DecryptionError))
