# GIS Data

Acest director conține datele geografice și demografice utilizate de proiectul WasteOptima.

## Surse

- Primăria Sectorului 6 – amplasamentele platformelor de colectare, publicate pe o hartă Google My Maps accesibilă public.

- OpenStreetMap – limite administrative și rețea rutieră.

- Copernicus GHS-POP R2023A – populație estimată pentru anul 2025, rezoluție de 100 m.

## Structura datelor brute

Fișierele sunt stocate în `data/raw/`.

| Fișier | Descriere |
|---|---|
| collection_platforms.kml | Amplasamentele platformelor |
| sector6_boundary.geojson | Limita administrativă |
| ghs_population_2025_100m.tif | Rasterul demografic |

## Structura datelor procesate

Fișierele sunt stocate în `data/processed/`.

| Fișier | Descriere |
|---|---|
| collection_platforms.geojson | Platforme asociate grafului rutier |
| collection_platforms_population.geojson | Platforme și populație atribuită |
| population_cells.geojson | Celule demografice și asocieri |
| sector6_population.tif | Raster demografic decupat |
| sector6_roads.geojson | Rețea rutieră vectorială |
| sector6_roads.graphml | Graf rutier complet |
| sector6_roads_routable.graphml | Componenta principală navigabilă |

## Preprocesare

După pregătirea datelor brute, se instalează dependențele Python din `requirements-gis.txt` și se execută următoarele scripturi din directorul principal al proiectului:

1. `python scripts/extract_road_network.py`

2. `python scripts/validate_road_network.py`

3. `python scripts/extract_population_grid.py`

4. `python scripts/assign_population_to_platforms.py`

## Licențe și limitări

- [OpenStreetMap contributors – ODbL](https://www.openstreetmap.org/copyright)

- [European Commission, Joint Research Centre – GHSL](https://human-settlement.emergency.copernicus.eu/GHSLhowToCite.php)

- Datele municipale sunt folosite în scop academic. Proprietarul proiectului a aprobat stocarea privată a datelor de referință în PostgreSQL găzduit. Nu a fost identificată o licență municipală explicită de redistribuire. Aprobarea proprietarului proiectului privește stocarea privată și nu reprezintă o permisiune formală din partea Primăriei.

Fișierele brute și procesate, manifestul aprobat și backupurile rămân în afara Git.

Populația atribuită platformelor reprezintă o estimare bazată pe distanța euclidiană, nu o măsurătoare a utilizării efective a infrastructurii.

Rezultatele prelucrării pot varia dacă datele sursă sunt actualizate.



## Inventar GIS verificat pentru T08

Coordonatele de mai jos sunt în ordinea longitudine, latitudine. Limitele sunt afișate ca `[vest, sud, est, nord]`. GeoJSON folosește WGS 84 și ordinea CRS84. Fișierele procesate declară explicit `OGC:CRS84`, iar limita brută folosește convenția GeoJSON implicită.

| Resursă | Tip, număr și sistem de coordonate | Limite geografice | Atribute și utilizare ulterioară |
|---|---|---|---|
| `raw/sector6_boundary.geojson` | 1 `Polygon` și 1 `Point`, WGS 84 | `[25.966674, 44.406118, 26.073307, 44.479676]` | `@id`, `name`, `boundary`, `admin_level`. Pregătirea păstrează poligonul pentru centru și viitorul strat de limite. |
| `raw/collection_platforms.kml` | 667 marcaje `Point`, WGS 84 | `[25.988510, 44.415800, 26.060239, 44.463855]` | Sursa municipală cu numele și coordonatele amplasamentelor de referință. Preprocesarea atribuie ulterior `platform_id`. |
| `processed/collection_platforms.geojson` | 667 `Point`, CRS84 | `[25.988510, 44.415800, 26.060239, 44.463855]` | `platform_id` unic, `name`, `nearest_node`, `routing_node`, distanțe la rețeaua rutieră. Referință pentru asocierea cu graful. |
| `processed/collection_platforms_population.geojson` | 667 `Point`, CRS84 | `[25.988510, 44.415800, 26.060239, 44.463855]` | Aceiași identificatori, plus `estimated_served_population` și `assigned_population_cells`. Candidat pentru afișarea locală ulterioară a amplasamentelor. |
| `processed/population_cells.geojson` | 3.374 `Point`, CRS84 | `[25.966932, 44.406640, 26.073019, 44.479199]` | `population`, `platform_id` de asociere, `distance_to_platform_m`. Punctele marchează centrele celulelor cu populație pozitivă. Pentru un `FeatureLayer` din memorie va fi necesar un ID distinct pentru fiecare celulă. |
| `processed/sector6_roads.geojson` | 7.297 `LineString`, CRS84 | `[25.960958, 44.402074, 26.079447, 44.482279]` | Cheie compusă unică `u`, `v`, `key`; `length`, `oneway`, `speed_kph`, `travel_time`. Geometrii pentru vizualizare ulterioară. |
| `processed/sector6_roads.graphml` | Graf orientat, 3.414 noduri și 7.297 arce, EPSG:4326 | `[25.960958, 44.402074, 26.079447, 44.482188]` | Graful complet folosește ID-uri de nod OSM și atribute de distanță, sens și timp. |
| `processed/sector6_roads_routable.graphml` | Graf orientat, 3.308 noduri și 7.170 arce, EPSG:4326 | `[25.961070, 44.402074, 26.079447, 44.482188]` | Componenta tare conexă se păstrează pentru rutare în Python. |
| `raw/ghs_population_2025_100m.tif` | Raster cu o bandă, 10.000 × 10.000, 100 m, ESRI:54009 | `[23.484785, 41.894152, 39.540750, 51.213953]` | Rasterul sursă GHS-POP pentru 2025. |
| `processed/sector6_population.tif` | Raster cu o bandă, 87 × 82, 100 m, ESRI:54009 | `[25.956715, 44.405262, 26.084841, 44.480577]` | 4.130 celule valide, dintre care 3.374 pozitive. Total estimat **377.120,93**, în concordanță cu totalul alocărilor. |

Cele 3.414 noduri și 7.297 arce din valorile de referință descriu graful complet. Varianta rutabilă este mai mică. Cele 4.130 celule valide includ 756 celule cu valoarea zero, omise din GeoJSON-ul de puncte. Valorile GHS-POP sunt estimări de populație pentru 2025. Setul municipal enumeră amplasamente de referință, fără confirmarea stării operaționale.

`npm run prepare:gis` din `frontend/` selectează limita poligonală, platformele îmbogățite, punctele de populație și drumurile GeoJSON. Scriptul verifică tipurile și coordonatele din zona Bucureștiului, elimină metadatele imbricate din copii și scrie rezultatul în `frontend/src/gis-local/`, fără a modifica sursele. Formatele GraphML, KML și GeoTIFF rămân în `data/`. Copiile GeoJSON sunt potrivite pentru evaluarea unui `GeoJSONLayer` local. La construirea unui `FeatureLayer` din memorie, definește un ID unic și câmpuri scalare pentru fiecare strat.

Drepturile de redistribuire ale datelor municipale rămân neconfirmate. Păstrează copiile în mediile private aprobate. Respectă atribuirea OpenStreetMap și GHS-POP indicată mai sus când folosești straturile derivate.

## Inventarul manifestului T09

| Rol | Artefact | Cerință în manifestul v1 |
|---|---|---|
| `boundary` | `raw/sector6_boundary.geojson` | Obligatoriu pentru validarea limitelor |
| `platforms` | `processed/collection_platforms.geojson` | Obligatoriu pentru înregistrările de referință |
| `platforms_enriched` | `processed/collection_platforms_population.geojson` | Obligatoriu pentru reconcilierea alocărilor baseline |
| `population_cells` | `processed/population_cells.geojson` | Obligatoriu pentru celulele pozitive |
| `population_clip` | `processed/sector6_population.tif` | Obligatoriu pentru verificarea pixelilor |
| `roads` | `processed/sector6_roads.geojson` | Obligatoriu pentru concordanța muchiilor și utilizarea GIS |
| `graph_full` | `processed/sector6_roads.graphml` | Obligatoriu pentru verificarea nodului apropiat |
| `graph_routable` | `processed/sector6_roads_routable.graphml` | Obligatoriu pentru validare și rutarea ulterioară |
| `platforms_source` | `raw/collection_platforms.kml` | Opțional pentru auditul provenienței |
| `population_source` | `raw/ghs_population_2025_100m.tif` | Opțional dacă metadatele grilei sursă sunt deja verificate |

Un artefact opțional inclus într-un manifest aprobat trebuie să fie disponibil
și să aibă octeții aprobați. Lipsa originalului poate fi acceptată la
construirea unui candidat separat folosind grila verificată. Valorile GeoJSON
folosesc WGS84 în ordinea longitudine, latitudine. GeoTIFF-ul local este
ESRI:54009 și are pixeli de 100 m. ID-ul celulei folosește rândul și coloana
grilei sursă. Grila locală verificată are 10.000 × 10.000 pixeli, transformarea
afină `[100, 0, 1959000, 0, -100, 6000000]`, NoData sursă `-200` și
offsetul decupajului de 7.162 rânduri și 1.511 coloane, cu NoData `-9999`.

Manifestul v1 al versiunii `sector6-reference-2026-12` indexează zece artefacte.
Validarea locală și verificarea datelor publicate au confirmat 667 platforme, 3.374 celule pozitive și
377120.929603027188 populație estimată după cuantizare. Sunt 546 platforme
care primesc populație de referință și 121 fără populație alocată. Există
12 platforme cu nodul apropiat în afara componentei rutabile și patru la peste
100 m de un segment rutabil. Toate nodurile de rutare folosite există.
Aceste observații descriu setul local și nu sunt praguri universale de import.
Identitatea și versiunea produsului demografic provin din catalogul proiectului.
Metadatele interne GeoTIFF confirmă grila. Pentru verificare locală și aprobare
vezi [ghidul bazei de date](../database/README.md#validare-și-import-gis).
Reimportul găzduit și restaurarea backupului real au păstrat identitatea
setului și amprentele canonice ale platformelor și celulelor.
