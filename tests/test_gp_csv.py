"""The rows below are real Celestrak records, with the TLE published for the same object where there is one."""

import pytest

from ingest.gp_csv import decode_catalogue_number, encode_catalogue_number, parse_gp_csv, tle_epoch
from processing.propagator import tle_to_satrec
from tests.tle_samples import CSV_FIELDS

HEADER = ",".join(CSV_FIELDS)
IRIDIUM_33 = (
    "IRIDIUM 33,1997-051C,2026-12-23T05:43:11.908128,14.35209034,.0009895,86.3867,270.5781,72.3166,287.9110,"
    "0,U,24946,999,53220,.28677E-4,.102E-5,0"
)
IRIDIUM_33_TLE = (
    "IRIDIUM 33",
    "1 24946U 97051C   26357.23833227  .00000102  00000+0  28677-4 0  9996",
    "2 24946  86.3867 270.5781 0009895  72.3166 287.9110 14.35209034532202",
)
KUIPER = (
    "KUIPER-00656,2026-264B,2026-12-23T20:04:36.282720,15.35308664,.00191503,51.8813,36.2810,300.5545,59.3551,"
    "0,U,101460,999,580,-.50280492E-3,-.17966E-3,0"
)


def test_row_becomes_the_tle_published_for_the_same_object():
    assert parse_gp_csv(f"{HEADER}\n{IRIDIUM_33}\n") == ([IRIDIUM_33_TLE], 0)


def test_six_digit_object_is_usable_by_sgp4():
    [(name, line1, line2)], _ = parse_gp_csv(f"{HEADER}\n{KUIPER}\n")
    satrec = tle_to_satrec(line1, line2)

    assert (name, line1[2:7], satrec.satnum) == ("KUIPER-00656", "A1460", 101460)
    assert satrec.bstar == pytest.approx(-0.50280e-3)
    assert tle_epoch(line1).isoformat().startswith("2026-12-23T20:04:36.28")


@pytest.mark.parametrize("norad_id, field", [(5, "00005"), (99999, "99999"), (100000, "A0000"), (339999, "Z9999")])
def test_catalogue_number_round_trip(norad_id, field):
    assert encode_catalogue_number(norad_id) == field
    assert decode_catalogue_number(field) == norad_id


def test_broken_rows_do_not_affect_the_others():
    broken = [
        IRIDIUM_33[:60],
        IRIDIUM_33.replace("14.35209034", "nan"),
        IRIDIUM_33.replace("24946", "799500001"),
    ]

    records, rejected = parse_gp_csv("\n".join([HEADER, *broken, KUIPER]))

    assert [name for name, _, _ in records] == ["KUIPER-00656"]
    assert rejected == 3
    assert parse_gp_csv("No GP data found\n") == ([], 0)
