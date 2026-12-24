import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { siderealAngle, sunDirection } from './astronomy.js';
import { positionOf, stateOf } from './ephemeris.js';
import { PAIR_COLORS } from './ui.js';

const EARTH_RADIUS_KM = 6378.137;
const POLAR_RATIO = 1 - 1 / 298.257223563;  // WGS84
const TEXTURES = 'https://cdn.jsdelivr.net/npm/three-globe@2.31.0/example/img/';
const MAX_PIXEL_RATIO = 1.5;
const FLIGHT_MS = 2200;
const OVERVIEW_DISTANCE = 4.1;
const ENCOUNTER_DISTANCE = 3;
const TUBE_RADIUS = 0.0022;  // Orbit and marker sizes as seen from ENCOUNTER_DISTANCE
const MARKER_RADIUS = 0.011;
const NARROW_PX = 800;
const PICK_RADIUS_PX = 14;

/** Object filters: whether a state belongs to them, and the camera distance that shows them. */
export const OBJECT_GROUPS = [
    { label: 'LEO', includes: state => state[1] <= 1, distance: 4.1 },
    { label: 'MEO', includes: state => state[1] === 2, distance: 15 },
    { label: 'GEO', includes: state => state[1] === 3, distance: 20 },
    { label: 'HEO', includes: state => state[1] === 4, distance: 17 },
    { label: 'Enkaz', includes: isDebris, distance: 4.1 },
];

/** Whether a state belongs to debris or a rocket body. */
function isDebris(state) {
    return state[8] === 1 || state[8] === 2;
}

const middleOf = path => path[(path.length - 1) / 2];
/** TEME kilometres to scene units: Earth radii with y towards the north pole. */
const toScene = ([x, y, z]) => new THREE.Vector3(x, z, -y).divideScalar(EARTH_RADIUS_KM);

const EARTH_VERTEX = `
    varying vec2 vUv; varying vec3 vNormal, vWorld;
    void main() {
        vUv = uv;
        vNormal = mat3(modelMatrix) * normal;
        vWorld = (modelMatrix * vec4(position, 1.)).xyz;
        gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.);
    }`;

// Day and night meet in the twilight zone, between the Sun at 6° below and 12° above the horizon.
const EARTH_FRAGMENT = `
    uniform sampler2D day, night; uniform vec3 sun;
    varying vec2 vUv; varying vec3 vNormal, vWorld;
    void main() {
        vec3 normal = normalize(vNormal), toCamera = normalize(cameraPosition - vWorld);
        float height = dot(normal, sun), daylight = smoothstep(-.105, .208, height);
        vec3 color = texture2D(day, vUv).rgb * (.12 + 1.25 * max(height, 0.)) * daylight
            + pow(texture2D(night, vUv).rgb, vec3(1.25)) * 1.5 * (1. - daylight);
        color += vec3(.28, .5, .85) * pow(1. - max(dot(normal, toCamera), 0.), 3.) * (.12 + daylight) * .9;
        gl_FragColor = vec4(color, 1.);
        #include <colorspace_fragment>
    }`;

const AIR_FRAGMENT = `
    uniform vec3 sun; varying vec3 vNormal, vWorld;
    void main() {
        float edge = max(-dot(normalize(vNormal), normalize(cameraPosition - vWorld)), 0.);
        float light = .08 + smoothstep(-.25, .4, dot(vNormal, sun));
        gl_FragColor = vec4(.35, .6, 1., pow(edge * 2.6, 2.2) * light * .75);
    }`;

// Objects in the shadow of the Earth are drawn darker.
const OBJECT_VERTEX = `
    attribute vec3 velocity, nextPosition, nextVelocity; attribute float chosen, debris;
    uniform float s, h, pixelRatio, opacity; uniform bool filtered; uniform vec3 sun;
    varying float vAlpha; varying vec3 vColor;
    void main() {
        float r = 1. - s;
        vec3 teme = (1. + 2. * s) * r * r * position + s * r * r * h * velocity
            + s * s * (3. - 2. * s) * nextPosition - s * s * r * h * nextVelocity;
        vec3 place = vec3(teme.x, teme.z, -teme.y) / ${EARTH_RADIUS_KM};
        float along = dot(place, sun);
        bool eclipsed = along < 0. && length(place - along * sun) < 1.;
        bool emphasised = filtered && chosen > .5;
        vAlpha = (chosen > .5 ? (eclipsed ? .42 : .95) : .07) * opacity;
        vColor = debris > .5 ? vec3(.47, .64, .8) : vec3(1., .97, .9);
        vec4 view = viewMatrix * vec4(place, 1.);
        gl_Position = projectionMatrix * view;
        gl_PointSize = pixelRatio * clamp((emphasised ? 9. : 6.) / -view.z, emphasised ? 2.2 : 1.15, 4.);
    }`;

const OBJECT_FRAGMENT = `
    varying float vAlpha; varying vec3 vColor;
    void main() {
        gl_FragColor = vec4(vColor, vAlpha * smoothstep(.5, .3, length(gl_PointCoord - .5)));
    }`;

/** Sphere whose vertices lie on the WGS84 ellipsoid at the geodetic latitudes of the map images. */
function earthGeometry() {
    const geometry = new THREE.SphereGeometry(1, 128, 96);
    const { position, normal } = geometry.attributes;
    const eccentricitySq = 1 - POLAR_RATIO ** 2;
    for (let i = 0; i < position.count; i++) {
        const [x, y, z] = [normal.getX(i), normal.getY(i), normal.getZ(i)];
        const radius = 1 / Math.sqrt(1 - eccentricitySq * y * y);
        position.setXYZ(i, radius * x, radius * POLAR_RATIO ** 2 * y, radius * z);
    }
    return geometry;
}

/** The Earth with every catalogued object at its SGP4 position. */
export class Globe {
    #container; #renderer; #controls; #flight = null; #pair = null; #group = null; #frameIndex = null;
    #scene = new THREE.Scene();
    #camera = new THREE.PerspectiveCamera(38, 1, 0.01, 100);
    #sun = new THREE.Vector3(1, 0, 0);
    #earth; #objects; #orbits = new THREE.Group();
    #reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

    constructor(container) {
        this.#container = container;
        this.#renderer = new THREE.WebGLRenderer({ antialias: true });
        this.#renderer.setPixelRatio(Math.min(devicePixelRatio, MAX_PIXEL_RATIO));
        container.append(this.#renderer.domElement);

        this.#controls = new OrbitControls(this.#camera, this.#renderer.domElement);
        Object.assign(this.#controls, {
            enableDamping: true, enablePan: false, minDistance: 1.4, maxDistance: 26, rotateSpeed: 0.5, autoRotateSpeed: 0.25,
        });
        this.#addEarth();
        this.#addObjects();
        this.#scene.add(this.#orbits);
        new ResizeObserver(() => this.#resize()).observe(container);
    }

    #texture(file) {
        const texture = new THREE.TextureLoader().load(TEXTURES + file);
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.anisotropy = 8;
        return texture;
    }

    #addEarth() {
        const sun = { value: this.#sun };
        this.#earth = new THREE.Mesh(earthGeometry(), new THREE.ShaderMaterial({
            uniforms: {
                day: { value: this.#texture('earth-blue-marble.jpg') },
                night: { value: this.#texture('earth-night.jpg') },
                sun,
            },
            vertexShader: EARTH_VERTEX, fragmentShader: EARTH_FRAGMENT,
        }));
        const air = new THREE.Mesh(new THREE.SphereGeometry(1.035, 96, 64), new THREE.ShaderMaterial({
            side: THREE.BackSide, transparent: true, depthWrite: false,
            uniforms: { sun }, vertexShader: EARTH_VERTEX, fragmentShader: AIR_FRAGMENT,
        }));
        this.#scene.add(this.#earth, air);
    }

    #addObjects() {
        this.#objects = new THREE.Points(new THREE.BufferGeometry(), new THREE.ShaderMaterial({
            transparent: true, depthWrite: false,
            uniforms: {
                s: { value: 0 }, h: { value: 1 }, filtered: { value: false }, opacity: { value: 1 },
                pixelRatio: { value: this.#renderer.getPixelRatio() }, sun: { value: this.#sun },
            },
            vertexShader: OBJECT_VERTEX, fragmentShader: OBJECT_FRAGMENT,
        }));
        this.#objects.frustumCulled = false;
        this.#scene.add(this.#objects);
    }

    /** Copies both ends of an interval to the graphics card, matched by NORAD id. */
    #uploadInterval({ index, from, to }) {
        this.#frameIndex = index;
        const names = ['position', 'velocity', 'nextPosition', 'nextVelocity'];
        const arrays = names.map(() => new Float32Array(from.count * 3));
        const debris = new Float32Array(from.count);
        let i = 0;
        for (const noradId of from.rows.keys()) {
            const start = stateOf(from, noradId);
            const end = stateOf(to, noradId);
            if (end) {  // Otherwise the object stays at the origin, hidden inside the Earth.
                arrays[0].set(start.subarray(2, 5), i * 3);
                arrays[1].set(start.subarray(5, 8), i * 3);
                arrays[2].set(end.subarray(2, 5), i * 3);
                arrays[3].set(end.subarray(5, 8), i * 3);
            }
            debris[i++] = isDebris(start);
        }
        const geometry = new THREE.BufferGeometry();
        names.forEach((name, k) => geometry.setAttribute(name, new THREE.BufferAttribute(arrays[k], 3)));
        geometry.setAttribute('debris', new THREE.BufferAttribute(debris, 1));
        geometry.setAttribute('chosen', new THREE.BufferAttribute(this.#chosenIn(from), 1));
        this.#objects.geometry.dispose();
        this.#objects.geometry = geometry;
    }

    #isChosen(state) {
        return this.#group === null || OBJECT_GROUPS[this.#group].includes(state);
    }

    #chosenIn(frame) {
        return Float32Array.from(frame.rows.keys(), noradId => this.#isChosen(stateOf(frame, noradId)));
    }

    #resize() {
        const { clientWidth: width, clientHeight: height } = this.#container;
        if (!width) return;
        this.#renderer.setSize(width, height);
        this.#camera.aspect = width / height;
        if (width > NARROW_PX) {  // Leave room for the list on the left and the timeline below.
            this.#camera.setViewOffset(width, height, -width * (this.#pair?.length === 2 ? 0.03 : 0.1), height * 0.07, width, height);
        } else {
            this.#camera.clearViewOffset();
        }
        this.#camera.updateProjectionMatrix();
    }

    /** Overview from a point that shows both the day and the night side. */
    #overview(time) {
        const direction = toScene(sunDirection(time)).applyAxisAngle(new THREE.Vector3(0, 1, 0), 0.8);
        return direction.setY(direction.length() * 0.42).normalize();
    }

    #flyTo(direction, distance) {
        const from = this.#camera.position;
        this.#flight = {
            start: performance.now(), fromDirection: from.clone().normalize(), fromDistance: from.length(),
            turn: new THREE.Quaternion().setFromUnitVectors(from.clone().normalize(), direction.clone().normalize()),
            distance,
        };
        this.#controls.enabled = false;
    }

    showOverview(time, immediately = false) {
        this.#setPair(null);
        this.#setGroup(null);
        if (immediately) this.#camera.position.copy(this.#overview(time)).multiplyScalar(OVERVIEW_DISTANCE);
        else this.#flyTo(this.#overview(time), OVERVIEW_DISTANCE);
    }

    /** Emphasises one entry of `OBJECT_GROUPS`. */
    showGroup(index) {
        this.#setPair(null);
        this.#setGroup(index);
        const direction = this.#camera.position.clone();
        this.#flyTo(direction.setY(direction.length() * 0.5), OBJECT_GROUPS[index].distance);
    }

    /** Draws both orbits of an encounter (TEME km over one revolution around the closest approach). */
    showEncounter(objects) {
        this.#setGroup(null);
        this.#setPair(objects);
        this.#flyTo(this.#above(objects[0].orbit_km, 0.16), ENCOUNTER_DISTANCE);
    }

    /** Draws one orbit (TEME km over one revolution) with the satellite at its middle, all of it in view at `time` (ms). */
    showOrbit(object, time) {
        const highest = Math.max(...object.orbit_km.map(point => toScene(point).length()));
        const distance = Math.min(highest * 3.6, this.#controls.maxDistance);
        this.#setPair([object], distance / ENCOUNTER_DISTANCE);
        const sun = toScene(sunDirection(time));
        const [direction] = [0.9, -0.9].map(tilt => this.#above(object.orbit_km, tilt))
            .sort((a, b) => b.dot(sun) - a.dot(sun));  // From the sunlit side of the orbit
        if (this.#camera.position.lengthSq()) this.#flyTo(direction, distance);
        else this.#camera.position.copy(direction.setLength(distance));
    }

    /** Draws the orbit of one object without moving the camera, or none. */
    traceOrbit(object) {
        this.#setPair(object && [object], this.#camera.position.length() / ENCOUNTER_DISTANCE);
    }

    /** Direction of the middle of a path, moved off the orbital plane by `tilt`. */
    #above(path, tilt) {
        const middle = toScene(middleOf(path)).normalize();
        const normal = toScene(path[(path.length - 1) / 2 - 12]).cross(middle).normalize();
        return middle.addScaledVector(normal, tilt);
    }

    #setGroup(index) {
        this.#group = index;
        this.#objects.material.uniforms.filtered.value = index !== null;
        this.#frameIndex = null;  // The next frame marks the chosen objects.
    }

    #setPair(objects, scale = 1) {
        this.#orbits.traverse(item => { item.geometry?.dispose(); item.material?.dispose(); });
        this.#orbits.clear();
        this.#pair = objects?.map((object, i) => {
            const color = PAIR_COLORS[i];
            const curve = new THREE.CatmullRomCurve3(object.orbit_km.map(toScene));
            const orbit = new THREE.Mesh(
                new THREE.TubeGeometry(curve, 400, TUBE_RADIUS * scale, 6),
                new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.75 }),
            );
            const marker = new THREE.Mesh(
                new THREE.SphereGeometry(MARKER_RADIUS * scale, 20, 14), new THREE.MeshBasicMaterial({ color }),
            );
            marker.position.copy(toScene(middleOf(object.orbit_km)));
            this.#orbits.add(orbit, marker);
            return { noradId: object.norad_id, marker };
        }) ?? null;
        this.#objects.material.uniforms.opacity.value = objects ? 0.3 : 1;
        this.#resize();
    }

    /** Draws the Earth at `time` (ms) and, given an interval of the ephemeris, every object in it. */
    render(time, interval = null) {
        if (interval) this.#moveObjects(interval);
        const [x, y, z] = sunDirection(time);
        this.#sun.set(x, z, -y);
        this.#earth.rotation.y = siderealAngle(time);
        this.#moveCamera();
        this.#renderer.render(this.#scene, this.#camera);
    }

    #moveObjects(interval) {
        if (interval.index !== this.#frameIndex || this.#objects.geometry.attributes.debris.count !== interval.from.count) {
            this.#uploadInterval(interval);
        }
        const { s, h } = this.#objects.material.uniforms;
        s.value = interval.fraction;
        h.value = interval.stepSeconds;
        this.#pair?.forEach(({ noradId, marker }) => {
            const position = positionOf(interval, noradId);
            if (position) marker.position.copy(toScene(position));
        });
    }

    #moveCamera() {
        if (this.#flight) {
            const { start, fromDirection, fromDistance, turn, distance } = this.#flight;
            const progress = this.#reducedMotion ? 1 : Math.min(1, (performance.now() - start) / FLIGHT_MS);
            const eased = progress * progress * (3 - 2 * progress);
            this.#camera.position.copy(fromDirection)
                .applyQuaternion(new THREE.Quaternion().slerp(turn, eased))
                .multiplyScalar(fromDistance + (distance - fromDistance) * eased);
            if (progress === 1) {
                this.#flight = null;
                this.#controls.enabled = true;
            }
        }
        this.#controls.autoRotate = !this.#reducedMotion && !this.#pair && !this.#flight;
        this.#controls.update();
    }

    /** NORAD id of the visible object closest to a pixel, or null when none is within `PICK_RADIUS_PX`. */
    pick(x, y, interval) {
        const { clientWidth: width, clientHeight: height } = this.#container;
        const toClip = new THREE.Matrix4().multiplyMatrices(this.#camera.projectionMatrix, this.#camera.matrixWorldInverse);
        const point = new THREE.Vector3();
        const near = [];
        for (const noradId of interval.from.rows.keys()) {
            if (!this.#isChosen(stateOf(interval.from, noradId))) continue;
            const position = positionOf(interval, noradId);
            if (!position) continue;
            point.set(position[0], position[2], -position[1]).divideScalar(EARTH_RADIUS_KM).applyMatrix4(toClip);
            const distance = Math.hypot((point.x + 1) / 2 * width - x, (1 - point.y) / 2 * height - y);
            if (distance < PICK_RADIUS_PX) near.push({ noradId, position, distance });
        }
        near.sort((a, b) => a.distance - b.distance);
        return near.find(({ position }) => this.project(position))?.noradId ?? null;
    }

    /** Pixel position of a TEME point inside the container, or null behind the Earth. */
    project(positionKm) {
        const point = toScene(positionKm);
        const eye = this.#camera.position;
        const ray = point.clone().sub(eye);
        const distance = ray.length();
        const along = eye.dot(ray.normalize());
        const discriminant = along * along - (eye.lengthSq() - 1);
        if (discriminant > 0 && -along - Math.sqrt(discriminant) < distance) return null;
        point.project(this.#camera);
        if (point.z > 1) return null;
        return {
            x: (point.x + 1) / 2 * this.#container.clientWidth,
            y: (1 - point.y) / 2 * this.#container.clientHeight,
        };
    }
}
