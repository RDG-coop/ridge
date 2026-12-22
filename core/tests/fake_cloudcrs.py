"""Stand-ins for PDAL's conversion stages and a cloud writer (laspy + pyproj), shared by the core and QGIS tests
of converting a cloud (0.43). No ridge_core imports, so either suite can use it."""

import laspy
import numpy as np
import pyproj


class FakePdal:
    """PDAL's stages this conversion uses, done with laspy and pyproj (PDAL isn't installed here)."""

    def __init__(self):
        self.runs = []

    def run(self, stages, label="PDAL"):
        self.runs.append(stages)
        read, rep, *rest = stages
        las = laspy.read(read["filename"])
        src = int(read["override_srs"].split(":")[1])
        dst = int(rep["out_srs"].split(":")[1])
        x, y = pyproj.Transformer.from_crs(src, dst, always_xy=True).transform(np.asarray(las.x), np.asarray(las.y))
        z = np.asarray(las.z, float)
        for st in rest:
            if st["type"] == "filters.assign":
                z = z * float(st["value"].split("*")[1])
        w = rest[-1]
        hdr = laspy.LasHeader(point_format=las.header.point_format.id, version="1.4")
        hdr.scales = [0.001] * 3
        hdr.offsets = [float(x.min()), float(y.min()), float(z.min())]
        hdr.add_crs(pyproj.CRS.from_epsg(int(w["a_srs"].split(":")[1])))
        out = laspy.LasData(hdr)
        out.x, out.y, out.z = x, y, z
        out.classification = las.classification
        out.write(w["filename"], do_compress=False)
        return len(x)


def _cloud(path, epsg, pts):
    hdr = laspy.LasHeader(point_format=3, version="1.4")
    hdr.scales = [0.001] * 3
    hdr.offsets = pts.min(axis=0).tolist()
    hdr.add_crs(pyproj.CRS.from_epsg(epsg))
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = pts[:, 0], pts[:, 1], pts[:, 2]
    las.classification = np.full(len(pts), 2, np.uint8)
    las.write(path)
