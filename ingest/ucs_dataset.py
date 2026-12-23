"""Reader of the UCS Satellite Database.

Dataset: https://www.kaggle.com/datasets/mexwell/ucs-satellite-database/data
"""

from pathlib import Path

import pandas as pd

from processing.object_type import satellite_family
from processing.orbital_elements import EARTH_RADIUS_KM, semi_major_axis_km

ORBIT_FEATURES = ["inclination_deg", "eccentricity", "period_min", "perigee_km", "apogee_km"]

_COLUMNS = {
    "Name of Satellite, Alternate Names": "name",
    "NORAD Number": "norad_id",
    "Country of Operator/Owner": "country",
    "Purpose": "purpose",
    "Inclination (degrees)": "inclination_deg",
    "Eccentricity": "eccentricity",
    "Period (minutes)": "period_min",
}
_PURPOSE_ALIASES = {"Technology Demonstration": "Technology Development"}
_MIN_PERIOD_MIN = 84.4  # Orbital period at the Earth's surface.


def load_ucs_dataset(path: Path) -> pd.DataFrame:
    """Read the satellites with a usable orbit and purpose.

    Combined purposes such as ``Communications/Navigation`` keep the first one.
    Perigee and apogee are derived from the period, as they are for TLEs.
    """
    raw = pd.read_csv(path, sep=";", on_bad_lines="skip", low_memory=False, encoding="latin-1")
    raw.columns = raw.columns.str.strip()
    data = raw[list(_COLUMNS)].rename(columns=_COLUMNS)

    for column in ("inclination_deg", "eccentricity", "period_min", "norad_id"):
        text = data[column].astype(str).str.replace(",", ".", regex=False).str.replace('"', "", regex=False)
        data[column] = pd.to_numeric(text, errors="coerce")
    data["purpose"] = data["purpose"].str.split("/").str[0].str.strip().replace(_PURPOSE_ALIASES)
    data = data.dropna(subset=["name", "purpose", "inclination_deg", "eccentricity", "period_min"])
    data = data[(data["period_min"] > _MIN_PERIOD_MIN) & data["eccentricity"].between(0, 1, inclusive="left")]

    semi_major = semi_major_axis_km(data["period_min"])
    return data.assign(
        family=data["name"].map(satellite_family),
        perigee_km=semi_major * (1 - data["eccentricity"]) - EARTH_RADIUS_KM,
        apogee_km=semi_major * (1 + data["eccentricity"]) - EARTH_RADIUS_KM,
    ).reset_index(drop=True)
