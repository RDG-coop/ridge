from .. import Extension

EXTENSION = Extension(
    "sunshade",
    "Sun Shade Analysis",
    "Average daily sun hours on the terrain, with VI-Suite's shadow map: prepares the geometry, the sensor "
    "and the materials, runs the dates and hours you choose, and shows the result with your break points. "
    "The result loads into QGIS automatically.",
    apps=("blender",),
    needs="VI-Suite (a separate Blender add-on, about 260 MB; install it from its own zip)",
)
