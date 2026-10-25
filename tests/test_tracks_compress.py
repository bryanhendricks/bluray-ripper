from pathlib import Path

from bdrip import compress, tracks
from bdrip.config import CompressConfig


def probe_data(*streams):
    out = []
    for i, (kind, lang) in enumerate(streams):
        s = {"index": i, "codec_type": kind}
        if lang:
            s["tags"] = {"language": lang}
        out.append(s)
    return {"streams": out}


DATA = probe_data(("video", None), ("audio", "eng"), ("audio", "fre"), ("audio", "ger"),
                  ("subtitle", "eng"), ("subtitle", "fra"), ("subtitle", None))


def test_plan_no_filters_keeps_everything():
    p = tracks.plan(DATA, None, None)
    assert p.keep == list(range(7)) and p.dropped == 0


def test_plan_language_aliases():
    p = tracks.plan(DATA, ["en", "fra"], ["eng"])
    assert p.keep == [0, 1, 2, 4, 6]  # fre == fra; untagged subtitle kept
    assert p.dropped == 2
    assert any("no language tag" in w for w in p.warnings)


def test_plan_never_drops_all_audio():
    p = tracks.plan(DATA, ["jpn"], None)
    assert [i for i in p.keep if i in (1, 2, 3)] == [1, 2, 3]
    assert any("keeping all audio" in w for w in p.warnings)


def test_parse_langs():
    assert tracks.parse_langs(" eng, GER ,") == ["eng", "ger"]
    assert tracks.parse_langs("") is None
    assert tracks.parse_langs(None) is None


def test_handbrake_command_passthrough_plus_aac():
    cmd = compress.handbrake_command(Path("in.mkv"), Path("out.mkv"), 3, CompressConfig())
    s = " ".join(cmd)
    assert "-e x265_10bit -q 21 --encoder-preset slow" in s
    assert "-a 1,2,3,1 -E copy,copy,copy,av_aac -6 none,none,none,stereo" in s
    assert "--all-subtitles" in cmd and "-f" in cmd and "av_mkv" in cmd


def test_handbrake_command_without_aac():
    cmd = compress.handbrake_command(Path("in.mkv"), Path("out.mkv"), 2, CompressConfig(aac_stereo=False))
    assert "-a" in cmd and cmd[cmd.index("-a") + 1] == "1,2"


def test_ffmpeg_command_adds_aac_as_last_audio():
    cmd = compress.ffmpeg_command(Path("in.mkv"), Path("out.mkv"), 2, CompressConfig(quality=22))
    s = " ".join(cmd)
    assert "-map 0:v:0 -map 0:a? -map 0:a:0 -map 0:s?" in s
    assert "-c:v:0 libx265 -pix_fmt yuv420p10le -crf 22 -preset slow" in s
    assert "-c:a:2 aac -ac:a:2 2 -b:a:2 160k" in s
    assert cmd[-1] == "out.mkv"


def test_output_path_suffix():
    assert compress.output_path(Path("/m/Movie (2010).mkv"), CompressConfig()) == Path("/m/Movie (2010) - x265.mkv")
