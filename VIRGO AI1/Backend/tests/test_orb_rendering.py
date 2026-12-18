"""Offscreen checks for the desktop orb's animation and decoder lifetime."""

from PySide6.QtCore import QTimer

from apps.desktop.widgets.reference_orb import ReferenceOrbWidget


def _finish_decode(app, orb):
    # The requested mode can change while the first worker is stopping.
    for _ in range(3):
        app.processEvents()
        if orb._loader is None:
            return
        assert orb._loader.wait(10000)
    app.processEvents()
    assert orb._loader is None


def test_orb_decodes_visible_mode_only_and_pauses_while_hidden(app, monkeypatch):
    monkeypatch.setenv("VIRGO_REDUCED_MOTION", "0")
    orb = ReferenceOrbWidget()
    try:
        orb.setFixedSize(84, 84)
        assert orb._loader is None and orb.player is None
        orb.show()
        _finish_decode(app, orb)
        assert set(orb._loops) == {"normal"}
        frames, fps = orb._loops["normal"]
        assert 0 < fps <= 24
        assert frames[0].width() <= max(96, 84 * orb.devicePixelRatioF() + 32)
        assert orb.player is None
        assert [t for t in orb.findChildren(QTimer) if t.isActive()] == [orb._clock]

        orb.hide()
        orb.set_state("listening")
        app.processEvents()
        assert not orb._clock.isActive()
        assert orb._loader is None and "listening" not in orb._loops
        orb.show()
        _finish_decode(app, orb)
        assert set(orb._loops) == {"normal", "listening"}
        assert orb._clock.isActive()

        orb.set_reduced_motion(True)
        orb.set_state("thinking")
        app.processEvents()
        assert not any(t.isActive() for t in orb.findChildren(QTimer))
        assert not orb._frame.isNull()
        assert orb._loader is None and orb.player is None
    finally:
        orb.close()
        orb._stop_loader()
        orb.deleteLater()


def test_orb_resumes_latest_state_after_rapid_hide_and_show(app, monkeypatch):
    monkeypatch.setenv("VIRGO_REDUCED_MOTION", "1")
    orb = ReferenceOrbWidget()
    try:
        orb.setFixedSize(84, 84)
        orb.show()
        assert orb._loader is None and not orb._clock.isActive()
        orb.set_reduced_motion(False)
        orb.hide()
        orb.set_state("thinking")
        orb.show()
        _finish_decode(app, orb)
        assert orb._clock.isActive()
        assert orb.mode == "thinking" and "thinking" in orb._loops
        assert orb.player is None
    finally:
        orb.close()
        orb._stop_loader()
        orb.deleteLater()
