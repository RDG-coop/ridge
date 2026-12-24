def test_the_rolling_diagnostics_file_keeps_three_days(tmp_path):
    """0.35 (Fen 261207): what is noted is also written beside the project, a file for each person and app; what is
    older than three days is dropped (0.105.39, Fen 261223: "say 3 days"; it was one)."""
    import time

    from ridge_core import log, team

    ifc = tmp_path / "Site.ifc"
    ifc.write_text("", encoding="utf-8")
    path = team.diagnostics_file(ifc, "Blender")
    assert path.parent == tmp_path / "Ridge Files" / "Diagnostics" and "Blender" in path.name
    old = time.strftime(log._STAMP, time.localtime(time.time() - 4 * 24 * 3600))
    two = time.strftime(log._STAMP, time.localtime(time.time() - 2 * 24 * 3600))
    path.write_text(
        f"{old} WARNING: from four days ago\n    its second line\n{two} INFO: from two days ago\n", encoding="utf-8"
    )
    try:
        log.follow(path)  # (opened: the old entry, both its lines, dropped; two days ago's kept)
        assert path.read_text(encoding="utf-8") == f"{two} INFO: from two days ago\n"
        assert log.purge(now=time.time() + 25 * 3600) == 1 and path.read_text(encoding="utf-8") == ""
        log.note("The model is cut")
        try:
            raise ValueError("made to fail")
        except ValueError as e:
            log.caught(e, "drawing the ground as a solid")
        log.write_block("Copy diagnostics", "ridge: 0.35.0\nmode: bonsai")
        text = path.read_text(encoding="utf-8")
        assert "INFO: The model is cut" in text and "WARNING: While drawing the ground as a solid: ValueError" in text
        assert "Copy diagnostics\n    ridge: 0.35.0\n    mode: bonsai" in text
        assert log.purge(now=time.time() + 25 * 3600) == 0  # (a day on: all of it still there)
        assert (
            log.purge(now=time.time() + 73 * 3600) == len(text.splitlines())
            and path.read_text(encoding="utf-8") == ""
        )
    finally:
        log.follow(None)
