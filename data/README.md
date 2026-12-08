\# GIS Data



Acest director conține datele geografice și demografice

utilizate de proiectul WasteOptima.



\## Surse



\- Primăria Sectorului 6 – amplasamentele platformelor de colectare.

\- OpenStreetMap – limite administrative și rețea rutieră.

\- Copernicus GHS-POP R2023A – populație estimată pentru anul 2025,

&#x20; rezoluție de 100 m.



\## Structura datelor brute



| Fișier | Descriere |

|---|---|

| collection\_platforms.kml | Amplasamentele platformelor |

| sector6\_boundary.geojson | Limita administrativă |

| ghs\_population\_2025\_100m.tif | Rasterul demografic |



Fișierele sunt stocate în directorul data/raw/.



\## Structura datelor procesate



| Fișier | Descriere |

|---|---|

| collection\_platforms.geojson | Platforme asociate grafului rutier |

| collection\_platforms\_population.geojson | Platforme și populație atribuită |

| population\_cells.geojson | Celule demografice și asocieri |

| sector6\_population.tif | Raster demografic decupat |

| sector6\_roads.geojson | Rețea rutieră vectorială |

| sector6\_roads.graphml | Graf rutier complet |

| sector6\_roads\_routable.graphml | Componenta principală navigabilă |



Fișierele sunt stocate în directorul data/processed/.



\## Preprocesare



Din directorul principal al proiectului:



1\. python scripts/extract\_road\_network.py

2\. python scripts/validate\_road\_network.py

3\. python scripts/extract\_population\_grid.py

4\. python scripts/assign\_population\_to\_platforms.py



\## Licențe și limitări



\- OpenStreetMap contributors – ODbL:

&#x20; https://www.openstreetmap.org/copyright

\- European Commission, Joint Research Centre – GHSL:

&#x20; https://human-settlement.emergency.copernicus.eu/GHSLhowToCite.php

\- Amplasamentele platformelor provin din harta publicată

&#x20; de Primăria Sectorului 6.



Datele brute și procesate sunt păstrate local până la

clarificarea condițiilor de redistribuire.



Populația atribuită platformelor reprezintă o estimare

bazată pe distanța euclidiană, nu o măsurătoare a utilizării

efective a infrastructurii.



Rezultatele prelucrării pot varia dacă datele sursă

sunt actualizate.

