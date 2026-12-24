const TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

/** Creates a world map in the given element; the stylesheet turns the light tiles dark. */
export function createMap(elementId, center) {
    const map = L.map(elementId, { zoomControl: false }).setView(center, 2);
    L.control.zoom({ position: 'topright' }).addTo(map);
    L.tileLayer(TILE_URL, { maxZoom: 19, attribution: ATTRIBUTION, className: 'dark-tiles' }).addTo(map);
    return map;
}
