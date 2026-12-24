const DEG = Math.PI / 180;
const LONGITUDE_STEP = 1;
const MS_PER_DAY = 86400000;
const J2000_MS = Date.UTC(2000, 0, 1, 12);

const daysSinceJ2000 = time => (time - J2000_MS) / MS_PER_DAY;

/**
 * Greenwich mean sidereal time (radians, IAU 1982): the angle between the TEME x axis of SGP4
 * and the prime meridian. UTC stands in for UT1, which is at most 0.9 s (0.004°) away.
 */
export function siderealAngle(time) {
    const days = daysSinceJ2000(time);
    const centuries = days / 36525;
    const degrees = 280.46061837 + 360.98564736629 * days + 0.000387933 * centuries ** 2;
    return (degrees % 360) * DEG;
}

/** Unit vector [x, y, z] towards the Sun in the equatorial frame of date, good to about 0.01°. */
export function sunDirection(time) {
    const days = daysSinceJ2000(time);
    const meanLongitude = 280.460 + 0.9856474 * days;
    const anomaly = (357.528 + 0.9856003 * days) * DEG;
    const longitude = (meanLongitude + 1.915 * Math.sin(anomaly) + 0.020 * Math.sin(2 * anomaly)) * DEG;
    const obliquity = (23.439 - 0.0000004 * days) * DEG;
    return [
        Math.cos(longitude),
        Math.cos(obliquity) * Math.sin(longitude),
        Math.sin(obliquity) * Math.sin(longitude),
    ];
}

/**
 * Outline [lat, lon] of the night side on a cylindrical map, over the longitudes `west` to `east`.
 * On its edge the centre of the Sun is on the horizon.
 */
export function nightOutline(time, west, east) {
    const [x, y, z] = sunDirection(time);
    const sunLongitude = Math.atan2(y, x) - siderealAngle(time);
    const slope = z / Math.hypot(x, y);  // Tangent of the solar declination
    const outline = [];
    for (let lon = west; lon <= east; lon += LONGITUDE_STEP) {
        outline.push([Math.atan(-Math.cos(lon * DEG - sunLongitude) / slope) / DEG, lon]);
    }
    const darkPole = z > 0 ? -90 : 90;
    return [...outline, [darkPole, east], [darkPole, west]];
}
