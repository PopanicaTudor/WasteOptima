# WasteOptima

## Descriere

WasteOptima este un prototip academic de sistem GIS destinat monitorizării, simulării și optimizării colectării deșeurilor urbane din Sectorul 6, București.

Proiectul este realizat în cadrul disciplinei Integrarea Sistemelor Informatice (ISI), Facultatea de Automatică și Calculatoare, POLITEHNICA București, anul universitar 2026–2027.

## Funcționalități propuse

- Monitorizarea în timp real a containerelor și vehiculelor simulate.
- Simularea colectării separate a celor patru fracții de deșeuri.
- Optimizarea dinamică a traseelor de colectare.
- Predicția gradului de umplere și colectarea preventivă.
- Analiza acoperirii geografice și recomandarea unor noi amplasamente.
- Compararea strategiilor de colectare și simularea scenariilor What-if.
- Autentificare și acces în funcție de rol.

## Tehnologii

| Componentă | Tehnologii |
|---|---|
| Frontend | Angular, TypeScript, ArcGIS Maps SDK |
| Backend | Python, Flask, REST API |
| Bază de date | PostgreSQL, Supabase |
| Monitorizare în timp real | Firebase Realtime Database |
| Autentificare | Firebase Authentication |
| Mesagerie | RabbitMQ, MQTT, AMQP |
| Simulare | Python |
| Procesare GIS | OSMnx, NetworkX, GeoPandas, Rasterio, SciPy |
| Infrastructură | Docker Compose, Git, GitHub |

## Surse de date

- Primăria Sectorului 6 – amplasamentele platformelor de colectare.
- OpenStreetMap – limite administrative și rețea rutieră.
- Copernicus GHS-POP – distribuția estimată a populației.

Telemetria și operațiunile de colectare sunt simulate software.

## Echipa proiectului

| Membru | Responsabilități principale |
|---|---|
| Popanica-Răboj Tudor | Backend, baze de date, mesagerie, simulare și optimizare |
| Tudor Mihaela | Frontend, ArcGIS, Firebase și analiză GIS |

## Planificare

- M0 – Definirea temei și documentație inițială
- M1 – Setup
- M2 – Implementare
- M3 – Integrare
- M4 – Prezentare finală

## Resurse

- [Board Trello](https://trello.com/b/2BuFCaRJ/wasteoptima)

## Stadiul proiectului

Proiect în dezvoltare. Instrucțiunile de instalare, configurare și rulare vor fi completate pe parcursul implementării.

## Pornirea backendului

Configurează fișierul `.env` din rădăcina proiectului după modelul `.env.example`. Dacă fișierul există deja, folosește configurația locală. Păstrează fișierul cu datele de conectare în afara Git.

- `DATABASE_URL` conține adresa PostgreSQL a serviciului Supabase Session pooler, pe portul `5432`, cu parametrul `sslmode=require` pentru TLS.
- `FLASK_HOST` și `FLASK_PORT` stabilesc adresa și portul la rularea locală. Docker Compose publică backendul pe `127.0.0.1:5000`.
- `FLASK_DEBUG=0` dezactivează modul de depanare, care este implicit oprit.

Rulează comenzile de configurare și pornire din rădăcina proiectului.

```powershell
docker compose config --quiet
docker compose up --build -d
```

Verifică endpointul de stare.

```powershell
curl.exe -i http://127.0.0.1:5000/api/v1/health
```

Răspunsul `200` cu `database: connected` confirmă conexiunea la PostgreSQL. Răspunsul `503` cu `database: disconnected` indică o conexiune indisponibilă.

Oprește serviciul când ai terminat.

```powershell
docker compose down
```

## Pornirea RabbitMQ și verificarea mesageriei

Docker Compose folosește imaginea oficială `rabbitmq:4.3.8-management`, cu pluginurile de management și MQTT activate la pornire. Configurează `RABBITMQ_DEFAULT_USER` cu un utilizator local diferit de `guest` și setează o parolă proprie în `RABBITMQ_DEFAULT_PASS`, în fișierul `.env` din rădăcina proiectului. Aceste valori inițializează contul la prima pornire cu un volum gol. Un volum existent păstrează conturile și parolele deja configurate.

Pornește backendul și RabbitMQ din rădăcina proiectului.

```powershell
docker compose config --quiet
docker compose up -d --wait --wait-timeout 90
```

Pe calculatorul gazdă, folosește `RABBITMQ_HOST=127.0.0.1` sau `localhost`. Clienții din rețeaua Docker Compose folosesc numele serviciului `rabbitmq` și porturile interne. Porturile publicate implicit sunt `5672` pentru AMQP 0-9-1, `1883` pentru MQTT și `15672` pentru interfața de administrare. Deschide [interfața RabbitMQ](http://127.0.0.1:15672) și autentifică-te cu utilizatorul și parola din `.env`. Porturile sunt publicate doar pe `127.0.0.1`. Porturile MQTT și AMQP folosesc conexiuni fără TLS și sunt destinate exclusiv dezvoltării locale.

Rulează testul de mesagerie într-un mediu Python separat.

```powershell
python -m venv .\tmp\messaging-venv
.\tmp\messaging-venv\Scripts\python.exe -m pip install -r requirements-messaging.txt
.\tmp\messaging-venv\Scripts\python.exe scripts/test_messaging.py
```

Testul verifică ambele direcții de comunicare. Pluginul MQTT folosește exchange-ul `amq.topic` și traduce topicul `wasteoptima/tests/<id>/telemetry` în cheia de rutare AMQP `wasteoptima.tests.<id>.telemetry`. La publicarea din AMQP către MQTT, traducerea se aplică în sens invers.

Oprește serviciile când ai terminat.

```powershell
docker compose down
```

Comanda păstrează volumul `rabbitmq_data`. Ștergerea volumului elimină starea brokerului, inclusiv conturile, permisiunile, cozile și mesajele persistente. La următoarea pornire cu un volum gol, contul implicit este creat din valorile curente din `.env`.
