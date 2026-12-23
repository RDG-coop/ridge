"""Vehicles (0.105.29): the list, the ground a vehicle sweeps along a line, turnarounds."""

import math

import numpy as np
import pytest
import shapely
from test_hardscape import flat  # noqa: F401 (the fixture)

from ridge_core import vehicles


def test_ridges_two_vehicles_and_a_new_one_changed_and_removed(flat):  # noqa: F811
    """Fen 261222: "normal car or personal truck, and then a fire truck ... find the codes": Lib › Vehicles starts
    with AASHTO's passenger car (19 by 7 ft) and a fire apparatus (28 ft inside, 48 ft outside, editable); one more
    is added, renamed, changed (what can't be is refused, in words) and removed."""
    p = flat
    car, fire = vehicles.vehicles(p)
    assert (car["id"], car["length"], car["width"], car["wheelbase"], car["inside"]) == ("car", 19.0, 7.0, 11.0, 14.4)
    assert (fire["id"], fire["width"], fire["inside"], fire["outside"]) == ("fire", 8.5, 28.0, 48.0)
    # the fire apparatus's wheelbase and overhang are the ones its two radii give
    assert math.hypot(fire["inside"] + fire["width"], fire["wheelbase"] + fire["front"]) == pytest.approx(
        48.0, abs=0.1
    )
    assert math.hypot(car["inside"] + car["width"], car["wheelbase"] + car["front"]) == pytest.approx(25.5, abs=0.1)
    ident = vehicles.add(p, "Pickup")
    assert [v["name"] for v in vehicles.vehicles(p)][-1] == "Pickup" and len(vehicles.vehicles(p)) == 3
    assert vehicles.rename(p, ident, "Delivery van") and vehicles.get(p, ident)["name"] == "Delivery van"
    with pytest.raises(ValueError, match="already"):
        vehicles.rename(p, ident, car["name"])
    vehicles.set_value(p, ident, "length", 24.0)
    vehicles.set_value(p, "fire", "inside", 25.0)  # (the fire official's own number)
    assert vehicles.get(p, "fire")["inside"] == 25.0 and vehicles.get(p, ident)["length"] == 24.0
    with pytest.raises(ValueError, match="outside radius"):
        vehicles.set_value(p, ident, "outside", 10.0)
    with pytest.raises(ValueError, match="above 0"):
        vehicles.set_value(p, ident, "width", 0)
    assert "removed" in vehicles.remove(p, ident) and len(vehicles.vehicles(p)) == 2


def test_a_vehicle_sweeps_more_than_its_width_on_a_turn_and_says_where_it_leaves_the_way():
    """Driven along a line with its front axle on it, a vehicle covers its own width on a straight and more on a
    turn (its rear cuts the corner); against the travelled way that says where it leaves it and by how much; a
    turn tighter than it steers is said, with the radius it needs."""
    car, fire = vehicles.defaults()
    straight = np.array([[0.0, 0.0], [200.0, 0.0]])
    got = vehicles.sweep(straight, fire)
    x0, y0, x1, y1 = got["swept"].bounds
    assert (y0, y1) == pytest.approx((-4.25, 4.25)) and x1 == pytest.approx(200.0 + fire["front"])
    assert got["tight"] == [] and got["over"] is None
    # a quarter turn of 60 ft radius: within what it steers, wider than its body, the extra on the inside
    a = np.linspace(0.0, math.pi / 2, 60)
    turn = np.vstack([[[-100.0, 0.0]], np.column_stack([60.0 * np.sin(a), 60.0 - 60.0 * np.cos(a)]), [[60.0, 160.0]]])
    road = shapely.LineString(turn).buffer(10.0, cap_style="flat")  # (a 20 ft way: the fire codes' width)
    got = vehicles.sweep(turn, fire, base=road)
    assert got["tight"] == [] and vehicles.min_front_radius(fire) == pytest.approx(39.9, abs=0.2)
    inner = shapely.Point(0.0, 60.0).distance(got["swept"])  # (how near the middle of the turn its body comes)
    assert 60.0 - 10.0 < inner < 60.0 - 4.25 - 1.0  # (it cuts in past its half width, and stays on a 20 ft way)
    assert got["over"] is None
    narrow = shapely.LineString(turn).buffer(5.0, cap_style="flat")  # (a 10 ft way: it leaves it on the turn)
    got = vehicles.sweep(turn, fire, base=narrow)
    assert got["over"] is not None and 0.5 < got["over_by"] < 8.0 and 90.0 < got["over_at"] < 260.0
    assert vehicles.sweep(turn, car, base=narrow)["over"] is None  # (the car stays on it)
    # a 25 ft radius turn: tighter than the fire apparatus steers, fine for the car
    tight = np.vstack(
        [[[-100.0, 0.0]], np.column_stack([25.0 * np.sin(a), 25.0 - 25.0 * np.cos(a)]), [[25.0, 125.0]]]
    )
    got = vehicles.sweep(tight, fire)
    assert len(got["tight"]) == 1 and got["tight"][0][1] == pytest.approx(25.0, abs=1.0)
    assert 100.0 < got["tight"][0][0] < 140.0 and vehicles.sweep(tight, car)["tight"] == []


def test_turnarounds_are_the_fire_codes_shapes_at_the_end_of_the_line():
    """IFC Appendix D's turnarounds at the end of an Alignment: a hammerhead 120 ft across and 20 ft wide, a Y with
    60 ft arms, a cul-de-sac 96 ft across; each starts at the line's end and lies ahead of it."""
    end, heading = (100.0, 50.0), (1.0, 0.0)
    ham = vehicles.turnaround("hammerhead", end, heading)
    x0, y0, x1, y1 = ham.bounds
    assert (y1 - y0, x1 - x0) == pytest.approx((120.0, 30.0)) and x1 == pytest.approx(120.0)
    assert ham.contains(shapely.Point(110.0, 105.0)) and ham.contains(shapely.Point(110.0, -5.0))
    cul = vehicles.turnaround("culdesac", end, heading)
    assert cul.bounds == pytest.approx((100.0, 2.0, 196.0, 98.0), abs=0.2)
    y = vehicles.turnaround("y", end, heading)
    assert y.contains(shapely.Point(100.0 + 40.0 / math.sqrt(2), 50.0 + 40.0 / math.sqrt(2))) and y.bounds[2] < 160.0
    with pytest.raises(KeyError):
        vehicles.turnaround("loop", end, heading)
    assert vehicles.turnaround("hammerhead", end, heading, ft=0.3048).bounds[3] == pytest.approx(50.0 + 60 * 0.3048)


def test_an_alignments_vehicle_is_drawn_with_its_rail_preview_and_a_turnaround_added(flat):  # noqa: F811
    """Fen 261222: "a Vehicle setting on each Alignment shown with the rail preview, with turnarounds". An open
    Alignment's options offer Vehicle (Lib's vehicles) and, once it has one, Add a turnaround; with the rail preview
    on, the ground the vehicle covers is one more line of the preview, where it leaves the travelled way another,
    and what was found is said in the options; a dead end over 150 ft asks for a turnaround, and one is added at
    the line's end as a hardscape Area. Setting a vehicle regrades nothing."""
    from test_grading import _session

    from ridge_core import grading, hardscape, listkinds, profiles

    p = flat
    s = _session(p)
    prof = profiles.Profile("Drive", 12.0, 12.0, 3.0, 3.0)
    line = [(40.0, 60.0, 0.0), (200.0, 60.0, 0.0), (200.0, 220.0, 0.0)]
    el = grading.add_linear(p, line, profile=prof, Fillet=30.0)
    area = grading.add_area(p, np.array([(300, 100, 0), (340, 100, 0), (340, 140, 0), (300, 140, 0)], float), 300.0)
    keys = lambda guid: [f.key for f, _v in s.operation_options(guid).fields]  # noqa: E731
    assert "Vehicle" in keys(el.GlobalId) and "Turnaround" not in keys(el.GlobalId)
    assert "Vehicle" not in keys(area.GlobalId)  # (an Area is not driven along)
    field = next(f for f, _v in s.operation_options(el.GlobalId).fields if f.key == "Vehicle")
    assert [c[0] for c in field.choices] == ["", "car", "fire"]
    sig = repr(grading.params(el))
    assert s.set_operation_option(el.GlobalId, "Vehicle", "fire") == el.GlobalId
    assert vehicles.of(el) == "fire" and repr(grading.params(el)) == sig  # (its grading is as it was)
    assert "Turnaround" in keys(el.GlobalId)
    item = s.rails.rail_preview(guids=[el.GlobalId])[el.GlobalId]
    assert item["note"] == "" and "VehiclePath" in item["lines"] and "BaseEdge" in item["lines"]
    path = item["lines"]["VehiclePath"][0]
    assert path.shape[1] == 3 and np.isfinite(path).all()
    # a 30 ft radius corner is tighter than a fire apparatus steers, and its body leaves a 24 ft way there
    said = item["vehicle"]
    assert said.startswith("Fire apparatus") and "too tight" in said and "needs a turnaround" in said
    assert "VehicleOver" in item["lines"] and "leaves the travelled way" in said
    assert said in s.operation_options(el.GlobalId).lines
    s.set_operation_option(el.GlobalId, "Vehicle", "car")  # (the car makes it, on the same way)
    item = s.rails.rail_preview(guids=[el.GlobalId])[el.GlobalId]
    assert "fits the travelled way and its turns" in item["vehicle"] and "VehicleOver" not in item["lines"]
    before = len(hardscape.elements(p, s.sid))
    s.set_operation_option(el.GlobalId, "Turnaround", "hammerhead")
    (new,) = hardscape.elements(p, s.sid)[before:]
    shape = hardscape.footprint(p, new, s.sid)
    assert "hammerhead turnaround" in new.Name and shape.bounds == pytest.approx(
        (140.0, 210.0, 260.0, 240.0), abs=0.5
    )
    s.set_operation_option(el.GlobalId, "Vehicle", "")
    assert "VehiclePath" not in s.rails.rail_preview(guids=[el.GlobalId])[el.GlobalId]["lines"]
    # the list in Lib: removed, the Alignments that had it have none
    s.set_operation_option(el.GlobalId, "Vehicle", "fire")
    assert "1 Alignment had it" in listkinds.get("vehicles").remove(s, "fire") and vehicles.of(el) == ""
