import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "docker" / "makemkv_beta_key.py"
_spec = importlib.util.spec_from_file_location("makemkv_beta_key", _PATH)
bk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bk)

FAKE_KEY = "T-FAKEkeyFAKEkeyFAKEkeyFAKEkeyFAKEkeyFAKEkeyFAKEkeyFAKEkey_ab-CD12"


def test_extract_key_from_forum_page(fixture):
    page = fixture("makemkv_forum_beta_key.html")
    assert bk.extract_key(page) == FAKE_KEY
    assert bk.valid_until(page) == "end of November 2026"


def test_extract_key_falls_back_to_any_code_block():
    assert bk.extract_key(f"<p>new layout</p><pre><code> {FAKE_KEY} </code></pre>") == FAKE_KEY


@pytest.mark.parametrize("page", [
    "<html>maintenance</html>",
    '<code>app_Key = "x"</code>',
    f"<code>{FAKE_KEY}\napp_Key = 1</code>",          # more than a key in the block
    '<code>T-short</code>',
    f'<code>{FAKE_KEY}"; rm -rf /</code>',
])
def test_extract_key_rejects_pages_without_a_clean_key(page):
    with pytest.raises(bk.NoKeyFound):
        bk.extract_key(page)


def test_set_key_creates_and_replaces(tmp_path):
    settings = tmp_path / ".MakeMKV" / "settings.conf"
    assert bk.set_key(settings, FAKE_KEY)
    assert settings.read_text() == f'app_Key = "{FAKE_KEY}"\n'
    assert not bk.set_key(settings, FAKE_KEY)

    settings.write_text('app_DefaultSelectionString = "+sel:all"\napp_Key = "T-old"\n')
    assert bk.set_key(settings, FAKE_KEY)
    assert settings.read_text().splitlines() == [
        'app_DefaultSelectionString = "+sel:all"', f'app_Key = "{FAKE_KEY}"']


def test_set_key_refuses_malformed_key(tmp_path):
    with pytest.raises(ValueError):
        bk.set_key(tmp_path / "settings.conf", 'T-abc"\nevil = "1')


def test_main_fetch_failure_and_success(tmp_path, monkeypatch, fixture, capsys):
    settings = tmp_path / "settings.conf"

    def fail(url, timeout=15):
        raise OSError("network down")

    monkeypatch.setattr(bk, "fetch", fail)
    assert bk.main(["--settings", str(settings)]) == 1
    assert not settings.exists()

    monkeypatch.setattr(bk, "fetch", lambda url, timeout=15: "<html></html>")
    assert bk.main(["--settings", str(settings)]) == 2

    monkeypatch.setattr(bk, "fetch", lambda url, timeout=15: fixture("makemkv_forum_beta_key.html"))
    assert bk.main(["--settings", str(settings)]) == 0
    assert FAKE_KEY in settings.read_text()
    assert "valid until end of November 2026" in capsys.readouterr().out
