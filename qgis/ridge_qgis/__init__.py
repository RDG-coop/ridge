"""Ridge for QGIS (Regenerative Design Group). GPL-2.0-or-later."""


def classFactory(iface):
    """QGIS entry point: put Ridge's dependency folder on sys.path, then load."""
    from . import deps

    deps.activate()  # Ridge's dependency folder on sys.path, after QGIS's own (issue #28)
    from .plugin import RidgePlugin

    return RidgePlugin(iface)
