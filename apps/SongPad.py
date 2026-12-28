# picoware/apps/SongPad.py - offline songwriting notebook (thin entry point).
# Helper modules live in picoware/apps/spad/.
_app = None
_fell = 0  # ticks in a row that ended in an error


def start(view_manager) -> bool:
    global _app, _fell
    _fell = 0
    try:
        from spad.app import App
        _app = App(view_manager)
        _app.draw()  # the menu, or the lock's question
        return True
    except Exception as e:
        print("[SongPad] start failed:", type(e).__name__, e)
        _app = None
        return False


def _shut():
    """Whatever a screen holds open on the card (a track, a pack) is closed."""
    for m in _app.mods:
        try:
            m[1].shut(_app)
        except Exception:
            pass


def run(view_manager) -> None:
    global _fell
    if _app is None:
        view_manager.back()
        return
    try:
        _app.tick()
        _fell = 0
    except Exception as e:
        # An error nobody foresaw. What was typed is saved first, then the screen is
        # left for the menu. If that fails too, or the menu itself did: out of SongPad.
        _fell += 1
        print("[SongPad] error:", type(e).__name__, e)
        try:
            if _fell > 1:
                raise e
            _app.hush()
            _shut()
            _app.flush()
            _app.lost(e)
        except Exception:
            view_manager.back()


def stop(view_manager) -> None:
    global _app
    from gc import collect
    try:
        if _app is not None:
            _app.hush()
            if _app.held:
                _app.power(True)
            _shut()
            _app.flush(True, "closed app")
    except Exception:
        pass
    try:
        if _app.bg0 is not None:  # Picoware's own screens get their background back
            _app.d.background = _app.bg0
    except Exception:
        pass
    _app = None
    collect()
