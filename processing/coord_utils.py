from datetime import datetime

from astropy import units as u
from astropy.coordinates import ITRS, TEME, CartesianRepresentation, EarthLocation
from astropy.time import Time


def teme_pos_to_latlon(r_km, time_utc: datetime):
    """Geodetic WGS84 latitude, longitude (deg) and height (km) of a TEME position.

    Longitude is wrapped to [-180, 180) so ground tracks break at the
    antimeridian rather than at 0/360.
    """
    t = Time(time_utc.strftime('%Y-%m-%dT%H:%M:%S.%f'), format="isot", scale="utc")
    teme = TEME(CartesianRepresentation([x * 1000.0 for x in r_km] * u.m), obstime=t)
    itrs = teme.transform_to(ITRS(obstime=t))

    geodetic = EarthLocation.from_geocentric(itrs.x, itrs.y, itrs.z).to_geodetic()
    lat = geodetic.lat.to(u.deg).value
    lon = geodetic.lon.wrap_at(180 * u.deg).to(u.deg).value
    alt_km = geodetic.height.to(u.km).value
    return lat, lon, alt_km
