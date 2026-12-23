"""Defaults for ground-station pass prediction and capacity planning."""

DEFAULT_MIN_ELEVATION_DEG = 10.0
DEFAULT_STATION_ALT_KM = 0.0
# AOS/LOS are interpolated between samples, so 60 s is accurate enough for multi-minute passes.
DEFAULT_PASS_SCAN_STEP_SECONDS = 60

DEFAULT_SCENARIO_DURATION_HOURS = 24
# Contact time each satellite needs per day.
DEFAULT_CONTACT_MINUTES_PER_DAY = 30
SCENARIO_SATELLITE_COUNTS = [3, 10, 30, 80]
SCENARIO_STATION_COUNTS = [1, 2, 3]

# Scenarios use real catalogue objects closest to a typical small-satellite SSO profile.
REFERENCE_ORBIT_ALTITUDE_KM = 525.0
REFERENCE_ORBIT_INCLINATION_DEG = 97.5

# Polar and sun-synchronous LEO band.
ORBIT_FILTER_INCLINATION_RANGE_DEG = (90.0, 100.0)
ORBIT_FILTER_ALTITUDE_RANGE_KM = (400.0, 700.0)

TARGET_UNMET_REDUCTION_PCT = 50.0
NEGLIGIBLE_UNMET_RATIO = 0.01  # Below this no further station is suggested.
MAX_ADDITIONAL_STATIONS_SEARCH = 10

# Ordered pool of candidate stations; scenarios with N stations use the first N.
CANDIDATE_GROUND_STATIONS = [
    {"name": "Ankara", "lat_deg": 39.93, "lon_deg": 32.86},
    {"name": "Konya",  "lat_deg": 37.87, "lon_deg": 32.49},
    {"name": "Svalbard", "lat_deg": 78.23, "lon_deg": 15.39},
    {"name": "Punta Arenas", "lat_deg": -53.16, "lon_deg": -70.91},
    {"name": "Singapore", "lat_deg": 1.35, "lon_deg": 103.82},
    {"name": "Fairbanks", "lat_deg": 64.84, "lon_deg": -147.72},
    {"name": "Cape Town", "lat_deg": -33.92, "lon_deg": 18.42},
    {"name": "Wellington", "lat_deg": -41.29, "lon_deg": 174.78},
    {"name": "Reykjavik", "lat_deg": 64.13, "lon_deg": -21.82},
    {"name": "Quito", "lat_deg": -0.18, "lon_deg": -78.47},
    {"name": "Perth", "lat_deg": -31.95, "lon_deg": 115.86},
    {"name": "Toronto", "lat_deg": 43.65, "lon_deg": -79.38},
    {"name": "Tokyo", "lat_deg": 35.68, "lon_deg": 139.65},
]
