# Technical Guide

[Türkçe](TEKNIK.md) | [Home](../README.en.md)

* [Architecture](#architecture)
* [Methods](#methods)
* [Data](#data)
* [Development](#development)
* [Public demo: Render](#public-demo-render)

## Architecture

```mermaid
flowchart TB
    UI[Interface<br/>dashboard] -->|HTTP| API[Endpoints<br/>backend/api]
    API --> JOBS[Job queue<br/>backend/jobs.py]
    API --> SVC[Business logic<br/>service]
    JOBS --> SVC
    SVC --> CALC[Calculations<br/>processing, planner]
    SVC --> REPO[SQL queries<br/>backend/repositories]
    SVC --> ING[Downloads<br/>ingest]
    REPO --> DB[(SQLite)]
```

| Directory | Responsibility |
| :--- | :--- |
| `backend/api` | HTTP endpoints, input validation and error messages |
| `backend/services.py` | The only place where services are created and connected |
| `backend/repositories` | All SQL queries |
| `backend/models` | Database connection and versioned schema migrations |
| `backend/snapshot.py` | Building the ready-made database and downloading it on the first start |
| `service` | Business logic |
| `processing` | Orbits, encounters, maneuvers and passes |
| `planner` | Optimization of avoidance maneuvers and station capacity |
| `ingest` | Reading CelesTrak and GCAT data |
| `dashboard/assets/js` | Interface. `views/` holds the code of each page |

Long calculations run one after another in the background. A `POST` request returns `202` and a job id, and `GET /jobs/{id}` returns the result. A job that is already running is not started twice. Jobs are kept in memory, so the application must run as a single process.

## Methods

### Collision screening

1. The two-hour window is sampled every 30 seconds. A KD-tree finds the objects that are close to each other at each step (`processing/pruner.py`).
2. SGP4 and Brent's method give the time and distance of the closest approach of the remaining pairs (`processing/conjunction.py`).
3. The collision probability uses the short-encounter assumption and the first term of Chan's series (`processing/collision_probability.py`). Public orbit data has no uncertainty, so the position error is estimated from the age of the data.

Objects with data older than three days are not screened, and passes beyond 5 km are not stored. Each encounter can be downloaded as a CDM file in the CCSDS 508.0-B-1 format.

### Avoidance maneuver

`planner/optimizer.py` searches for the smallest velocity change that reaches both the requested distance and a collision probability of 10⁻⁵. The time and direction of the burn are chosen together, and the closest approach is calculated again after the maneuver. The result is given in RTN components.

### Maneuver detection

`processing/maneuver_detection.py` compares two consecutive records of a satellite. The effects of drag, the Sun and the Moon are calculated with SGP4 in both directions and removed. The remaining change counts as a maneuver if it exceeds a fixed minimum, the uncertainty of the drag prediction and the usual noise of the satellite.

Debris, rocket bodies and records more than 14 days apart are not compared. In a test with a median of 3 days between records, 21 of 2,299 pieces of debris (0.9%), which cannot maneuver, exceeded the threshold.

### Classification

* **Purpose:** Taken from the GCAT registry if possible, otherwise from the common purpose of satellites with the same family name. A random forest estimates the purpose of the rest from their orbit. The source is shown next to each result.
* **Model performance:** Trained on 18,998 satellites of 1,541 families. On families it has never seen, the accuracy is 44% and the macro F1 score is 0.22. Always answering with the most common purpose gives 26%. Satellites of one family are never in both the training and the test set. Otherwise the result would only measure how well the model recognizes Starlink.
* **Orbit type:** Fixed rules based on altitude, period and eccentricity.
* **Unusual orbits:** An isolation forest marks the 3% that differ most from the catalogue.

### Ground stations

Passes are calculated from the elevation of the satellite above the horizon. The longest total contact the stations can provide is solved exactly as a maximum flow problem (`planner/ground_scheduler.py`). New stations are added one by one, each time choosing the candidate that gains the most contact.

For Sun-synchronous satellites, the first polar station makes the largest difference. The table shows the unmet share of a need of 30 minutes of contact per satellite and day (data of 2 July 2026):

| Satellites | Ankara | Ankara and Konya | Ankara and Svalbard |
| :---: | :---: | :---: | :---: |
| 3 | 27.5% | 21.6% | 0.0% |
| 10 | 56.1% | 42.1% | 0.4% |
| 30 | 47.0% | 34.0% | 0.1% |
| 80 | 64.5% | 46.0% | 0.1% |

Switching time between satellites and weather are not included, so the result is an upper bound.

### Maintenance planning

The next seven days are searched in steps of 30 minutes, and the lost contact is calculated for each start time. Satellites with a shorter remaining lifetime weigh more. The lifetime is a rough estimate from the drag coefficient B* and an exponential atmosphere model (`processing/orbital_lifetime.py`).

### Globe

* The Earth is drawn in its real shape, the WGS84 ellipsoid. Orbits have the same scale. Only the dots are enlarged.
* The angle of the Earth comes from Greenwich sidereal time, and the edge of the night from the current direction of the Sun.
* The browser calculates all positions with SGP4 in steps of three minutes. The graphics card fills in the motion between them from position and velocity.
* The whole catalogue is downloaded once and takes about 1 MB. It is not downloaded again until it changes.

The code is in `globe.js`, `astronomy.js` and `ephemeris.js`.

## Data

| Data | Source | Renewal |
| :--- | :--- | :--- |
| Orbits | [CelesTrak](https://celestrak.org) | Each list at most every two hours |
| Purpose and country | [GCAT](https://planet4589.org/space/gcat) by J. McDowell, CC BY 4.0 | When the model is trained, at most once a day |
| Candidate stations | `ground_scheduling_config.py` | Real coordinates, hypothetical stations |

### Switch to CSV

According to [CelesTrak](https://celestrak.org/usage-policy.php), the five-digit satellite numbers ran out on 11 July 2026. New objects have six digits and are not published in the classic TLE format, so ASTM downloads the data as CSV. On 24 December 2026, all 183 objects added in the previous 30 days had six digits.

The database still stores two-line TLEs. Six-digit numbers are written in Alpha-5, so 101460 becomes `A1460`. The interface and the API always show the full number. The conversion moved the 183 new objects by at most 0.7 m at the time of the comparison.

### Ready-made database

GitHub Actions prepares a current database twice a day (`.github/workflows/snapshot.yml`). It downloads the orbits, detects maneuvers, screens for collisions and classifies the catalogue. The result is the file `astm.db.gz` under [Releases](https://github.com/sebnembasak/astm-prototype/releases/tag/data).

* The application downloads the file only if it has no database yet and never replaces existing data.
* If the file cannot be reached, the application downloads the orbits from CelesTrak itself.
* If one of the lists cannot be fetched, no new file is published and the previous one stays.
* The file holds the orbit archive of the last three days. It does not hold the trained model, so press **Modeli eğit** (train the model) before classifying again.

## Development

You need Python 3.12 and Git.

```bash
git clone https://github.com/sebnembasak/astm-prototype
cd astm-prototype
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn main:app --reload
```

The interface opens at [localhost:8000](http://localhost:8000) and the API reference at [localhost:8000/docs](http://localhost:8000/docs). `GET /health` returns 200 if the database can be read and 503 if not. Data older than 12 hours is renewed on startup.

Tests and linting:

```bash
pytest
ruff check .
```

The tests do not use the internet. Dependencies are declared in `pyproject.toml`, and the lock files are generated with `pip-tools`:

```bash
pip-compile --strip-extras -o requirements.txt pyproject.toml
pip-compile --extra dev --strip-extras -o requirements-dev.txt pyproject.toml
```

### Settings

Settings are read from environment variables or a `.env` file. Copy `.env.example` to start.

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ASTM_API_KEY` | none | Key for starting operations when other computers can reach the server |
| `ASTM_PUBLIC_DEMO` | `false` | Everyone can start calculations without a key, data comes only from the ready-made file |
| `ASTM_ALLOWED_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Addresses that may call the API from a browser |
| `ASTM_DATA_DIR` | `data` | Directory of the database and the model |
| `ASTM_DASHBOARD_DIR` | `dashboard` | Directory of the interface files |
| `ASTM_SNAPSHOT_URL` | GitHub Releases | Ready-made database, not downloaded if empty |
| `ASTM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

You do not need a key on your own computer. On a server without a key, operations that change data or start calculations cannot be used remotely.

The database schema is updated on startup. A backup named `astm.v<version>.bak.db` is saved in the data directory first.

## Public demo: Render

[astm-prototype.onrender.com](https://astm-prototype.onrender.com) runs on the free plan of [Render](https://render.com) with the settings in `render.yaml`. To publish your own copy, choose **New > Blueprint** in Render and select the repository.

| Limit | Effect |
| :--- | :--- |
| Sleeps after 15 minutes without visitors | The next first page can take more than a minute |
| One tenth of a processor | Calculations of seconds can take minutes. They run one after another, and at most 10 jobs wait |
| 512 MB of memory | The calculations visitors can start were tested, the highest use was 440 MB |
| 5 GB of traffic per month | A first visit downloads about 1 MB, so this covers roughly 4,500 first visits |
| No permanent disk | Results are deleted when it sleeps, and the ready-made database is downloaded again on the next start |

In the demo, the buttons for updating orbits, training the model and classifying the catalogue are disabled because that data arrives with the ready-made file. Adding ground stations is disabled too.
