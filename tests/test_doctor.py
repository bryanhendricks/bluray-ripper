import pytest

from bdrip import doctor, proc

from .test_integration import FakeTools


@pytest.mark.parametrize("text,family", [
    ('ID=ubuntu\nID_LIKE=debian\nVERSION_ID="24.04"', "debian"),
    ("ID=debian", "debian"),
    ("ID=linuxmint\nID_LIKE=\"ubuntu debian\"", "debian"),
    ('ID=fedora\nVERSION_ID=41', "fedora"),
    ("ID=arch", "arch"),
    ("ID=gentoo", None),
])
def test_distro_family(text, family):
    assert doctor.distro_family(text) == family


def test_install_hints():
    assert doctor.install_hint("bd_list_titles", "debian") == "sudo apt install libbluray-bin"
    assert doctor.install_hint("bd_info", "fedora") == "sudo dnf install libbluray-utils"
    assert "RPM Fusion" in doctor.install_hint("libaacs", "fedora")
    assert "Debian/Ubuntu" in doctor.install_hint("HandBrakeCLI", None)


def test_makemkv_check_reports_expired_key_without_fetching_one(monkeypatch):
    FakeTools(tools=("makemkvcon",), makemkv_probe="makemkv_info_expired.txt").install(monkeypatch)
    (check,) = doctor.check_makemkv()
    assert check.status == doctor.FAIL
    assert "Evaluation period has expired" in check.detail
    assert "does not manage MakeMKV keys" in check.fix


def test_makemkv_check_ok(monkeypatch):
    FakeTools(tools=("makemkvcon",)).install(monkeypatch)
    (check,) = doctor.check_makemkv()
    assert check.status == doctor.OK and "v1.17.7" in check.detail


def test_makemkv_missing_is_only_info(monkeypatch):
    monkeypatch.setattr(proc, "which", lambda name: None)
    (check,) = doctor.check_makemkv()
    assert check.status == doctor.INFO


def test_backend_summary(monkeypatch):
    FakeTools(tools=("ffmpeg", "bd_list_titles")).install(monkeypatch)
    summary = doctor.backend_summary([doctor.Check("makemkvcon", doctor.INFO, "not found")])
    assert summary.status == doctor.OK and "auto picks libbluray" in summary.detail
    monkeypatch.setattr(proc, "which", lambda name: None)
    assert doctor.backend_summary([]).status == doctor.FAIL


def test_run_checks_with_unknown_uid(monkeypatch):
    # docker run --user <uid> with an id the image's /etc/passwd doesn't know.
    pwd = pytest.importorskip("pwd")
    from bdrip import doctor

    def unknown(uid):
        raise KeyError(uid)

    monkeypatch.setattr(pwd, "getpwuid", unknown)
    checks = doctor.run_checks()
    assert all("uid" in c.detail for c in checks if c.name == "groups")
