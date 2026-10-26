"""End-to-end rip flows with every external program replaced by a fake."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from bdrip import cli, config, proc, ripper
from bdrip.errors import (
    DecryptionError,
    InsufficientSpaceError,
    ReadError,
    SelectionError,
    VerificationError,
)
from bdrip.ui import UI

from .conftest import fixture_text

MAIN_DURATION = 7827  # 2:10:27, title #1 / 00800.mpls in the fixtures


class FakeTools:
    def __init__(self, tools=("bd_info", "bd_list_titles", "ffmpeg", "ffprobe", "eject"),
                 bd_info="bd_info_ok.txt", list_titles="bd_list_titles_movie.txt",
                 makemkv_probe="makemkv_probe_ok.txt", makemkv_info="makemkv_info_movie.txt",
                 makemkv_rip="makemkv_rip_ok.txt"):
        self.tools = set(tools)
        self.bd_info, self.list_titles = bd_info, list_titles
        self.makemkv_probe, self.makemkv_info, self.makemkv_rip = makemkv_probe, makemkv_info, makemkv_rip
        self.calls: list[list[str]] = []
        self.output_duration = float(MAIN_DURATION)
        self.audio_streams = 4
        self.ffmpeg_failures: list[str] = []  # stderr fixtures for the next failing ffmpeg runs
        self.interrupt_ffmpeg = False

    def install(self, monkeypatch):
        monkeypatch.setattr(proc, "which", self.which)
        monkeypatch.setattr(proc, "run", self.run)
        monkeypatch.setattr(proc, "stream", self.stream)
        monkeypatch.setattr(ripper.drive, "ensure_disc", lambda device: None)
        return self

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.tools else None

    def commands(self, tool):
        return [c for c in self.calls if c[0] == tool]

    def run(self, args, *, timeout=60, check=True):
        self.calls.append(list(args))
        tool = args[0]
        out = ""
        if tool == "bd_info":
            out = fixture_text(self.bd_info)
        elif tool == "bd_list_titles":
            out = fixture_text(self.list_titles)
        elif tool == "makemkvcon":
            out = fixture_text(self.makemkv_probe if "disc:9999" in args else self.makemkv_info)
        elif tool == "ffprobe":
            path = Path(args[args.index("-i") + 1])
            streams = [{"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080}]
            streams += [{"index": i + 1, "codec_type": "audio", "codec_name": "ac3", "tags": {"language": "eng"}}
                        for i in range(self.audio_streams)]
            out = json.dumps({"format": {"duration": str(self.output_duration), "filename": str(path)},
                              "streams": streams})
        return proc.Result(list(args), 0, out, "")

    def stream(self, args, on_line, *, idle_timeout=None, tail_lines=200):
        self.calls.append(list(args))
        tool = args[0]
        if tool == "ffmpeg":
            out = Path(args[-1])
            out.write_bytes(b"\0" * 1024)
            for us in (0, 1_000_000_000, 5_000_000_000):
                on_line(f"out_time_us={us}")
                on_line("progress=continue")
            if self.interrupt_ffmpeg:
                raise KeyboardInterrupt
            if self.ffmpeg_failures:
                return proc.Result(list(args), 1, "", fixture_text(self.ffmpeg_failures.pop(0)))
            on_line("progress=end")
            return proc.Result(list(args), 0)
        if tool == "makemkvcon":
            workdir = Path(args[-1])
            text = fixture_text(self.makemkv_rip)
            if "0 titles saved" not in text:
                (workdir / "Example_Movie_t00.mkv").write_bytes(b"\0" * 2048)
            for line in text.splitlines():
                on_line(line)
            return proc.Result(list(args), 0)
        raise AssertionError(f"unexpected stream call {args}")


@pytest.fixture
def ui():
    return UI(assume_yes=False, interactive=False, out=io.StringIO())


@pytest.fixture
def cfg():
    return config.Config(read_retries=1)


def opts(tmp_path, **kw):
    kw.setdefault("name", "Example Movie (2010)")
    return ripper.RipOptions(device="/dev/sr0", output_dir=tmp_path, **kw)


def leftovers(tmp_path):
    return [p for p in tmp_path.rglob("*") if ".bdrip-tmp" in p.name or p.name.endswith(".partial")]


def test_libbluray_main_feature_rip(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    (res,) = ripper.rip(opts(tmp_path), cfg, ui)
    dest = tmp_path / "Example Movie (2010)" / "Example Movie (2010).mkv"
    assert res.path == dest and dest.exists() and res.error is None
    (rip_cmd,) = fake.commands("ffmpeg")
    assert rip_cmd[rip_cmd.index("-playlist") + 1] == "800"
    assert "bluray:/dev/sr0" in rip_cmd
    assert fake.commands("eject") == [["eject", "/dev/sr0"]]
    assert leftovers(tmp_path) == []
    assert "Ripping #1" in ui.out.getvalue()


def test_no_eject(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    ripper.rip(opts(tmp_path, eject=False), cfg, ui)
    assert fake.commands("eject") == []


def test_verification_failure_keeps_file_for_inspection(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    fake.output_duration = 3600.0
    with pytest.raises(VerificationError) as exc:
        ripper.rip(opts(tmp_path), cfg, ui)
    assert "1:00:00 but the title is 2:10:27" in str(exc.value)
    folder = tmp_path / "Example Movie (2010)"
    assert (folder / "Example Movie (2010).unverified.mkv").exists()
    assert not (folder / "Example Movie (2010).mkv").exists()
    assert fake.commands("eject") == []
    assert leftovers(tmp_path) == []


def test_missing_audio_tracks_is_a_warning(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    fake.audio_streams = 2
    (res,) = ripper.rip(opts(tmp_path), cfg, ui)
    assert res.path.exists()
    assert any("2 audio track(s), the disc lists 4" in w for w in res.warnings)


def test_read_error_is_retried(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    fake.ffmpeg_failures = ["ffmpeg_stderr_readerror.txt"]
    (res,) = ripper.rip(opts(tmp_path), cfg, ui)
    assert res.path.exists()
    assert len(fake.commands("ffmpeg")) == 2
    assert "Retrying (1/1)" in ui.out.getvalue()


def test_read_error_gives_up_with_position(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    fake.ffmpeg_failures = ["ffmpeg_stderr_readerror.txt"] * 2
    with pytest.raises(ReadError) as exc:
        ripper.rip(opts(tmp_path), cfg, ui)
    assert exc.value.position == "1:23:20"  # the fake's last progress: 5000 s
    assert leftovers(tmp_path) == []
    assert not list(tmp_path.rglob("*.mkv"))


def test_ctrl_c_removes_partial_files(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    fake.interrupt_ffmpeg = True
    with pytest.raises(KeyboardInterrupt):
        ripper.rip(opts(tmp_path), cfg, ui)
    assert leftovers(tmp_path) == []
    assert not list(tmp_path.rglob("*.mkv"))


def test_insufficient_space_checked_before_ripping(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)

    class Usage:
        free = 10_000_000_000

    monkeypatch.setattr(ripper.shutil, "disk_usage", lambda p: Usage)
    with pytest.raises(InsufficientSpaceError):
        ripper.rip(opts(tmp_path), cfg, ui)
    assert fake.commands("ffmpeg") == []


def test_existing_output_needs_overwrite(tmp_path, monkeypatch, ui, cfg):
    FakeTools().install(monkeypatch)
    dest = tmp_path / "Example Movie (2010)" / "Example Movie (2010).mkv"
    dest.parent.mkdir()
    dest.write_text("old")
    with pytest.raises(Exception, match="already exists"):
        ripper.rip(opts(tmp_path), cfg, ui)
    ripper.rip(opts(tmp_path, overwrite=True), cfg, ui)
    assert dest.read_bytes() != b"old"


def test_dry_run_rips_nothing(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    (res,) = ripper.rip(opts(tmp_path, dry_run=True), cfg, ui)
    assert res.path.name == "Example Movie (2010).mkv"
    assert fake.commands("ffmpeg") == [] and not res.path.exists()


def test_decoy_disc_needs_a_choice(tmp_path, monkeypatch, ui, cfg):
    FakeTools(list_titles="bd_list_titles_decoys.txt").install(monkeypatch)
    with pytest.raises(SelectionError) as exc:
        ripper.rip(opts(tmp_path), cfg, ui)
    assert "--titles" in exc.value.hint


def test_decoy_disc_with_yes_takes_best_guess(tmp_path, monkeypatch, cfg):
    fake = FakeTools(list_titles="bd_list_titles_decoys.txt").install(monkeypatch)
    fake.output_duration = 6431.0
    ui = UI(assume_yes=True, interactive=False, out=io.StringIO())
    (res,) = ripper.rip(opts(tmp_path), cfg, ui)
    assert res.error is None


def test_explicit_titles_by_number_and_playlist(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    fake.output_duration = 761.0
    results = ripper.rip(opts(tmp_path, selectors=["2", "00011.mpls"], verify=False), cfg, ui)
    assert [r.title.number for r in results] == [2, 3]
    assert [r.path.name for r in results] == ["Example Movie (2010) - t02.mkv", "Example Movie (2010) - t03.mkv"]


def test_tv_disc_all_titles(tmp_path, monkeypatch, ui, cfg):
    FakeTools(list_titles="bd_list_titles_tv.txt").install(monkeypatch)
    results = ripper.rip(opts(tmp_path, name="Some Show", all_titles=True, tv=True, season=2, verify=False),
                         cfg, ui)
    assert [r.path.relative_to(tmp_path).as_posix() for r in results] == [
        f"Some Show/Season 02/Some Show - S02E0{n}.mkv" for n in (1, 2, 3, 4)]


def test_decrypt_failure_falls_back_to_makemkv(tmp_path, monkeypatch, ui):
    fake = FakeTools(tools=("bd_info", "bd_list_titles", "ffmpeg", "ffprobe", "eject", "makemkvcon"),
                     bd_info="bd_info_aacs_fail.txt").install(monkeypatch)
    cfg = config.Config(fallback="always")
    (res,) = ripper.rip(opts(tmp_path, backend="libbluray"), cfg, ui)
    assert res.path.exists()
    (rip_cmd,) = fake.commands("makemkvcon")[-1:]
    assert rip_cmd[-4:-1] == ["mkv", "dev:/dev/sr0", "0"]
    assert "isn't readable with the open-source stack" in ui.out.getvalue()
    assert fake.commands("ffmpeg") == []


def test_decrypt_failure_without_fallback_reports_clearly(tmp_path, monkeypatch, ui):
    FakeTools(bd_info="bd_info_aacs_fail.txt").install(monkeypatch)
    with pytest.raises(DecryptionError) as exc:
        ripper.rip(opts(tmp_path), config.Config(), ui)
    assert "makemkv" in exc.value.hint.lower()


def test_scan_lists_titles_of_undecryptable_disc(tmp_path, monkeypatch, capsys):
    FakeTools(bd_info="real_ironman_bd_info.txt", list_titles="real_ironman_bd_list_titles_all.txt").install(monkeypatch)
    assert cli.main(["--config", str(tmp_path / "none.toml"), "scan"]) == 0
    captured = capsys.readouterr()
    assert "Disc: Iron Man Disc 1  [IRON_MAN_D1]" in captured.out
    assert "titles can be listed, but not ripped" in captured.err
    line = next(l for l in captured.out.splitlines() if l.strip().startswith("11 "))
    assert "00000.mpls" in line and "main feature" in line
    assert "play-all" in next(l for l in captured.out.splitlines() if "00100.mpls" in l)


def test_rip_of_undecryptable_disc_refuses_before_ffmpeg(tmp_path, monkeypatch, ui):
    fake = FakeTools(bd_info="real_ironman_bd_info.txt", list_titles="real_ironman_bd_list_titles_all.txt")
    fake.install(monkeypatch)
    with pytest.raises(DecryptionError) as exc:
        ripper.rip(opts(tmp_path, name="Iron Man (2008)"), config.Config(), ui)
    assert "KEYDB.cfg" in str(exc.value)
    assert fake.commands("ffmpeg") == []


def test_auto_prefers_working_makemkv(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools(tools=("ffmpeg", "ffprobe", "bd_info", "bd_list_titles", "makemkvcon")).install(monkeypatch)
    (res,) = ripper.rip(opts(tmp_path), cfg, ui)
    assert res.error is None
    assert fake.commands("ffmpeg") == []
    assert any("mkv" in c for c in fake.commands("makemkvcon"))


def test_auto_skips_makemkv_with_expired_key(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools(tools=("ffmpeg", "ffprobe", "bd_info", "bd_list_titles", "makemkvcon"),
                     makemkv_probe="makemkv_info_expired.txt").install(monkeypatch)
    ripper.rip(opts(tmp_path), cfg, ui)
    assert len(fake.commands("ffmpeg")) == 1


def test_makemkv_read_error(tmp_path, monkeypatch, ui, cfg):
    FakeTools(tools=("ffprobe", "makemkvcon"), makemkv_rip="makemkv_rip_readerror.txt").install(monkeypatch)
    with pytest.raises(ReadError) as exc:
        ripper.rip(opts(tmp_path, backend="makemkv"), config.Config(read_retries=0), ui)
    assert exc.value.position == "byte offset 10276306944"
    assert "MEDIUM ERROR" in str(exc.value)


def test_compress_after_rip_with_delete_source(tmp_path, monkeypatch, ui, cfg):
    fake = FakeTools().install(monkeypatch)
    (res,) = ripper.rip(opts(tmp_path, compress=True, delete_source=True), cfg, ui)
    folder = tmp_path / "Example Movie (2010)"
    assert res.compressed == folder / "Example Movie (2010).mkv" and res.path is None
    assert sorted(p.name for p in folder.iterdir()) == ["Example Movie (2010).mkv"]
    enc = fake.commands("ffmpeg")[-1]
    assert "libx265" in enc
    # eject happens before the (slow) encode
    assert fake.calls.index(["eject", "/dev/sr0"]) < fake.calls.index(enc)


def test_compress_keeps_source_by_default(tmp_path, monkeypatch, ui, cfg):
    FakeTools().install(monkeypatch)
    (res,) = ripper.rip(opts(tmp_path, compress=True), cfg, ui)
    assert res.path.exists() and res.compressed.name == "Example Movie (2010) - x265.mkv"


def test_cli_reports_error_with_hint_and_exit_code(tmp_path, monkeypatch, capsys):
    FakeTools(bd_info="bd_info_aacs_fail.txt").install(monkeypatch)
    cfg_file = tmp_path / "c.toml"
    cfg_file.write_text('fallback = "never"\n')
    code = cli.main(["--config", str(cfg_file), "rip", "-o", str(tmp_path), "-n", "X (2000)"])
    err = capsys.readouterr().err
    assert code == DecryptionError.exit_code
    assert "error: This disc isn't readable with the open-source stack: libaacs has no processing key" in err
    assert "hint: Try the MakeMKV backend" in err


def test_cli_scan_table(tmp_path, monkeypatch, capsys):
    FakeTools().install(monkeypatch)
    code = cli.main(["--config", str(tmp_path / "none.toml"), "scan"])
    out = capsys.readouterr().out
    assert code == 0
    assert "Disc: Example Movie  [EXAMPLE_MOVIE_2010]" in out
    lines = {line.split()[0]: line for line in out.splitlines() if line.strip()[:1].isdigit()}
    assert "main feature" in lines["1"]
    assert "1 title(s) shorter than 0:02:00 hidden" in out


def test_cli_scan_json(tmp_path, monkeypatch, capsys):
    FakeTools().install(monkeypatch)
    assert cli.main(["--config", str(tmp_path / "none.toml"), "scan", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["main_feature"]["number"] == 1
    assert data["duplicates"] == {}
    assert len(data["titles"]) == 4
