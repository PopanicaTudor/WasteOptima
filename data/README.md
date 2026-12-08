\# GIS Data



Acest director conține datele geografice și demografice utilizate de proiectul WasteOptima.



\## Surse



\- Primăria Sectorului 6 – amplasamentele platformelor de colectare.

\- OpenStreetMap – limite administrative și rețea rutieră.

\- Copernicus GHS-POP R2023A – populație estimată pentru anul 2025, rezoluție de 100 m.



\## Structura datelor brute



Fișierele sunt stocate în `data/raw/`.



| Fișier | Descriere |

|---|---|

| collection\_platforms.kml | Amplasamentele platformelor |

| sector6\_boundary.geojson | Limita administrativă |

| ghs\_population\_2025\_100m.tif | Rasterul demografic |



\## Structura datelor procesate



Fișierele sunt stocate în `data/processed/`.



| Fișier | Descriere |

|---|---|

| collection\_platforms.geojson | Platforme asociate grafului rutier |

| collection\_platforms\_population.geojson | Platforme și populație atribuită |

| population\_cells.geojson | Celule demografice și asocieri |

| sector6\_population.tif | Raster demografic decupat |

| sector6\_roads.geojson | Rețea rutieră vectorială |

| sector6\_roads.graphml | Graf rutier complet |

| sector6\_roads\_routable.graphml | Componenta principală navigabilă |



\## Preprocesare



După pregătirea datelor brute, se instalează dependențele Python din `requirements-gis.txt` și se execută următoarele scripturi din directorul principal al proiectului:



1\. `python scripts/extract\_road\_network.py`

2\. `python scripts/validate\_road\_network.py`

3\. `python scripts/extract\_population\_grid.py`

4\. `python scripts/assign\_population\_to\_platforms.py`



\## Licențe și limitări



\- \[OpenStreetMap contributors – ODbL](https://www.openstreetmap.org/copyright)

\- \[European Commission, Joint Research Centre – GHSL](https://human-settlement.emergency.copernicus.eu/GHSLhowToCite.php)

\- Amplasamentele platformelor provin din harta publicată de Primăria Sectorului 6.



Datele brute și procesate sunt păstrate local până la clarificarea condițiilor de redistribuire.



Populația atribuită platformelor reprezintă o estimare bazată pe distanța euclidiană, nu o măsurătoare a utilizării efective a infrastructurii.



Rezultatele prelucrării pot varia dacă datele sursă sunt actualizate.

