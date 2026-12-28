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

- Harta publică Google My Maps a Primăriei Sectorului 6 – amplasamentele platformelor de colectare.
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

T09 a livrat schema PostgreSQL, migrațiile, importul GIS verificabil și integrarea Flask cu rolul restricționat. Publicarea găzduită, reimportul idempotent și restaurarea backupului real au fost validate. T10 expune datele prin REST, T11 simulează telemetria, iar T12 adaugă persistența AMQP verificată local. T19 calculează și salvează traseele, iar T22 le afișează pe hartă. Executarea colectării rămâne o sarcină ulterioară.

## Pornirea backendului și a serviciului RabbitMQ

Pornește Docker Desktop. În `.env` din rădăcina proiectului păstrează configurația locală RabbitMQ și lasă `DATABASE_URL` gol. Profilul privat `deployment/runtime.env` din directorul vecin `WasteOptima-local` configurează conexiunea Flask cu `wasteoptima_app` și CA-ul pentru TLS. Păstrează ambele fișiere în afara Git.

Din rădăcina proiectului, rulează scriptul într-o sesiune PowerShell fără variabile care suprascriu configurația.

```powershell
& .\scripts\start-wasteoptima.ps1
```

Scriptul așteaptă pornirea serviciilor și confirmă starea RabbitMQ, identitatea SQL și ambele legături TLS din containerul Flask. Pentru validarea offline a profilului adaugă `-ValidateOnly`. Pentru alt director privat folosește `-PrivateDirectory '<CALEA DIRECTORULUI PRIVAT>'`. Vezi [procedura de operare](docs/t09-hosted-deployment.md#pornire-și-oprire).

Flask este publicat pe `127.0.0.1:5000`. Pentru a verifica separat endpointul de stare, rulează comanda de mai jos.

```powershell
curl.exe -i http://127.0.0.1:5000/api/v1/health
```

Răspunsul `200` cu `database: connected` confirmă conexiunea la PostgreSQL. Răspunsul `503` cu `database: disconnected` indică o conexiune indisponibilă.

Oprește serviciile din rădăcina proiectului. Comanda păstrează containerele și volumul persistent RabbitMQ.

```powershell
docker compose --project-directory . --env-file .env -f docker-compose.yml stop backend rabbitmq
```

## Pornirea RabbitMQ și verificarea mesageriei

Docker Compose folosește imaginea oficială `rabbitmq:4.3.8-management`, cu pluginurile de management și MQTT activate la pornire. Configurează `RABBITMQ_DEFAULT_USER` cu un utilizator local diferit de `guest` și setează o parolă proprie în `RABBITMQ_DEFAULT_PASS`, în fișierul `.env` din rădăcina proiectului. Aceste valori inițializează contul la prima pornire cu un volum gol. Un volum existent păstrează conturile și parolele deja configurate.

Pornește serviciile cu scriptul din secțiunea anterioară.

Pe calculatorul gazdă, folosește `RABBITMQ_HOST=127.0.0.1` sau `localhost`. Clienții din rețeaua Docker Compose folosesc numele serviciului `rabbitmq` și porturile interne. Porturile publicate implicit sunt `5672` pentru AMQP 0-9-1, `1883` pentru MQTT și `15672` pentru interfața de administrare. Deschide [interfața RabbitMQ](http://127.0.0.1:15672) și autentifică-te cu utilizatorul și parola din `.env`. Porturile sunt publicate doar pe `127.0.0.1`. Porturile MQTT și AMQP folosesc conexiuni fără TLS și sunt destinate exclusiv dezvoltării locale.

Rulează testul de mesagerie într-un mediu Python separat.

```powershell
python -m venv .\tmp\messaging-venv
.\tmp\messaging-venv\Scripts\python.exe -m pip install -r requirements-messaging.txt
.\tmp\messaging-venv\Scripts\python.exe scripts/test_messaging.py
```

Testul verifică ambele direcții de comunicare. Pluginul MQTT folosește exchange-ul `amq.topic` și traduce topicul `wasteoptima/tests/<id>/telemetry` în cheia de rutare AMQP `wasteoptima.tests.<id>.telemetry`. La publicarea din AMQP către MQTT, traducerea se aplică în sens invers.

Oprirea serviciilor păstrează volumul `rabbitmq_data`. Ștergerea volumului elimină starea brokerului, inclusiv conturile, permisiunile, cozile și mesajele persistente. La următoarea pornire cu un volum gol, contul implicit este creat din valorile curente din `.env`.

## Pornirea frontendului Angular

Instalează Node.js 24 LTS, cu npm. Frontendul folosește Angular 21 și Angular CLI instalat local prin npm. Pentru instalarea dependențelor pe baza fișierului `package-lock.json` și pornirea serverului de dezvoltare, rulează comenzile din rădăcina proiectului.

```powershell
cd frontend
npm ci
npm start
```

Deschide aplicația la [http://127.0.0.1:4200](http://127.0.0.1:4200). Serverul de dezvoltare poate porni separat de Docker Compose. Pentru stratul de platforme, pornește și Flask. Configurarea Firebase și cea a hărților ArcGIS sunt descrise mai jos.

| Rută | Pagină |
|---|---|
| `/` | Redirecționare către pagina implicită a rolului sau către autentificare |
| `/login` | Autentificare prin e-mail și parolă |
| `/dashboard` | Dashboard operațional cu indicatori, hartă și activitate recentă |
| `/urban-analysis` | Analiză urbană cu spațiu pentru hartă și analizele planificate |
| `/simulations` | Configurarea scenariilor și compararea strategiilor de colectare |
| `/history` | Istoricul operațiunilor de colectare |
| `/administration` | Parametrii simulării și rolurile utilizatorilor |
| Orice altă adresă | Pagină negăsită, cu revenire la pagina implicită a rolului |

În `frontend/src/app/`, directorul `layout/` conține structura aplicației, `features/` conține paginile încărcate la accesare, iar `shared/components/` grupează componentele reutilizabile. Paginile afișează stări inițiale până la implementarea integrărilor.

Pentru compilarea de producție și testele unitare Vitest, rulează comenzile din `frontend/`.

```powershell
npm run build
npm test -- --watch=false
```

Rezultatul compilării se află în `frontend/dist/wasteoptima/browser/`.

### Auditul dependențelor frontend

`npm audit --omit=dev` nu raportează vulnerabilități. Pentru Angular CLI `21.2.32`, proiectul fixează `glob` la `14.0.8` numai în arborele dependenței `pacote@21.5.1`. Această versiune aduce și o versiune corectată de `minimatch` pentru cele două utilizări ale `glob`. Elimină această excepție când Angular CLI oferă un lanț de dependențe corectat.

Rămân două surse de avertizări în instrumentele de dezvoltare:

- `tar@7.5.24` este folosit de `pacote` direct și prin `@npmcli/run-script` → `node-gyp`. Riscul apare la prelucrarea arhivelor de către aceste instrumente. `tar` 8 schimbă API-ul de fluxuri folosit de ambele pachete, așadar remedierea necesită versiuni ale acestora adaptate la API-ul nou. [Notele de versiune node-tar](https://github.com/isaacs/node-tar/blob/main/CHANGELOG.md#80)
- `minimatch@10.2.6` rămâne în ramurile `pacote` → `npm-packlist` → `ignore-walk` și `pacote` → `sigstore` → `@sigstore/tuf` → `tuf-js` → `@tufjs/models`. Expunerea ține de potrivirea tiparelor în fișierele pachetelor și în metadatele de delegare TUF. Remedierea necesită versiuni ale acestor dependențe care declară suport pentru `minimatch` corectat. [Amplificarea tiparelor](https://github.com/advisories/GHSA-g3hv-75wg-m249) · [Potrivirea incorectă a valorilor escape](https://github.com/advisories/GHSA-c859-jr93-m5j4)

Reevaluează ambele ramuri la următoarea actualizare Angular CLI. Aceste pachete fac parte din instrumentele Node.js de dezvoltare și nu rulează în aplicația din browser.

## Configurarea Firebase

1. În Firebase Console, deschide proiectul Firebase configurat pentru mediul tău și verifică înregistrarea aplicației Web în setările proiectului.
2. În **Authentication → Sign-in method**, activează **Email/Password** și păstrează autentificarea anonimă dezactivată.
3. În **Realtime Database**, folosește instanța din `europe-west1` și pornește în modul blocat. Regulile T15 se află în `firebase/database.rules.json`. Publicarea lor se face manual.
4. În `frontend/`, dacă fișierul local lipsește, copiază `src/environments/firebase.example.json` în `src/environments/firebase.local.json`. Completează valorile cu setările aplicației Web din Firebase Console, inclusiv `databaseURL` din Realtime Database, apoi pornește `npm start`.

```powershell
if (-not (Test-Path src/environments/firebase.local.json)) {
    Copy-Item src/environments/firebase.example.json src/environments/firebase.local.json
}
```

Configurația Web este publică în browser. Fișierul specific proiectului rămâne în afara Git pentru a separa mediile. Cheile private ale conturilor de serviciu și credențialele Admin SDK sunt secrete și trebuie păstrate exclusiv pe backend. Frontendul folosește SDK-ul modular pentru App, Auth și RTDB. Pachetul SDK include tranzitiv și Firestore, care nu este folosit de aplicație. Pentru această ramură, `package.json` fixează `@grpc/grpc-js` la versiunea corectată `1.13.6` până la actualizarea dependenței în SDK.

### Conturi, roluri și autentificare

1. În **Authentication → Users → Add user**, creează trei conturi demo cu adrese distincte și parole separate. Copiază **User UID** pentru fiecare cont.
2. În **Realtime Database → Data**, adaugă nodul `user_roles` la rădăcină. Sub acest nod, adaugă câte o cheie cu UID-ul exact din Authentication. La **Value**, alege tipul șir de caractere și introdu `operator`, `analyst` sau `administrator`, după tabel. Păstrează celelalte date din bază.
3. După publicarea regulilor, deschide [pagina de autentificare](http://127.0.0.1:4200/login) și intră cu unul dintre conturile demo. Verifică pagina implicită și legăturile din meniu. Reîncarcă pagina pentru a verifica sesiunea, încearcă o rută rezervată altui rol și apoi apasă **Deconectare** în antet. Un cont fără un rol valid rămâne la autentificare și primește un mesaj despre acces.

| Valoare în RTDB | Rol | Pagină implicită | Pagini accesibile |
|---|---|---|---|
| `operator` | Operator de salubritate | `/dashboard` | `/dashboard`, `/history` |
| `analyst` | Analist urban | `/urban-analysis` | `/urban-analysis`, `/simulations`, `/history` |
| `administrator` | Administrator | `/administration` | `/administration` |

Responsabilul de proiect creează conturile demo și gestionează rolurile în Firebase Console. Angular așteaptă restabilirea sesiunii și citirea rolului propriu înainte de a activa o pagină protejată. În **Administrare**, indicatorul urmărește conexiunea RTDB prin `.info/connected`.

### Publicarea și verificarea regulilor RTDB

1. În **Realtime Database → Rules**, copiază conținutul din `firebase/database.rules.json` în editor. Deschide **Rules Playground** și alege tipul de simulare și calea. Pentru cereri autentificate, activează **Authentication**, selectează providerul **Password** și introdu UID-ul contului demo.
2. Simulează o citire la `/user_roles/<UID>` cu UID-ul propriu și apoi cu alt UID. Prima trebuie permisă, a doua respinsă. Simulează o scriere la rolul propriu, care trebuie respinsă.
3. Simulează o citire la `/runs/<RUN_ID>/status` cu operatorul și analistul. Ambele trebuie permise. Repetă cu administratorul, fără autentificare și cu un UID fără rol. Toate trebuie respinse. Simulează și o scriere la aceeași cale cu operatorul. Rezultatul trebuie să fie respingere. Citirile la rădăcină, `/user_roles` și `/runs` trebuie respinse chiar și pentru un operator.
4. Când rezultatele corespund, proprietarul proiectului apasă **Publish**. Repetă verificarea conturilor demo în Angular. O citire autorizată poate returna `null` dacă rularea încă nu are date în RTDB. [Documentație Firebase Rules Playground](https://firebase.google.com/docs/rules/simulator)

Din `frontend/`, rulează testele unitare cu SDK simulat și apoi testul de conectivitate la proiectul configurat.

```powershell
npm test -- --watch=false
npm run smoke:firebase
```

Testul live verifică starea inițială neautentificată, conectarea la RTDB și respingerea unei citiri neautentificate din `/operational`. Testul nu scrie date și închide ascultătorii și instanța temporară. Pentru a verifica separat autentificarea cu e-mail și parolă, creează manual un cont temporar în **Authentication → Users** și rulează comanda de mai jos într-un terminal interactiv. Introdu e-mailul și parola la solicitările mascate. După test, șterge manual contul temporar din consolă.

```powershell
npm run smoke:firebase -- --email-password
```

PostgreSQL rămâne baza de date persistentă și sursa de adevăr. Firebase RTDB va distribui starea operațională către Angular, Firebase Auth furnizează autentificarea utilizatorilor, iar RabbitMQ transportă telemetria și comenzile.

## Hărțile ArcGIS și resursele GIS locale

Dashboardul operațional și Analiza urbană folosesc componenta comună `GisMap`. Proiectul fixează `@arcgis/core`, `@arcgis/map-components` și `@arcgis/common-components` la `5.1.27`, iar `@esri/calcite-components` la `5.1.2`. Hărțile 2D și controalele de zoom folosesc componentele web `arcgis-map` și `arcgis-zoom`. Codul ArcGIS se încarcă la accesarea unei rute cu hartă, iar instanța hărții se eliberează la ieșirea din rută.

Aplicația servește local stilurile, fonturile, traducerile și fișierele worker din SDK. Harta de bază necesită internet și suport WebGL. Folosește dalele OpenStreetMap de la `https://tile.openstreetmap.org/{z}/{x}/{y}.png` prin `WebTileLayer`, cu atribuirea vizibilă și cache-ul normal al browserului. [Politica de utilizare a dalelor](https://operations.osmfoundation.org/policies/tiles/)

Pentru harta T13 completă, pornește Flask și RabbitMQ din rădăcina proiectului, cu Docker Desktop și profilul privat configurat. Pregătește apoi resursele locale dacă ai acces autorizat la seturile din [catalogul GIS](data/README.md).

```powershell
& .\scripts\start-wasteoptima.ps1
cd frontend
npm ci
npm run prepare:gis
npm start
```

`prepare:gis` validează și copiază fișierele GeoJSON selectate în
`frontend/src/gis-local/`. În dezvoltare, harta afișează limita
`sector6_boundary.geojson` ca `GeoJSONLayer` și pornește din centrul
limitelor poligonului, la zoom `13`. Fără resursele locale și în buildul
de producție, harta pornește din `[26.020, 44.443]` în ordinea
longitudine, latitudine. Fișierele GIS locale sunt excluse din Git și
din buildul de producție. Configurarea locală Firebase rămâne
disponibilă în ambele builduri.

Platformele sunt încărcate separat din `GET /api/v1/gis/platforms`.
În dezvoltare, proxy-ul Angular direcționează `/api/**` către Flask la
`http://127.0.0.1:5000`. Pentru o instalare de producție,
aceeași origine trebuie să servească și calea `/api/v1`.
Componenta afișează numărul de platforme încărcate, 667 pentru versiunea
GIS curentă. Punctele reprezintă amplasamentele de referință din harta
Primăriei Sectorului 6. Harta de bază rămâne disponibilă dacă un strat
eșuează sau dacă API-ul returnează o listă goală.

```powershell
npm run build
npm test -- --watch=false
```

În Dashboard, selectorul **Simulare** pornește cu cea mai recentă rulare.
Apasă **Actualizează** pentru a reciti lista și containerele din Flask.
Filtrul **Fracție** schimbă culorile și detaliile afișate la clic pe o
platformă activă. Pentru **Toate fracțiile**, culoarea indică nivelul
maxim de umplere de pe platformă. Legenda folosește pragul rulării
selectate. Marcajele gri indică amplasamente de referință sau lipsa
datelor operaționale pentru filtrul curent. Analiza urbană afișează
harta de referință, iar detaliile amplasamentelor sunt disponibile pe
ambele pagini.

În Dashboard, marcajele în formă de camion arată poziția și starea
vehiculelor din simularea selectată. Filtrul **Fracție** se aplică și
vehiculelor, iar **Afișează vehiculele** le ascunde sau le afișează
independent de platforme. Harta indică numărul de vehicule din filtru și
totalul rulării. Un clic pe camion afișează încărcătura, distanța parcursă
și ultima actualizare simulată. Când mai multe marcaje se suprapun, folosește
săgețile din popup pentru a parcurge rezultatele. **Actualizează** recitește
atât containerele, cât și vehiculele.

## PostgreSQL și importul GIS în T09

Schema privată `wasteoptima` are 17 tabele pe Supabase PostgreSQL 17.12. Cele trei migrații aprobate sunt aplicate. Importul tranzacțional verifică manifestul și datele persistate, iar reimportul aceleiași versiuni returnează același UUID. Restaurarea backupului real a fost verificată într-o instanță izolată.

- [Modelul fizic și responsabilitățile tabelelor](docs/t09-database-design.md)
- [Comenzile de migrare, validare și import local](database/README.md)
- [Proveniența, artefactele și limitele GIS](data/README.md)
- [Operarea găzduită, backupul și rezultatele validării](docs/t09-hosted-deployment.md)

## API REST de citire (T10)

Flask citește datele PostgreSQL sub prefixul `/api/v1`. Listele răspund
cu `{"data": [...]}` și pot fi goale. Detaliile răspund cu
`{"data": {...}}`. Un identificator invalid primește HTTP 400, o resursă
inexistentă HTTP 404, iar o conexiune indisponibilă HTTP 503. Erorile
folosesc obiectul `error` cu câmpurile `code` și `message`.

| Endpoint GET | Date returnate |
|---|---|
| `/api/v1/gis/platforms` | Platformele ultimei versiuni GIS importate, cu ID sursă, versiune, coordonate și informații de rutare |
| `/api/v1/gis/platforms/<id>` | Platforma din aceeași versiune, identificată prin ID-ul sursă întreg pozitiv |
| `/api/v1/runs` | Rulări de simulare, cele mai recente primele |
| `/api/v1/runs/<id>` | Stare, strategie, parametri de timp și legături către scenariu și setul GIS |
| `/api/v1/runs/<id>/containers` | Containerele rulării, fracții, volume și coordonatele platformelor din rulare |
| `/api/v1/runs/<id>/vehicles` | Vehiculele rulării, stare, încărcătură și poziție |
| `/api/v1/runs/<id>/routes` | Traseele rulării, stare, distanță, timpi, geometrie GeoJSON `LineString` și opriri ordonate |

ID-ul rulării este un UUID. Coordonatele sunt WGS84 în ordinea longitudine,
latitudine. Timpurile sunt ISO 8601 în UTC. Valorile PostgreSQL `bigint`,
inclusiv nodurile și volumele în mililitri, sunt șiruri zecimale pentru
a păstra precizia în JavaScript. API-ul ascultă local pe loopback.
Sănătatea serviciului și cele două endpointuri GIS sunt publice.
Endpointurile `/api/v1/runs` cer `Authorization: Bearer <Firebase ID token>`
și un rol RTDB `operator` sau `analyst`. Tokenurile lipsă, nevalide,
expirate sau revocate primesc 401, rolurile nepermise primesc 403,
iar dependențele Firebase indisponibile primesc 503.

```powershell
$api = 'http://127.0.0.1:5000/api/v1'
curl.exe -fsS "$api/gis/platforms"
curl.exe -fsS "$api/gis/platforms/1"
curl.exe -i "$api/runs"
```

Ultima comandă trebuie să returneze 401.

### Autorizarea Flask cu Firebase Admin (T17)

1. În **Firebase Console → Project settings → General**, verifică ID-ul proiectului folosit și de Angular. În **Realtime Database**, copiază URL-ul instanței unde sunt atribuite rolurile la `/user_roles/<UID>`. Verifică utilizatorii demo și rolurile prin pașii de mai sus.
2. În **Google Cloud Console → IAM & Admin → Service Accounts**, folosește un cont de serviciu dedicat din același proiect. Atribuie-i **Firebase Authentication Viewer** și **Firebase Realtime Database Viewer**. Proprietarul furnizează separat fișierul JSON autorizat și îl păstrează în `WasteOptima-local/deployment/`, cu acces local restricționat. Configurația Web Angular rămâne în fișierul ei separat. [Roluri IAM Firebase](https://firebase.google.com/docs/projects/iam/roles-predefined-product)
3. Creează `WasteOptima-local/deployment/firebase.env` cu următoarele trei intrări. Păstrează profilul Supabase `runtime.env` și fișierul CA existente.

```dotenv
WASTEOPTIMA_FIREBASE_PROJECT_ID=ID_PROIECT_FIREBASE
WASTEOPTIMA_FIREBASE_DATABASE_URL=https://NUME_BAZA.europe-west1.firebasedatabase.app
WASTEOPTIMA_FIREBASE_ADMIN_FILE='D:/cale/privata/WasteOptima-local/deployment/firebase-admin-service-account.json'
```

Din rădăcina proiectului, validează profilurile și reconstruiește imaginea Flask la prima pornire după actualizare.

```powershell
& .\scripts\start-wasteoptima.ps1 -ValidateOnly
& .\scripts\start-wasteoptima.ps1 -Build
```

Scriptul montează fișierul JSON doar în backend, în mod citire.
Fără profilul Firebase, sănătatea serviciului și GIS rămân disponibile,
iar cererile de simulare cu un token primesc 503. Verificarea tokenului
folosește semnătura, proiectul, expirarea și starea contului din
Firebase Authentication, apoi citește rolul curent din RTDB.
[Verificarea tokenurilor Firebase](https://firebase.google.com/docs/auth/admin/verify-id-tokens)

Pornește Angular cu `npm start` din `frontend/`, autentifică-te ca operator
și selectează o rulare în Dashboard. În **Network** verifică răspunsurile
200 pentru `runs`, `containers` și `vehicles`, fără să copiezi antetele.
Reîncarcă pagina, schimbă rularea, apasă **Actualizează** și apoi
**Deconectare**. Repetă cererea fără autentificare pentru a confirma 401.

Migrația `0004_rest_api_reads.sql` adaugă doar `SELECT` pentru
`wasteoptima_app` pe `simulation_run`, `run_platform`, `container`,
`vehicle` și `route`. Aplicarea la Supabase rămâne o operațiune separată,
după aprobarea proprietarului. [Verificarea și aplicarea migrației T10](docs/t09-hosted-deployment.md#activarea-api-ului-t10)

## Simulator MQTT (T11)

Pornește backendul și RabbitMQ conform [instrucțiunilor de pornire](#pornirea-backendului-și-a-serviciului-rabbitmq).
Simulatorul cere platformele reale din `GET /api/v1/gis/platforms`.
Selectează reproductibil, cu seed, dintr-o singură versiune GIS. Sunt
eligibile platformele care au nod apropiat în componenta rutabilă și un
nod de rutare valid. Fiecare platformă activă are câte un container pentru
plastic și metal, hârtie și carton, biodegradabil și rezidual. Vehiculele
au fracții compatibile și rămân la platformele reale inițiale, în starea
`idle`, până la integrarea comenzilor.

Din rădăcina proiectului, folosește mediul de mesagerie existent sau creează-l
cu comenzile de mai jos. Simulatorul preia gazda, portul MQTT și datele de
autentificare RabbitMQ din `.env`.

```powershell
python -m venv .\tmp\messaging-venv
$python = '.\tmp\messaging-venv\Scripts\python.exe'
& $python -m pip install -r requirements-messaging.txt

# Demonstrație cu 10 platforme, 40 de containere și trei cicluri a câte 5 secunde.
& $python -m simulator --platforms 10 --smoke

# Referință cu 62 de platforme, 248 de containere, cinci vehicule și prag de 80%.
& $python -m simulator --platforms 62 --vehicles 5 --interval-seconds 5 --duration-seconds 60 --seed 42

# Exemplu de capacitate și rată configurate pentru o fracție.
& $python -m simulator --platforms 10 --smoke --capacity-ml BIODEGRADABLE=500000 --rate-ml-per-second BIODEGRADABLE=1000

& $python -m unittest discover -s simulator/tests -v
```

Pragul se schimbă cu `--threshold-pct`, iar capacitatea comună a vehiculelor
cu `--vehicle-capacity-ml` (implicit 8.000.000 ml). Pentru alt backend,
setează `--api-base` la adresa care include prefixul `/api/v1`.
Capacitățile și ratele implicite sunt valori simulate.

| Fracție | Capacitate (ml) | Rată medie (ml/s) |
|---|---:|---:|
| `PLASTIC_METAL` | 1.100.000 | 650 |
| `PAPER_CARDBOARD` | 1.100.000 | 450 |
| `BIODEGRADABLE` | 660.000 | 900 |
| `RESIDUAL` | 1.100.000 | 1.100 |

Seed-ul controlează selecția, umplerea inițială și variația generării.
Cantitatea care depășește capacitatea se acumulează separat. Atingerea
pragului setează `threshold_reached`. Containerul continuă să acumuleze
deșeuri până la capacitate, iar colectarea aparține sarcinilor ulterioare.
Un ultim ciclu poate fi mai scurt dacă durata diferă de un multiplu al
intervalului. `Ctrl+C` închide sesiunea MQTT.

### Telemetrie și inițializare pentru T12

- Topicurile sunt `wasteoptima/runs/{run_id}/containers/{container_id}/telemetry`
  și `wasteoptima/runs/{run_id}/vehicles/{vehicle_id}/telemetry`.
  RabbitMQ le livrează prin `amq.topic`, cu puncte în cheia AMQP.
  Publicarea folosește QoS 1, `retain=false` și așteaptă confirmarea brokerului.
  [Confirmarea publicării în Paho](https://eclipse.dev/paho/clients/python/docs/)
- Mesajele JSON au `schema_version: 1`, UUID-uri pentru `message_id`,
  `run_id` și entitate, `sequence` de la 1 pentru fiecare entitate,
  `simulated_at` în UTC și `fraction`. Consumatorii pot folosi UUID-ul
  mesajului și secvența pentru deduplicare și ordonare.
- Containerele trimit `run_platform_id`, `capacity_ml`, `volume_ml`,
  `excess_generated_ml`, `fill_level_pct`, `waste_volume_liters`,
  `threshold_reached` și `status`. Valorile întregi în mililitri sunt
  valorile de referință. Litrii și procentul sunt derivate.
- Vehiculele trimit `longitude`, `latitude`, `capacity_ml`, `load_ml`,
  `distance_travelled_mm` și `status`.

Înainte de prima publicare, simulatorul scrie snapshotul JSON v1 în
`../WasteOptima-local/snapshots/<run_id>.json`. Folosește
`--snapshot-dir` pentru alt director privat din afara repository-ului.
Snapshotul conține ID-ul GIS, scenariul, rularea și parametrii ei,
platformele, vehiculele și containerele cu stările și UUID-urile inițiale.
Rândurile de infrastructură se raportează la `run.run_id` și la
`gis_dataset_id` din snapshot. T12 poate folosi fișierul pentru a crea
înregistrările înainte de a procesa telemetria, păstrând aceleași ID-uri.
Simulatorul folosește doar citirea GIS prin Flask și publicarea MQTT.

## Persistența telemetriei (T12)

După aplicarea autorizată a migrației `0005_telemetry_persistence.sql`,
pornește backendul și RabbitMQ conform instrucțiunilor de mai sus. În
terminalul workerului, din rădăcina proiectului:

```powershell
python -m venv .\tmp\messaging-venv
$python = '.\tmp\messaging-venv\Scripts\python.exe'
& $python -m pip install -r requirements-messaging.txt -r backend/requirements.txt
& $python -m backend.telemetry
```

Workerul folosește `.env` pentru RabbitMQ și
`../WasteOptima-local/deployment/runtime.env` pentru rolul
`wasteoptima_app`. Folosește calea CA de pe gazdă și verifică hostname-ul
și ambele legături TLS. Opțiunile `--runtime-profile` și
`--snapshot-dir` permit alte căi private. Așteaptă mesajul
`Consuming wasteoptima.telemetry.` înainte de a porni simulatorul,
ca telemetria să aibă o coadă de destinație.

Într-un al doilea terminal, rulează demonstrația limitată la trei cicluri.
Folosește același director privat de snapshoturi pentru ambele procese.

```powershell
& .\tmp\messaging-venv\Scripts\python.exe -m simulator --platforms 10 --smoke
```

Coada durabilă `wasteoptima.telemetry` primește din `amq.topic` cheile
`wasteoptima.runs.*.containers.*.telemetry` și
`wasteoptima.runs.*.vehicles.*.telemetry`. Primul mesaj valid
inițializează rularea din snapshotul `<run_id>.json` cu UUID-urile
și valorile inițiale ale simulatorului. Confirmarea AMQP urmează după
COMMIT. Mesajele invalide sunt respinse fără retransmitere. La o eroare
temporară a bazei, workerul se oprește și RabbitMQ poate livra din nou
mesajul neconfirmat la repornire. `Ctrl+C` închide consumatorul.

Duplicatele sunt confirmate fără efecte suplimentare. Mesajele valide
sosite târziu completează istoricul fără să schimbe starea entității.
Ceasul rulării avansează până la cel mai nou moment acceptat. Rularea
devine `completed` când toate containerele și vehiculele ajung la
orizontul simulat. Volumele din PostgreSQL sunt întregi în mililitri.

Autentifică-te în Dashboard ca operator și selectează rularea afișată de
simulator pentru a verifica încărcarea containerelor și a vehiculelor.

Pentru verificarea în PostgreSQL, folosește o sesiune `psql` separată și un
serviciu libpq privat `wasteoptima_hosted_runtime` pregătit cu loginul
pooler al rolului `wasteoptima_app`, calea CA de pe gazdă și
`sslmode=verify-full`. Introdu parola la promptul mascat:

```powershell
$env:PGSERVICEFILE = '<CALEA PRIVATĂ CĂTRE pg_service.conf>'
try {
    psql -X -W -v ON_ERROR_STOP=1 'service=wasteoptima_hosted_runtime'
} finally {
    Remove-Item Env:PGSERVICEFILE
}
```

```sql
\prompt 'UUID rulare: ' run_id
BEGIN READ ONLY;
SELECT status, simulated_at, state_version
FROM wasteoptima.simulation_run WHERE run_id = :'run_id'::uuid;
SELECT entity_type, count(*), min(sequence), max(sequence)
FROM wasteoptima.telemetry WHERE run_id = :'run_id'::uuid GROUP BY entity_type;
COMMIT;
```

Demonstrația produce 135 de rânduri de istoric. Configurația de referință
produce 253 de mesaje la fiecare cinci secunde. Folosește durate limitate
pe Supabase și monitorizează spațiul ocupat. Istoricul se păstrează pentru
verificări, fără ștergere automată în T12.
[Aplicarea autorizată a migrației T12](docs/t09-hosted-deployment.md#activarea-workerului-t12)

## Proiecția PostgreSQL în Firebase RTDB (T18)

PostgreSQL păstrează starea autoritară. Workerul T12 confirmă mesajele AMQP
după commit. Procesul separat `backend.firebase_sync` verifică versiunile
persistate la fiecare două secunde și citește fiecare rulare într-o
tranzacție PostgreSQL `REPEATABLE READ READ ONLY`. O tranzacție Firebase
înlocuiește atomic proiecția acelei rulări. Versiunile sunt comparate numeric.
Schema T18 gestionează întregul nod `/runs/<run_id>`.

### Contul de serviciu și pornirea

1. În proiectul Firebase configurat la T17, proprietarul furnizează un cont de serviciu separat pentru publicare. În **Google Cloud Console → IAM & Admin**, atribuie-i un rol cu `firebasedatabase.instances.get` și `firebasedatabase.instances.update`. Contul de autorizare Flask T17 rămâne Viewer. Permisiunile IAM RTDB se aplică la nivel de instanță. Aplicația limitează scrierile la `/runs/<run_id>`, iar regulile pentru clienți și `/user_roles` se aplică în continuare. [Permisiuni Firebase IAM](https://firebase.google.com/docs/projects/iam/permissions)
2. Salvează fișierul JSON autorizat în directorul privat, de exemplu `WasteOptima-local/deployment/firebase-publisher-service-account.json`. În același director, creează `firebase-publisher.env` cu o singură intrare.

```dotenv
WASTEOPTIMA_FIREBASE_PUBLISHER_FILE='D:/cale/privata/WasteOptima-local/deployment/firebase-publisher-service-account.json'
```

Publisherul preia proiectul și URL-ul RTDB din `firebase.env` (T17).
Verifică faptul că cele două conturi de serviciu au identități diferite și
aparțin aceluiași proiect Firebase. Pentru PostgreSQL folosește profilul
`runtime.env` și verificările TLS existente.

Pornește Docker și workerul T12 conform instrucțiunilor anterioare. Din
rădăcina proiectului, lansează publisherul în alt terminal cu același
mediu Python folosit pentru T12.

```powershell
$python = '.\tmp\messaging-venv\Scripts\python.exe'
& $python -m backend.firebase_sync
```

### Contractul RTDB pentru T21

| Cheie în `/runs/<run_id>` | Date |
|---|---|
| `schema_version`, `state_version` | `1` numeric pentru schema proiecției, respectiv versiunea PostgreSQL ca șir zecimal |
| `run_id`, `scenario_id`, `gis_dataset_id`, `strategy`, `status`, `simulated_time` | Metadatele rulării, starea, ceasul simulat UTC, marcajele de timp relevante, seed-ul, orizontul și pragul în puncte de bază |
| `containers/<container_id>` | UUID-ul, platforma, fracția, coordonatele WGS84, capacitatea, volumul, surplusul, starea, ultimul moment simulat, `fill_basis_points` și `threshold_reached` |
| `vehicles/<vehicle_id>` | UUID-ul, cheia logică, fracția, coordonatele WGS84, capacitatea, încărcătura, distanța, starea, ultimul moment simulat și `load_basis_points` |
| `active_alerts/<container_id>` | Alertă `fill_threshold` cât timp volumul atinge sau depășește pragul rulării, cu fracție, platformă, volum, capacitate și grad de umplere |
| `live_metrics` | `container_count`, `vehicle_count`, `active_alert_count`, `full_container_count`, `waste_volume_ml`, `excess_generated_ml`, `vehicle_load_ml`, `distance_travelled_mm` |

Valorile `bigint`, volumele în mililitri, distanțele în milimetri și sumele
lor sunt șiruri zecimale. Pentru comparația versiunilor, clientul T21
poate folosi `BigInt`. Câmpurile SQL nule sunt omise, inclusiv ultimul
moment simulat înainte de prima telemetrie. O colecție absentă în
interiorul unei proiecții existente echivalează cu o colecție goală.
Un nod de rulare absent în RTDB înseamnă că proiecția încă nu este
disponibilă. Indicatorul de operațiuni de colectare și traseele active
rămân nedisponibile în această proiecție, în așteptarea sarcinilor lor.

### Reîncercare, repornire și verificare

- La o eroare Firebase, procesul reîncearcă pentru rularea respectivă, cu întârzieri de 1, 2, 4, 8, 16 și cel mult 30 de secunde, verificate la fiecare ciclu de scanare. Citește din nou ultima stare comisă, inclusiv când nu sosesc mesaje MQTT.
- La pornire, procesul verifică toate rulările PostgreSQL, inclusiv cele finalizate. Completează proiecțiile lipsă sau vechi. O versiune egală cu date identice nu generează o scriere. Un nod existent fără versiune validă, o versiune mai nouă în RTDB, o schemă necunoscută sau date diferite la aceeași versiune produc un avertisment și păstrează datele existente. Compară versiunile înainte de orice corecție manuală.
- În **Firebase Console → Realtime Database → Data**, verifică `/runs/<run_id>` după o rulare demo. Compară versiunea, starea, containerele și vehiculele cu datele REST. Oprește publisherul, lasă workerul T12 să finalizeze rularea, apoi repornește publisherul după încheierea telemetriei. Verifică dacă proiecția ajunge la ultima versiune și starea `completed`.

## Planificarea traseelor de colectare (T19)

Planificatorul folosește graful privat `data/processed/sector6_roads_routable.graphml`.
Înregistrarea `graph_routable` a versiunii GIS asociate rulării furnizează
SHA-256 și dimensiunea verificate înainte de citirea fișierului. Pentru
un fișier identic din alt director privat, folosește `--graph <cale>`.

Migrația `0006_route_planning.sql` acordă drepturi limitate pentru
planificare și citirea opririlor. Pe Supabase, aplică migrația numai după
aprobarea proprietarului, conform [pașilor pentru baza găzduită](docs/t09-hosted-deployment.md#activarea-planificatorului-t19).
După migrare, reconstruiește imaginea Flask și repornește backendul cu
`& .\scripts\start-wasteoptima.ps1 -Build`. În mediul Python folosit
pentru worker actualizează dependențele cu `pip install -r backend/requirements.txt`.

### Algoritm și limite

Ordinea solicitărilor este prioritatea descrescătoare, apoi momentul
creării și UUID-ul. Dintre vehiculele în așteptare din aceeași fracție,
planificatorul alege vehiculul cu spațiu suficient și cea mai scurtă
distanță suplimentară, cu departajare după UUID. Fiecare oprire rezervă
volumul curent al containerului în mililitri din capacitatea rămasă.

NetworkX calculează distanța pe muchii orientate, în metri. Poziția
vehiculului se atașează nodului de drum cel mai apropiat. Geometria folosește
muchiile selectate, inclusiv curbele OSM. Distanța de atașare în afara
grafului nu este inclusă. O oprire în același nod are distanța zero.
Solicitările fără vehicul compatibil, capacitate sau traseu rămân
`pending`, cu motiv în raport. Algoritmul este greedy și evaluează
următoarea oprire, cu vehicule eligibile fără traseu planificat sau activ.
Un plan salvat rămâne fix între comenzi. Traseele, opririle și atribuirea
solicitărilor se salvează în aceeași tranzacție, sub același lock de rulare
folosit de T12. O tranzacție cu modificări avansează `state_version` o dată.

### Demonstrație

Pornește [workerul T12](#persistența-telemetriei-t12) și simulatorul în
terminale separate. Pentru
demonstrație, intervalul de 30 de secunde lasă timp pentru oprirea
simulatorului după prima linie `Cycle 1`. Oprește simulatorul cu
`Ctrl+C` după primul ciclu. În răspunsul autorizat
`GET /api/v1/runs/<run_id>`, așteaptă starea `running` și
`state_version` egal cu `42`, după aplicarea celor 40 de mesaje de
la containere și a celor două mesaje de la vehicule.

```powershell
$python = '.\tmp\messaging-venv\Scripts\python.exe'
& $python -m simulator --platforms 10 --vehicles 2 --seed 42 --interval-seconds 30 --duration-seconds 600
```

În Dashboard, ca operator, selectează rularea și identifică UUID-urile
containerelor din răspunsul autorizat `/runs/<run_id>/containers`.
Opțiunea repetabilă `--demo-container` pregătește până la zece solicitări
programate pentru containere alese explicit. Fără `--apply`, comanda
afișează o previzualizare și poate fi folosită inclusiv pentru rulări
finalizate. Folosește aceleași UUID-uri la salvare.

```powershell
$run = '<UUID RULARE>'
$container = '<UUID CONTAINER DISPONIBIL>'
& $python -m backend.routing --run-id $run --demo-container $container
& $python -m backend.routing --run-id $run --demo-container $container --apply
```

Pentru planificarea solicitărilor deja existente, rulează comanda fără
`--demo-container`. Salvează numai în rulări inițializate, active sau
puse în pauză. Repetă comanda după salvare și verifică în raport că nu
apar rute sau rezervări duplicate. Endpointul autorizat
`GET /api/v1/runs/<run_id>/routes` păstrează câmpurile T10 și adaugă
`stops`, ordonat după `stop_no`. Opririle conțin ID-ul solicitării sau
al punctului de descărcare, iar pentru solicitări includ informații
despre container și platformă.

## Istoricul operațiunilor de colectare (T20)

Pagina **Istoric** este disponibilă rolurilor `operator` și `analyst`.
Selectează inițial ultima rulare creată. **Actualizează** reîncarcă lista și
istoricul rulării selectate. Filtrele de fracție și stare se aplică local,
iar orele simulate se afișează în UTC. Un volum indisponibil apare separat
de `0 L`.

### Contractul REST

`GET /api/v1/runs/<run_id>/operations` cere `Authorization: Bearer <token Firebase>`
și returnează `{"data": [...]}`. Înregistrările provin din `collection_operation`.
Sunt incluse încercările `succeeded`, `failed` și `cancelled`, ordonate după
`finished_sim_at` descrescător și apoi după `operation_id` crescător. O rulare
existentă poate întoarce `{"data": []}`. Traseele planificate și telemetria
singure lasă istoricul gol.

| Câmpuri | Semnificație |
| --- | --- |
| `run_id`, `operation_id`, `route_id`, `stop_no`, `attempt_no` | Rularea, încercarea și oprirea asociată |
| `fraction_code`, `vehicle_id`, `vehicle_logical_key` | Fracția și identificarea vehiculului |
| `request_id`, `container_id`, `run_platform_id`, `reference_platform_id`, `platform_logical_key`, `platform_label` | Locația de colectare, cu `null` unde relația sau eticheta lipsește |
| `disposal_point_id`, `disposal_point_name`, `longitude`, `latitude` | Punctul de descărcare, dacă oprirea îl vizează, și coordonatele WGS84 ale locației |
| `status`, `actual_volume_ml`, `started_sim_at`, `finished_sim_at`, `failure_code` | Rezultat, mililitri ca șir zecimal sau `null`, date ISO 8601 în UTC și codul de eroare, dacă există |

Erorile folosesc `{"error":{"code":"…","message":"…"}}`, cu `400`
pentru UUID invalid, `401` pentru token absent sau invalid, `403` pentru rol
nepermis, `404` pentru rulare inexistentă și `503` pentru o dependență
indisponibilă.

### Migrare și verificare

Migrația `0007_collection_history_reads.sql` acordă rolului `wasteoptima_app`
citire doar pe coloanele folosite din `collection_operation` și `disposal_point`.
Pe baza găzduită, cere aprobarea proprietarului înaintea migrării. Folosește
mediul Python și țintele private configurate în
[procedura găzduită](docs/t09-hosted-deployment.md#ținte-administrative-și-securitate).
Pentru o instanță actualizată până la T19, `status` va afișa șase migrații
aplicate și una în așteptare. După migrare sunt așteptate șapte aplicate
și zero în așteptare.

```powershell
$private = (Resolve-Path '..\WasteOptima-local').Path
$python = Join-Path $private 'deployment/venv/Scripts/python.exe'
$migrator = Join-Path $private 'deployment/migrator.json'
$runtime = Join-Path $private 'deployment/runtime.json'
$project = '<REFERINȚĂ PROIECT CONFIRMATĂ>'
& $python -B -m database.hosted --target $migrator status
& $python -B -m database.hosted --target $migrator migrate --confirm-project $project --approve migrate
& $python -B -m database.hosted --target $migrator status
& $python -B -m database.hosted --target $runtime runtime-check
& .\scripts\start-wasteoptima.ps1 -Build
```

Pentru verificarea locală a istoricului populat, folosește instanța
PostgreSQL temporară. Testul creează încercări reușite, eșuate și anulate
și verifică accesul cu rolul runtime. Rulează comenzile din rădăcina proiectului.

```powershell
docker compose build backend
& .\database\test-postgres.ps1 -Action test -PostgresImage postgres:17.12 -PytestArguments @('backend/tests')
& .\database\test-postgres.ps1 -Action hosted-test -PostgresImage postgres:17.12
Push-Location frontend
npm test -- --watch=false
$output = Join-Path $env:TEMP ('wasteoptima-t20-' + [Guid]::NewGuid().ToString('N'))
npm run build -- --output-path $output
Pop-Location
```

Pentru verificarea în browser, pornește frontendul cu `npm start` din
`frontend` și folosește configurația Firebase T17 existentă. Intră în
**Istoric** ca operator sau analist, schimbă simularea, aplică filtrele și
apasă **Actualizează**. În fila **Network** verifică răspunsul la
`/api/v1/runs/<run_id>/operations`, fără a copia tokenul. O rulare cu doar
telemetrie sau trasee planificate afișează mesajul de istoric gol.
Verifică separat că un administrator este redirecționat din `/history`.

## Dashboard în timp real (T21)

Pagina **Dashboard operațional** rămâne disponibilă operatorului. Lista de
simulări vine din REST și **Actualizează** permite descoperirea rulărilor noi.
Pentru simularea selectată, Dashboard citește prin Firebase SDK numai nodul
`/runs/<run_id>`. Versiunea, metadatele, containerele, vehiculele, alertele
active și indicatorii provin din aceeași proiecție T18. Harta păstrează
poziția, zoomul, fracția selectată și vizibilitatea vehiculelor.

- **Date în timp real (RTDB)** indică o proiecție validă și conexiune activă.
- **Date REST** indică date citite din PostgreSQL când proiecția nu este încă
  disponibilă. Citirea containerelor și a vehiculelor este verificată între
  două citiri ale aceleiași versiuni. Alertele și numărul containerelor pline
  sunt disponibile din proiecția T18.
- **Ultimele date disponibile · neactualizate** păstrează ultima stare validă
  în timpul unei întreruperi. Starea conexiunii RTDB și ultimul timp simulat
  se afișează separat. Timpul simulat indică și progresul publisherului
  atunci când conexiunea browserului rămâne activă.

O rulare prezentă în RTDB, cu colecții omise, poate avea zero entități.
Un nod de rulare absent pornește citirea REST. Alertele dispar când sunt
rezolvate în proiecția acceptată. Indicatorul **Operațiuni de colectare**
este indisponibil pe Dashboard. Încercările finalizate sunt în **Istoric**.

### Pornire și demonstrație

Folosește configurația Firebase T17, regulile RTDB și contul de publisher
T18 deja aprobate pentru mediul de demonstrație. Pentru o verificare numai
în citire, selectează o rulare existentă și sari peste pornirea simulatorului.

Din rădăcina proiectului pornește serviciile și pregătește mediul workerelor.

```powershell
& .\scripts\start-wasteoptima.ps1 -Build
python -m venv .\tmp\messaging-venv
& .\tmp\messaging-venv\Scripts\python.exe -m pip install -r requirements-messaging.txt -r backend/requirements.txt
```

Rulează următoarele două comenzi în terminale separate, din rădăcina proiectului.

```powershell
& .\tmp\messaging-venv\Scripts\python.exe -m backend.telemetry
& .\tmp\messaging-venv\Scripts\python.exe -m backend.firebase_sync
```

Pornește Angular dintr-un alt terminal.

```powershell
cd frontend
npm ci
npm run prepare:gis
npm start
```

Într-un mediu de demonstrație autorizat, pornește simulatorul după ce
workerul AMQP a început consumul. Din rădăcina proiectului rulează:

```powershell
& .\tmp\messaging-venv\Scripts\python.exe -m simulator --platforms 10 --vehicles 5 --seed 42 --interval-seconds 5 --duration-seconds 180 --capacity-ml RESIDUAL=20000 --rate-ml-per-second RESIDUAL=3000
```

1. Intră la [Dashboard](http://127.0.0.1:4200/dashboard) ca operator. Apasă
   **Actualizează** și alege simularea nouă. Verifică 40 de containere,
   cinci vehicule, ora simulată și lista de alerte, care se actualizează
   automat. Compară un popup de platformă cu fracția aleasă și verifică
   că ascunderea vehiculelor se păstrează la următoarea actualizare.
2. În DevTools → **Network**, alege **Offline** și așteaptă indicatorul
   **RTDB deconectat**. Ultimele date rămân vizibile și sunt marcate
   **neactualizate**. Revino la **Online** și așteaptă reconectarea.
   Dacă simulatorul rulează în continuare, timpul simulat ar trebui să
   avanseze fără butonul **Actualizează**. Poți verifica reconectarea și
   pe o rulare finalizată, cu aceeași versiune.
3. Schimbă rularea, dacă există una anterioară, și verifică datele ei.
   Deconectează-te pentru a verifica închiderea dashboardului. Pagina
   **Istoric** rămâne disponibilă separat pentru operatori și analiști.

Pentru regresii locale, rulează `npm test -- --watch=false` din `frontend`
și, din rădăcină, comanda de mai jos pentru PostgreSQL temporar și backend.

```powershell
& .\database\test-postgres.ps1 -Action test -PostgresImage postgres:17.12 -PytestArguments @('backend/tests')
```

## Trasee și opriri pe hartă (T22)

În **Dashboard operațional**, traseele provin din răspunsul REST autorizat
`GET /api/v1/runs/<run_id>/routes`. Se citesc la selectarea simulării și la
**Actualizează**. Telemetria RTDB actualizează separat containerele și
vehiculele. Liniile folosesc coordonatele WGS84 salvate de T19, iar numărul
fiecărei opriri este `stop_no` din PostgreSQL. Culoarea identifică vehiculul
în cadrul hărții, iar stilul liniei arată starea traseului. Punctele de
descărcare au marcaje în romb. Opririle fără coordonate rămân în totalul
traseului, dar sunt omise de pe hartă.

### Verificare cu o rulare T19 salvată

Folosește o bază configurată cu migrația T20 și o rulare care conține deja
trasee persistate. Extinderea răspunsului folosește granturile existente.
Pentru o demonstrație în citire, nu trebuie să pornești simulatorul sau să
reaplici planificatorul.

```powershell
& .\scripts\start-wasteoptima.ps1 -Build
```

Într-un al doilea terminal, din rădăcina proiectului:

```powershell
cd frontend
npm ci
npm run prepare:gis
npm start
```

1. Intră ca operator în [Dashboard](http://127.0.0.1:4200/dashboard), apasă
   **Actualizează** și alege rularea T19. Lasă **Afișează traseele** bifat.
   Verifică numărul traseelor, numărul opririlor și legenda. Un traseu
   T19 proaspăt planificat apare cu linie întreruptă și starea **Planificat**.
2. Deschide popupurile liniei și opririlor. Verifică vehiculul, fracția,
   distanța și timpii simulați ai traseului. Compară numerele opririlor cu
   `stops` din răspunsul REST, în fila **Network**. Dacă rularea conține o
   oprire la descărcare, popupul indică punctul de descărcare. La opriri
   suprapuse, selectează un singur traseu pentru a vedea numerele acestuia.
3. Schimbă **Fracție** și, când sunt mai multe trasee, folosește selectorul
   **Traseu**. Debifează **Afișează traseele** și verifică dispariția liniilor
   și a opririlor, cu harta și celelalte straturi în continuare disponibile.
   Bifează din nou și schimbă rularea pentru a verifica înlocuirea datelor.
4. Dacă telemetria încă rulează, lasă deschis popupul unei opriri și
   urmărește câteva actualizări T21. Traseele și popupul rămân pe hartă.
   Fila **Network** arată o citire nouă a traseelor după **Actualizează**
   sau la schimbarea simulării, fără citiri suplimentare la telemetrie.
