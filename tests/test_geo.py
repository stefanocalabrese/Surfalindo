import pytest
from surfalindo.geo import angular_diff, coast_bearing, shore_normal_from_coast, grid_cell, GRID_DEG


def test_angular_diff_is_shortest_arc():
    assert angular_diff(10, 350) == pytest.approx(20)
    assert angular_diff(350, 10) == pytest.approx(20)
    assert angular_diff(0, 180) == pytest.approx(180)
    assert angular_diff(90, 90) == pytest.approx(0)


def test_angular_diff_never_exceeds_180():
    for a in range(0, 360, 7):
        for b in range(0, 360, 11):
            assert 0 <= angular_diff(a, b) <= 180


def test_coast_bearing_due_east():
    # same latitude, increasing longitude -> heading ~90 degrees
    assert coast_bearing((40.0, 1.0), (40.0, 2.0)) == pytest.approx(90, abs=0.5)


def test_shore_normal_is_ninety_right_of_coast():
    assert shore_normal_from_coast(60.0) == pytest.approx(150.0)
    assert shore_normal_from_coast(330.0) == pytest.approx(60.0)


def test_grid_cell_snaps_to_open_meteo_resolution():
    # 0.083 deg grid: nearby points collapse to one cell
    a = grid_cell(40.0100, 1.0100)
    b = grid_cell(40.0300, 1.0400)
    assert a == b


def test_grid_cell_separates_distant_points():
    assert grid_cell(40.00, 1.00) != grid_cell(41.00, 2.00)


def test_grid_deg_matches_open_meteo_marine_resolution():
    # Open-Meteo's marine grid is 1/12 deg. A decimal approximation like
    # 0.083 drifts out of phase with the real grid over many cells.
    assert GRID_DEG == 1.0 / 12.0
