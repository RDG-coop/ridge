"""0.104.0 (the outside review of 0.102.0, docs/briefs/2026-12-20-claude-review-0.102-plan.md): the foundation's
safety nets."""

import json

import pytest

from ridge_core import fromscan, log


def test_ridge_points_clouds_as_named_now(tmp_path):
    """R2: since Ridge Points 0.8.7.5 the labelled clouds are `<source>_classified.copc.laz`,
    `<site>_airborne_classified.copc.laz` and `<code>_scan_final.copc.laz`: Ridge looked only for `_points` and
    `_pcc`, and found none for a current run. The older names still read; a run's own outputs list comes first."""
    scans = tmp_path / "scans"
    scans.mkdir()
    for name in ("north_classified.copc.laz", "site_airborne_classified.copc.laz", "ABC_scan_final.copc.laz",
                 "older_points.copc.laz"):  # fmt: skip
        (scans / name).write_bytes(b"")
    info = {"sources": json.dumps([{"file": str(scans / "north.copc.laz")}, {"file": str(scans / "older.laz")}])}
    run = fromscan.ScanRun(scans / "run.gpkg", info)
    got = sorted(p.name for p in fromscan.labelled_clouds(run))
    assert got == ["ABC_scan_final.copc.laz", "north_classified.copc.laz", "older_points.copc.laz",
                   "site_airborne_classified.copc.laz"]  # fmt: skip
    # contract 6 (Ridge Points' 6.0, 261220): the run lists its outputs by role, path relative to its folder; only
    # cloud_air and cloud_ground are read, never the ground scans' every-point cloud, nothing by name
    (scans / "Lidar Air Scan_ABC").mkdir()
    (scans / "Lidar Air Scan_ABC" / "ABC_air_scan_FINAL.copc.laz").write_bytes(b"")
    info["outputs"] = json.dumps([
        {"role": "cloud_air", "path": "Lidar Air Scan_ABC/ABC_air_scan_FINAL.copc.laz", "bytes": 0, "sha256": ""},
        {"role": "cloud_ground_all_points", "path": "ABC_scan_final.copc.laz", "bytes": 0, "sha256": ""},
        {"role": "cloud_ground", "path": "Lidar Ground Scan_ABC/missing.copc.laz", "bytes": 0, "sha256": ""},
    ])  # fmt: skip
    assert [p.name for p in fromscan.labelled_clouds(fromscan.ScanRun(scans / "run.gpkg", info))] == [
        "ABC_air_scan_FINAL.copc.laz"]  # fmt: skip


def test_ridge_points_contract_6_any_minor_and_its_new_file_name(tmp_path):
    """Ridge Points' contract 6.0 (its docs/briefs/2026-12-20-fenjoh-contract-6-for-ridge.md): a two-part version,
    any minor of a major Ridge knows read (what Ridge doesn't know in it passed over); the GeoPackage is
    "Ridge Points to Ridge_<code>_<YYMMDD>.gpkg" in the project folder, the latest date; older names still found."""
    import sqlite3

    from ridge_core import fromscan_sample

    for minor in (0, 3):
        f = tmp_path / f"v6_{minor}.gpkg"
        fromscan_sample.write_gpkg(f, version=6)
        con = sqlite3.connect(f)
        con.execute("ALTER TABLE run_info ADD COLUMN contract_minor INTEGER")
        con.execute("ALTER TABLE run_info ADD COLUMN something_new TEXT")  # (a later minor's: passed over)
        con.execute("UPDATE run_info SET contract_minor = ?, something_new = 'x'", (minor,))
        con.commit()
        con.close()
        run = fromscan.open_run(f)
        assert run.version == 6 and run.minor == minor and run.outputs() == []
    f = tmp_path / "v7.gpkg"
    fromscan_sample.write_gpkg(f, version=7)
    with pytest.raises(fromscan.ScanFileError, match="contract version 7"):
        fromscan.open_run(f)

    site = tmp_path / "site"
    site.mkdir()
    for name in ("Ridge Points Categories_ABC_261219.gpkg", "Ridge Points to Ridge_ABC_261220.gpkg",
                 "Ridge Points to Ridge_ABC_261221.gpkg"):  # fmt: skip
        (site / name).write_bytes(b"")
    assert fromscan.find_file(site).name == "Ridge Points to Ridge_ABC_261221.gpkg"


def test_a_caught_programming_error_fails_a_test_unless_it_is_expected(monkeypatch):
    """R1: "in a test a TypeError that was caught and logged is a pass". Under RIDGE_STRICT (every suite) it is
    raised again; a test that means Ridge to carry on says so; other errors (an OSError, a ValueError) are noted as
    before."""
    monkeypatch.setenv("RIDGE_STRICT", "1")
    with pytest.raises(KeyError):
        log.caught(KeyError("Axis"), "a test")
    with log.expecting(KeyError):
        log.caught(KeyError("Axis"), "a test that expects it")
    log.caught(OSError("disk full"), "the field's own kind of trouble")
    monkeypatch.setenv("RIDGE_STRICT", "0")
    log.caught(TypeError("in the field"), "carrying on")
