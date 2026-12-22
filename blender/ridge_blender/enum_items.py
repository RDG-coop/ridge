"""Dynamic dropdown items kept alive (0.18, Fen 261125: Blender crashed on Cmd+Z after a station's
vertex dropdown had been open). Blender reads the strings of a dynamic EnumProperty's items after
the callback returns, so every list ever returned is kept here (a dropdown's lists are few and
small); clearing or replacing them while Blender still held their strings could crash it."""

_KEEP: dict = {}


def keep(name: str, items) -> list:
    items = [tuple(str(x) for x in it) for it in items]
    key = (name, tuple(items))
    if key not in _KEEP:
        if len(_KEEP) > 2000:  # (never in practice; a bound all the same, keeping the newest)
            for k in list(_KEEP)[:1000]:
                del _KEEP[k]
        _KEEP[key] = items
    return _KEEP[key]


def kept(fn):
    """A dynamic items callback whose lists are kept alive (see keep)."""
    import functools

    @functools.wraps(fn)
    def wrapper(self, ctx):
        return keep(fn.__name__, fn(self, ctx))

    return wrapper
