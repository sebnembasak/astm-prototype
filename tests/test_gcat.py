from ingest.gcat import RegisteredPayload, parse_registry

PAYLOADS = [
    "#JCAT\tName\tCategory",
    "# Updated 2026 Dec 26",
    "S25544\tZarya\tSS",
    "S101169\tStarlink 38464\tCOM?",
    "S00005\tGone\tSCI/TECH",
    "A00012\tAuxiliary\tTECH",
]
OBJECTS = [
    "#JCAT\tName\tState\tDDate\tPeriod\tPerigee\tApogee\tInc",
    "# Updated 2026 Dec 26",
    'S25544\tZarya "ISS\tUS\t-\t92.90\t 413\t 421\t 51.63',
    "S101169\tStarlink 38464\t-\t-\t-\t-\t-\t-",
    "S00005\tGone\tUS\t1960 Jan  1\t92.9\t413\t421\t51.6",
    "A00012\tAuxiliary\tUS\t-\t92.9\t413\t421\t51.6",
    "S00006\tRocket\tUS\t-\t92.9\t413\t421\t51.6",
]


def test_registry_lists_the_catalogued_payloads_in_space():
    station, starlink = parse_registry(PAYLOADS, OBJECTS)

    assert station[:5] == (25544, 'Zarya "ISS', "Spaceship", "US", 51.63)
    assert round(station.eccentricity, 5) == 0.00059
    assert starlink == RegisteredPayload(101169, "Starlink 38464", "Communications", None, None, None, None)
