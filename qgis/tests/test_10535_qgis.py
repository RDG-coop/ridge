"""0.105.35 in QGIS."""

import time


def test_the_time_both_files_were_saved_is_said_on_windows_too():
    """A colleague's diagnostics (Windows): "While saying that both files are saved: ValueError: Invalid format
    string": "%-I" is not Windows'. The format used is one every system has."""
    import inspect

    from ridge_qgis import project_events

    assert project_events.saved_at(time.struct_time((2026, 12, 23, 9, 5, 0, 2, 357, 0))) == "9:05 am"
    assert project_events.saved_at(time.struct_time((2026, 12, 23, 12, 40, 0, 2, 357, 0))) == "12:40 pm"
    assert "%-" not in inspect.getsource(project_events)
