import pytest

from bdrip.backends.makemkv import key_problem, parse_info, parse_robot, split_line
from bdrip.errors import MakeMKVKeyError
from bdrip.heuristics import detect_main_feature, play_all_numbers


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


def test_real_first_run_evaluation_offer_is_not_a_key_problem(fixture):
    # MakeMKV 2.0.0's first Blu-ray access prints MSG:5053 (offer to start the
    # 30-day evaluation) and MSG:5050 (days remaining); neither blocks the rip.
    text = fixture("real_ironman_makemkv_info.txt")
    assert key_problem(parse_robot(text).messages) is None
    disc = parse_info(text, "/dev/sr0")
    assert "MakeMKV: Evaluation version, 30 day(s) out of 30 remaining" in disc.notes


def test_real_ironman_makemkv_info(fixture):
    disc = parse_info(fixture("real_ironman_makemkv_info.txt"), "/dev/sr0")
    assert (disc.name, disc.volume_id, len(disc.titles)) == ("Iron Man Disc 1", "IRON_MAN_D1", 103)
    main = detect_main_feature(disc.titles, 1200)
    t = main.title
    assert (t.id, t.playlist, t.duration, t.chapters) == ("4", "00000.mpls", 7561, 15)
    assert t.size_bytes == 33442940928 and not t.size_is_estimate
    assert not main.ambiguous
    assert (t.count("video"), t.count("audio"), t.count("subtitle")) == (1, 4, 8)
    assert [s.language for s in t.streams if s.kind == "audio"] == ["eng", "eng", "fra", "spa"]
    # Playlists built from clips that MakeMKV also lists on their own.
    by_playlist = {x.playlist: x.number for x in disc.titles}
    assert {by_playlist["00100.mpls"], by_playlist["00200.mpls"]} <= play_all_numbers(disc.titles)
    assert by_playlist["00000.mpls"] not in play_all_numbers(disc.titles)


@pytest.mark.parametrize("text", [
    "Evaluation version, 12 day(s) out of 30 remaining",
    "Do you want to start evaluation period now?",
])
def test_evaluation_messages_by_text_are_not_key_problems(text):
    robot = parse_robot(f'MSG:9999,0,0,"{text}","{text}"')
    assert key_problem(robot.messages) is None


def test_real_forced_only_subtitles_are_derived(fixture):
    # MakeMKV lists a "(forced only)" copy of each subtitle track (flags 6144);
    # it often drops them while ripping, so they aren't expected in the output.
    disc = parse_info(fixture("real_ironman_makemkv_info.txt"), "/dev/sr0")
    extra = next(t for t in disc.titles if t.playlist == "00026.m2ts")
    subs = [s for s in extra.streams if s.kind == "subtitle"]
    assert len(subs) == 8
    assert [s.language for s in subs if s.derived] == ["eng", "fra", "spa", "por"]
    assert all(s.description.endswith("(forced only)") for s in subs if s.derived)
    assert extra.count("subtitle") == 4


def test_real_rip_output_progress_and_result(fixture, monkeypatch, tmp_path):
    from bdrip import proc
    from bdrip.backends.makemkv import MakeMKVBackend

    def fake_stream(args, on_line, *, idle_timeout=None, tail_lines=200):
        (tmp_path / "Iron Man Disc 1_t36.mkv").write_bytes(b"\0" * 64)
        for line in fixture("real_ironman_makemkv_mkv.txt").splitlines():
            on_line(line)
        return proc.Result(args, 0)

    monkeypatch.setattr(proc, "stream", fake_stream)
    disc = parse_info(fixture("real_ironman_makemkv_info.txt"), "/dev/sr0")
    title = next(t for t in disc.titles if t.id == "36")
    seen = []
    out = MakeMKVBackend().rip(disc, title, tmp_path, lambda frac, stage: seen.append(frac))
    assert out.name == "Iron Man Disc 1_t36.mkv"
    # Only the saving pass is reported, so progress never goes backwards.
    assert seen and seen == sorted(seen) and seen[-1] > 0.99


def test_truncated_scan_is_reported(fixture):
    text = fixture("real_ironman_makemkv_info.txt")
    cut = text[: text.index("TINFO:50,")]
    disc = parse_info(cut, "/dev/sr0")
    assert len(disc.titles) == 50
    assert any("announced 103 titles but listed only 50" in n for n in disc.notes)


def test_rip_reports_lost_drive(monkeypatch, tmp_path, fixture):
    # Seen on the real drive when USB dropped out mid-rip and the retry found no drive.
    from bdrip import proc
    from bdrip.backends.makemkv import MakeMKVBackend
    from bdrip.errors import NoDiscError

    lines = [
        'MSG:1005,0,1,"MakeMKV v2.0.0 linux(x64-release) started","%1 started","x"',
        'MSG:5042,0,0,"The program can\'t find any usable optical drives.","x"',
        'MSG:2024,16777216,1,"Unknown device - \'/dev/sr0\'","x","/dev/sr0"',
        'MSG:5010,0,0,"Failed to open disc","Failed to open disc"',
    ]

    def fake_stream(args, on_line, *, idle_timeout=None, tail_lines=200):
        for line in lines:
            on_line(line)
        return proc.Result(args, 0)

    monkeypatch.setattr(proc, "stream", fake_stream)
    disc = parse_info(fixture("real_ironman_makemkv_info.txt"), "/dev/sr0")
    with pytest.raises(NoDiscError, match="lost the drive"):
        MakeMKVBackend().rip(disc, disc.titles[36], tmp_path)


def test_unreadable_disc_error_shows_makemkv_messages():
    from bdrip.errors import NoDiscError
    text = "\n".join([
        'MSG:1005,0,1,"MakeMKV v2.0.0 linux(x64-release) started","%1 started","MakeMKV v2.0.0"',
        'DRV:0,2,999,12,"BD-ROM EXAMPLE","SOME_DISC","/dev/sr0"',
        'DRV:1,256,999,0,"","",""',
        'MSG:9999,0,0,"The reason it failed","The reason it failed"',
        'MSG:5010,0,0,"Failed to open disc","Failed to open disc"',
        "TCOUNT:0",
    ])
    with pytest.raises(NoDiscError) as err:
        parse_info(text, "/dev/sr0")
    message = str(err.value)
    assert "BD-ROM EXAMPLE" in message and "SOME_DISC" in message
    assert "The reason it failed" in message and "started" not in message
    with pytest.raises(NoDiscError, match="doesn't list this drive"):
        parse_info(text, "/dev/sr1")
