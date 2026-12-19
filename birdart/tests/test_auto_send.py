"""The watcher sends a plate to the library only when asked to, and only one it drew."""

from birdart import state, watcher


def _tick(monkeypatch, why, setting):
    sent = []
    bird = {"scientific": "Sitta pusilla", "common": "Brown-headed Nuthatch"}
    monkeypatch.setattr(watcher.rebuild, "pop", lambda: None)
    monkeypatch.setattr(watcher, "missing_species", lambda: [bird])
    monkeypatch.setattr(watcher, "acquire", lambda s, c: (True, why))
    monkeypatch.setattr(state, "set_status", lambda *a: None)
    monkeypatch.setattr(state, "clear_status", lambda: None)
    monkeypatch.setattr(state, "note", lambda *a: {"attempts": 0})
    monkeypatch.setattr(watcher.settings, "get", lambda name, env="", default="": setting)
    monkeypatch.setattr(
        watcher.contribute, "submit", lambda s, c: (sent.append(s), (True, "url"))[1]
    )
    watcher.tick()
    return sent


def test_generated_plate_is_sent_when_enabled(monkeypatch):
    assert _tick(monkeypatch, "generated with some-model", "1") == ["Sitta pusilla"]


def test_nothing_is_sent_when_disabled(monkeypatch):
    assert _tick(monkeypatch, "generated with some-model", "") == []


def test_library_plate_is_not_sent_back(monkeypatch):
    assert _tick(monkeypatch, "fetched from the shared library (birds/x.png)", "1") == []
