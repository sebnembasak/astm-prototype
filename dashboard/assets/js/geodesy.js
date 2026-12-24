const DEG = Math.PI / 180;
const EARTH_RADIUS_KM = 6371;
const OUTLINE_POINTS = 180;

/**
 * Outline [lat, lon] of the area over which a station sees satellites at `altitudeKm` higher than
 * `minElevation` degrees. Longitudes run on past ±180° so that the outline stays in one piece.
 */
export function visibilityOutline(lat, lon, altitudeKm, minElevation) {
    const elevation = minElevation * DEG;
    const radius = Math.acos(EARTH_RADIUS_KM * Math.cos(elevation) / (EARTH_RADIUS_KM + altitudeKm)) - elevation;
    const outline = [];
    let previous = null;
    for (let i = 0; i <= OUTLINE_POINTS; i++) {
        const bearing = 2 * Math.PI * i / OUTLINE_POINTS;
        const sinLat = Math.sin(lat * DEG) * Math.cos(radius) + Math.cos(lat * DEG) * Math.sin(radius) * Math.cos(bearing);
        let pointLon = lon + Math.atan2(
            Math.sin(bearing) * Math.sin(radius) * Math.cos(lat * DEG),
            Math.cos(radius) - Math.sin(lat * DEG) * sinLat,
        ) / DEG;
        if (previous !== null) pointLon += 360 * Math.round((previous - pointLon) / 360);
        previous = pointLon;
        outline.push([Math.asin(sinLat) / DEG, pointLon]);
    }
    const [first, last] = [outline[0], outline.at(-1)];
    const containsPole = Math.abs(last[1] - first[1]) > 180;
    if (containsPole) {
        const pole = lat > 0 ? 90 : -90;
        outline.push([pole, last[1]], [pole, first[1]]);
    }
    return outline;
}

/** Height (km) of a TEME or Earth-fixed position (km) above the WGS84 ellipsoid, to within some tens of metres. */
export function heightAbove([x, y, z]) {
    const radius = Math.hypot(x, y, z);
    return radius - 6378.137 * (1 - (z / radius) ** 2 / 298.257223563);
}
