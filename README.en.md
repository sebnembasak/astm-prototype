<div align="center">

<img src="dashboard/assets/img/logo.svg" width="72" alt="">

# ASTM

**An open source space traffic application that follows thousands of objects in orbit live and calculates their collision risks**

<a href="README.md"><img src="https://img.shields.io/badge/%F0%9F%87%B9%F0%9F%87%B7_Oku-T%C3%BCrk%C3%A7e-ffc24d?style=for-the-badge&labelColor=111" height="36" alt="Türkçe oku"></a>

<a href="https://astm-prototype.onrender.com"><img src="https://img.shields.io/badge/Live_demo-open-2f81f7?style=flat-square" alt="Live demo"></a>
<a href="#run-it-on-your-computer"><img src="https://img.shields.io/badge/Docker-one_command-2496ed?style=flat-square&logo=docker&logoColor=white" alt="Docker"></a>
<a href="https://github.com/sebnembasak/astm-prototype/actions/workflows/ci.yml"><img src="https://github.com/sebnembasak/astm-prototype/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="https://github.com/sebnembasak/astm-prototype/actions/workflows/snapshot.yml"><img src="https://github.com/sebnembasak/astm-prototype/actions/workflows/snapshot.yml/badge.svg" alt="Data update"></a>

<img src="docs/images/demo.gif" width="100%" alt="Satellites around the Earth and the moment two of them meet">

</div>

Every dot above is a real satellite or piece of debris, drawn at its calculated position. ASTM downloads the current orbits of these objects, finds the pairs that will come close in the next two hours, estimates the probability of a collision and suggests an avoidance maneuver if one is needed.

The project is a research prototype inspired by Goal 7 of the Turkish National Space Program, the observation and tracking of space objects from the ground. It is not an official project of any institution. The interface is in Turkish.

## Try it now

| | [Live demo](https://astm-prototype.onrender.com) | [Docker](#run-it-on-your-computer) |
| :--- | :--- | :--- |
| **Best for** | A quick look at the project | Real use |
| **Installation** | None, open the link | Docker and one command |
| **Data** | Renewed twice a day | Renewed whenever you want |
| **Speed** | Free server, long calculations can take minutes | As fast as your computer |
| **Your results** | Deleted when the server goes to sleep | Stay on your computer |

> [!NOTE]
> The demo goes to sleep after 15 minutes without visitors. The first page can then take more than a minute to open.

### Run it on your computer

1. Install and open [Docker Desktop](https://www.docker.com/products/docker-desktop/).
2. Paste this line into a terminal:

   ```bash
   docker run --rm --pull always -p 127.0.0.1:8000:8000 -v astm-data:/app/data ghcr.io/sebnembasak/astm-prototype
   ```

3. Open [localhost:8000](http://localhost:8000) in your browser.

You do not need to download the code, install Python or set a password. Current data arrives on the first start. Press `Ctrl+C` in the terminal to stop.

## What can you do with it?

<table>
<tr>
<td width="50%"><img src="docs/images/encounter.jpg" alt="An encounter on the globe"><br><b>Watch an encounter</b><br>Play back how two objects approach each other on the globe, with their distance, relative speed and uncertainty.</td>
<td width="50%"><img src="docs/images/conjunctions.jpg" alt="List of encounters"><br><b>Rank the risks</b><br>See all encounters by collision probability, calculate an avoidance maneuver and download a standard CDM file.</td>
</tr>
<tr>
<td><img src="docs/images/classification.jpg" alt="Purposes and orbits"><br><b>Who is up there, and why?</b><br>See the purpose, country and orbit type of each satellite. Machine learning estimates the purpose of those missing from the registry.</td>
<td><img src="docs/images/maneuvers.jpg" alt="Detected maneuvers"><br><b>Catch maneuvers</b><br>Find out which satellites fired their engines from the traces left in their orbit records.</td>
</tr>
<tr>
<td><img src="docs/images/stations.jpg" alt="Ground station planning"><br><b>Plan ground stations</b><br>Calculate how many stations your fleet needs and where a new one would help most.</td>
<td><img src="docs/images/maintenance.jpg" alt="Suggested maintenance time"><br><b>Choose a maintenance time</b><br>Search the next seven days for the hours in which closing a station loses the least contact.</td>
</tr>
</table>

Every page of the application has a button that explains its calculation, terms and limits with drawings.

## How does it work?

![CelesTrak and GCAT data meet in the catalogue, which feeds the globe, collision screening, classification, maneuver detection and station planning](docs/images/flow.en.svg)

The globe is not a prepared animation. The angle of the Earth, the edge of the night and the position of every object are calculated for the time on the screen. The surface uses NASA images.

## How accurate is it?

The calculations were compared with independent methods:

| Calculation | Compared with | Result |
| :--- | :--- | :--- |
| Positions on the globe (low orbits) | SGP4 | At most 45 m apart |
| Rotation of the Earth | Astropy | At most 60 m apart |
| Collision probability | Numerical integral | At most 5.4% apart |
| Times of ground station passes | Second by second calculation | 95% within 3 seconds |
| Maneuver detection | 2,299 pieces of debris, which cannot maneuver | 0.9% false alarms |
| Purpose estimate | Satellite families the model has never seen | 44% correct, a simple guess reaches 26% |

> [!IMPORTANT]
> The largest error is not in the calculations but in the public orbit data. It can be off by about 1 km even when it is new, and it ages every day. ASTM is a tool for first screening and learning. It must not be used for decisions in real satellite operations.

All assumptions and measurements are listed in [Known limitations](KNOWN_LIMITATIONS.md) (in Turkish).

## Technical information

Built with Python, FastAPI, SQLite, SGP4, SciPy and scikit-learn. The interface is written in JavaScript without a framework and uses three.js.

| Topic | Where |
| :--- | :--- |
| Report on the whole project | [Technical report (PDF)](dashboard/assets/ASTM_Teknik_Rapor.pdf) (in Turkish) |
| Architecture and project structure | [Technical guide, Architecture](docs/TECHNICAL.md#architecture) |
| Methods and formulas | [Technical guide, Methods](docs/TECHNICAL.md#methods) |
| Where the data comes from | [Technical guide, Data](docs/TECHNICAL.md#data) |
| Running from source and settings | [Technical guide, Development](docs/TECHNICAL.md#development) |
| Publishing your own demo | [Technical guide, Render](docs/TECHNICAL.md#public-demo-render) |
| API | [localhost:8000/docs](http://localhost:8000/docs) while the application is running |
| Release history | [RELEASE.md](RELEASE.md) (in Turkish) |

## Sources

* Orbits: [CelesTrak](https://celestrak.org)
* Purposes and countries of satellites: [GCAT](https://planet4589.org/space/gcat) by Jonathan C. McDowell, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
* Images of the Earth: NASA Blue Marble and night lights
* Map: [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors

## License

The code is shared under the [Apache License 2.0](LICENSE). You may use, change and distribute it if you keep the [NOTICE](NOTICE) file. The data and images above have their own licenses.

<div align="center">
<br>

Developed by **[Şebnem Başak](https://www.linkedin.com/in/sebnembasak1)**

</div>
