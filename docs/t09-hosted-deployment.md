# T09 — Operarea PostgreSQL găzduit

T09 a livrat schema privată `wasteoptima` cu 17 tabele pe Supabase
PostgreSQL 17.12. Toate cele trei migrații aprobate sunt aplicate.
Publicarea GIS, reimportul idempotent, pornirea Flask cu rolul restricționat
și restaurarea backupului real au fost validate. SSL Enforcement este
activat, Data API este dezactivat, iar tabelele aplicației sunt excluse din
publicațiile Realtime.

## Pornire și oprire

Pornește Docker Desktop și folosește PowerShell din rădăcina proiectului.
Păstrează în `.env` setările RabbitMQ și lasă `DATABASE_URL` gol.
Verifică profilul privat și apoi pornește serviciile:

```powershell
& .\scripts\start-wasteoptima.ps1 -ValidateOnly
& .\scripts\start-wasteoptima.ps1
```

Scriptul caută `deployment/runtime.env` în directorul vecin
`WasteOptima-local`. Pentru alt amplasament adaugă
`-PrivateDirectory '<CALEA DIRECTORULUI PRIVAT>'` la ambele comenzi.
Fișierul conține două câmpuri, fiecare pe câte o linie:

- `WASTEOPTIMA_RUNTIME_DATABASE_URL` folosește schema `postgresql`, loginul
  `wasteoptima_app.<PROJECT_REF>` și parola codificată pentru URI. Ținta este
  hostname-ul Shared Session pooler Frankfurt din Dashboard, portul
  `5432` și baza `postgres`. Parametrii sunt `sslmode=verify-full`,
  `gssencmode=disable` și `sslrootcert=/run/wasteoptima/tls/prod-ca-2021.crt`.
- `WASTEOPTIMA_SUPABASE_CA_FILE` indică printr-o cale absolută fișierul PEM
  `prod-ca-2021.crt` verificat. Compose îl montează read-only în backend.

Folosește o sesiune fără variabile care suprascriu configurația Docker,
Compose, PostgreSQL, Flask sau RabbitMQ. Scriptul verifică offline
configurația Compose și amprenta CA, apoi pornește numai `backend` și
`rabbitmq`. Compose păstrează containerele existente când configurația și
imaginea coincid. Din container, o tranzacție read-only verifică
`session_user = current_user = 'wasteoptima_app'`, TLS client cu
`verify-full` și TLS pe legătura pooler–PostgreSQL. Pornirea reușește
când RabbitMQ este sănătos și Flask răspunde cu HTTP 200 la
`http://127.0.0.1:5000/api/v1/health`. La o eroare corectează profilul
restricționat și repetă verificarea. [Pornirea serviciilor Compose](https://docs.docker.com/reference/cli/docker/compose/up/)

Pentru oprire, rulează din rădăcina proiectului:

```powershell
docker compose --project-directory . --env-file .env -f docker-compose.yml stop backend rabbitmq
```

Comanda păstrează containerele și volumul persistent `rabbitmq_data`.
[Oprirea serviciilor Compose](https://docs.docker.com/reference/cli/docker/compose/stop/)

## Ținte administrative și securitate

Păstrează profilurile, manifestul și arhivele în directorul privat, cu ACL
NTFS pentru operatorii autorizați. Pentru operațiunile administrative și GIS
folosește Python 3.14 cu psycopg binar, dependențele GIS și clientul
PostgreSQL 17. Din rădăcina proiectului:

```powershell
$private = (Resolve-Path '..\WasteOptima-local').Path
$venv = Join-Path $private 'deployment/venv'
py -3.14 -m venv $venv
$python = Join-Path $venv 'Scripts/python.exe'
& $python -m pip install -r backend/requirements.txt -r requirements-gis.txt pyproj==3.8.0
psql --version
pg_dump --version
pg_restore --version
```

Înregistrează ținta verificată din Dashboard în `deployment/admin.json`,
`deployment/migrator.json` și `deployment/runtime.json`. Fișierele conțin
aceleași câmpuri `project_ref`, `host`, `port` (5432), `database`
(`postgres`), `ca_file` (cale absolută) și `ca_sha256` (amprenta
X.509 revizuită). Câmpul `login` este `postgres`, `wasteoptima_migrator`
sau `wasteoptima_app`, respectiv. CLI adaugă sufixul proiectului pentru
autentificarea în pooler și cere parola interactiv, cu ecoul dezactivat.

- `postgres` administrează schema prin bootstrap și activează rolurile dedicate.
- `wasteoptima_owner` este `NOLOGIN` și deține schema, obiectele și registrul.
- `wasteoptima_migrator` poate prelua explicit rolul proprietar pentru
  migrare, publicare și backup.
- `wasteoptima_app` este loginul comun Flask și worker. În schema aplicației, poate citi
  referințele T09 și, după aplicarea migrației 0004, cele cinci tabele
  operaționale necesare API-ului. Migrația 0005 adaugă granturile
  restrânse de inițializare și persistență pentru workerul AMQP.
  Registrul, scrierile GIS și asumarea rolului proprietar sunt interzise.

Politica găzduită verifică privilegiile efective, apartenențele, granturile
`PUBLIC` aprobate și setările persistente `search_path`. `runtime-check`
compară catalogul final ca rol restricționat, iar `status` verifică registrul și
sumele de control. Pornirea obișnuită folosește profilul restricționat.
Înaintea unui nou cutover, cere `status` cu toate migrațiile release-ului
aplicate și zero în așteptare și un `runtime-check` reușit.
[Roluri și migrații](../database/README.md#roluri-și-utilizare-găzduită)

```powershell
$admin = Join-Path $private 'deployment/admin.json'
$migrator = Join-Path $private 'deployment/migrator.json'
$runtime = Join-Path $private 'deployment/runtime.json'

& $python -B -m database.hosted --target $admin inspect
& $python -B -m database.hosted --target $migrator status
& $python -B -m database.hosted --target $runtime runtime-check
```

Rulează comenzile într-o sesiune interactivă fără override-uri libpq
(`PG*`) sau OpenSSL. Confirmă proiectul, identitatea, `client_verify_full`
și `backend_tls`. Pentru o țintă nouă, treci prin SSL Enforcement,
bootstrap, activarea rolurilor și migrare în această ordine, după aprobările
proprietarului. Bootstrapul refuză o schemă sau roluri existente.
[Supabase SSL Enforcement](https://supabase.com/docs/guides/platform/ssl-enforcement)

### Activarea rolurilor pe o țintă nouă

După bootstrap, folosește un serviciu libpq administrativ privat cu
hostname-ul confirmat, portul 5432, baza `postgres`, loginul
`postgres.<PROJECT_REF>`, CA-ul verificat, `sslmode=verify-full`,
`gssencmode=disable` și `connect_timeout=5`. Pornește
`psql -X -W -v ON_ERROR_STOP=1 'service=wasteoptima_hosted_admin'` cu
`PGSERVICEFILE` setat doar în sesiunea dedicată. În `\conninfo` verifică
ținta și TLS client. Verifică apoi `session_user = current_user = 'postgres'`
și `pg_stat_ssl.ssl = true` pentru PID-ul sesiunii curente.

Într-o singură tranzacție, setează
`SET LOCAL password_encryption = 'scram-sha-256'`, folosește
`\password wasteoptima_migrator` și `\password wasteoptima_app` la
prompturile mascate, apoi activează `LOGIN` pe ambele roluri. Fă `COMMIT`
după ce toate operațiunile au reușit. La eroare rulează `ROLLBACK`.
La un rezultat incert verifică rolurile printr-o inspecție nouă înainte de reluare.

## Migrare și publicare GIS

Comenzile `status`, `migrate` și `publish` verifică înainte de conectare
lista ordonată și SHA-256 ale fișierelor SQL aprobate. Registrul, schema și
nomenclatorul se verifică în tranzacția protejată de lockul migrațiilor.
O reaplicare cu registrul complet confirmă starea fără a executa din nou DDL.
Schimbările viitoare cer revizuirea explicită a migrațiilor noi și a
contractului de catalog.

Pentru o operațiune aprobată, folosește referința proiectului și amprenta
exactă din decizia proprietarului. Schema și publicarea GIS au aprobări
distincte. Aceste comenzi sunt destinate intervențiilor deliberate:

```powershell
$project = '<REFERINȚĂ PROIECT CONFIRMATĂ>'
$manifest = '<CALEA MANIFESTULUI PRIVAT APROBAT>'
$release = '<SHA-256 APROBAT PENTRU PUBLICARE>'
& $python -B -m database.hosted --target $admin bootstrap --confirm-project $project --approve bootstrap
& $python -B -m database.hosted --target $migrator migrate --confirm-project $project --approve migrate
& $python -B -m database.hosted --target $migrator publish --confirm-project $project --approve publish --gis-root . --manifest $manifest --fingerprint $release --approve-release $release
```

Activează rolurile între bootstrap și migrare pe o țintă nouă. Publicarea
validează manifestul și artefactele înainte de conectare. După verificarea
schemei, un lock exclusiv serializează publicarea. Înregistrările și
verificarea lor fac parte din aceeași tranzacție. O repetare verificată
confirmă același UUID și returnează `created=false`. Dacă rezultatul unui
COMMIT este incert, verifică starea într-o sesiune proaspătă. Utilizează
reimportul numai în cadrul unei publicări autorizate.

### Activarea API-ului T10

Release-ul T10 se încheie cu migrația 0004. CLI verifică toate migrațiile
distribuite, iar comanda `migrate` le aplică pe cele în așteptare.
Folosește pașii pentru release-ul curent.

### Activarea workerului T12

Aplică migrația pe Supabase doar după aprobarea proprietarului. Din
rădăcina proiectului, cu mediul Python și țintele private de mai sus,
rulează mai întâi `status`. Pentru o instanță T10 trebuie să raporteze
patru migrații aplicate și una în așteptare.

```powershell
$project = '<REFERINȚĂ PROIECT CONFIRMATĂ>'
& $python -B -m database.hosted --target $migrator status
& $python -B -m database.hosted --target $migrator migrate --confirm-project $project --approve migrate
& $python -B -m database.hosted --target $migrator status
& $python -B -m database.hosted --target $runtime runtime-check
```

După confirmarea celor cinci migrații aplicate, zero în așteptare și
privilegiile runtime, pornește workerul înaintea simulatorului. Aceste
numere descriu release-ul T12.
[Comenzi și verificarea telemetriei](../README.md#persistența-telemetriei-t12)

Dacă backendul folosește o imagine anterioară T10, reconstruiește-o și
pornește serviciile cu profilul privat verificat.

```powershell
docker compose --project-directory . --env-file .env -f docker-compose.yml build backend
if ($LASTEXITCODE -ne 0) { throw 'Buildul Flask a eșuat.' }
& .\scripts\start-wasteoptima.ps1
curl.exe -fsS http://127.0.0.1:5000/api/v1/health
curl.exe -fsS http://127.0.0.1:5000/api/v1/gis/platforms
curl.exe -i http://127.0.0.1:5000/api/v1/runs
```

Ultima cerere verifică răspunsul 401 fără autentificare. Configurează
Firebase Admin pentru a verifica răspunsul autentificat. O instanță cu
doar datele T09 răspunde atunci cu o listă de rulări goală.
[Configurarea autorizării Flask](../README.md#autorizarea-flask-cu-firebase-admin-t17)

### Activarea planificatorului T19

Versiunea T19 adaugă migrația 0006 cu granturile de planificare. După
aprobarea proprietarului, folosește aceleași ținte private și secvența
`status`, `migrate --confirm-project ... --approve migrate`, `status`
și `runtime-check`. Pentru o instanță T18, verificarea inițială trebuie
să raporteze cinci migrații aplicate și una în așteptare. După aplicare,
verifică șase migrații aplicate și zero în așteptare. Contractul de
catalog și granturile restrânse T19 fac parte din verificarea runtime.
[Comenzile planificatorului](../README.md#planificarea-traseelor-de-colectare-t19)

### Incidentul H.4 și conectivitatea

Sesiunea Supabase folosea `extra_float_digits=0`. Ieșirea text a rotunjit
valori `double precision` și a schimbat amprenta canonică la recitirea
platformelor. Verificarea a respins publicarea, iar rollbackul a lăsat
goale toate cele patru tabele GIS. Corecția cere rezultate binare pentru
rândurile persistate și păstrează compararea SHA-256 pe reprezentarea exactă
`float.hex()`. Testele au confirmat precizia, reimportul, detectarea
corupției și rollbackul. Publicarea și reimportul găzduite au reușit după
corecție. [Ieșirea numerică PostgreSQL 17](https://www.postgresql.org/docs/17/datatype-numeric.html)

Au fost observate și erori intermitente de conectare în mediul găzduit.
Cauza exactă nu a fost stabilită. La o nouă eroare, verifică o sesiune
proaspătă și starea operațiunii înainte de reluare, cu aceleași cerințe TLS.

## Backup și recuperare

Folosește clientul PostgreSQL 17 și servicii libpq private distincte
pentru sesiunea migratorului și instanța izolată de restaurare. Verifică
destinația și ambele legături TLS ale sesiunii găzduite înainte de dump.
Salvează arhiva custom numai pentru schema aplicației și calculează
amprenta înainte și după restaurare.

```powershell
$backup = '<CALEA PRIVATĂ A ARHIVEI>'
$serviceFile = Join-Path $private 'deployment/pg_service.conf'
$env:PGSERVICEFILE = $serviceFile
try {
    pg_dump --dbname='service=wasteoptima_hosted_migrator' --role=wasteoptima_owner --format=custom --schema=wasteoptima --lock-wait-timeout=5s --file=$backup
    if ($LASTEXITCODE -ne 0) { throw 'Backupul a eșuat.' }
    Get-FileHash -Algorithm SHA256 -LiteralPath $backup
    pg_restore --list $backup
    if ($LASTEXITCODE -ne 0) { throw 'Arhiva nu a putut fi inspectată.' }
} finally {
    Remove-Item Env:PGSERVICEFILE
}
```

În instanța izolată pregătește rolurile și schema goală cu același
proprietar. Din lista verificată exclude crearea schemei deja pregătite,
apoi salvează lista și confirmă identitatea destinației izolate.

```powershell
$list = '<CALEA PRIVATĂ A LISTEI REVIZUITE>'
$env:PGSERVICEFILE = $serviceFile
try {
    pg_restore --dbname='service=wasteoptima_isolated_restore' --role=wasteoptima_owner --use-list=$list --no-owner --no-acl --single-transaction --exit-on-error $backup
    if ($LASTEXITCODE -ne 0) { throw 'Restaurarea izolată a eșuat.' }
    Get-FileHash -Algorithm SHA256 -LiteralPath $backup
} finally {
    Remove-Item Env:PGSERVICEFILE
}
```

După restaurare aplică granturile de citire conform prefixului din registru.
Pentru T09 refă cele cinci granturi de referință. Pentru un backup care
include 0004, refă și cele cinci granturi operaționale de citire. Pentru
un backup care include 0005, refă și granturile restrânse ale workerului
definite în migrație. Pentru 0006 refă granturile de planificare, iar
pentru 0007 refă granturile `SELECT` pe coloanele istoricului și ale
punctelor de descărcare. Apoi verifică
registrul, proprietarii, catalogul, drepturile runtime, numărul de rânduri
și identitatea și amprentele GIS. Elimină resursele temporare după probă.
Păstrează backupurile, manifestul și dovezile operaționale în afara Git.

## Rezultate și limite

- PostgreSQL 17.12 a trecut verificarea de catalog, a rolurilor, a ambelor
  legături TLS și a reaplicării celor trei migrații. Flask a răspuns HTTP 200
  cu rolul dedicat, iar RabbitMQ a rămas sănătos.
- Versiunea GIS `sector6-reference-2026-12` folosește manifestul v1, cu
  10 artefacte, 667 de platforme și 3.374 de celule pozitive. Populația
  estimată este `377120.929603027188`. Sunt 546 de platforme cu populație
  atribuită și 121 fără populație de referință. Verificarea a găsit zero
  asocieri orfane, ID-uri duplicate sau noduri de rutare lipsă.
- Au trecut 278 de teste după H.4. Au fost 103 pentru schemă și migrare,
  72 pentru validarea GIS, 22 pentru import, 77 pentru contractul găzduit
  și patru pentru Flask.
- Backupul real s-a restaurat într-o instanță PostgreSQL 17.12 temporară,
  fără porturi publicate. Au fost verificate 17 tabele și 4.059 de rânduri,
  inclusiv amprentele GIS și privilegiile runtime. Suma de control a
  arhivei a coincis înainte și după restaurare, iar fixture-ul a fost eliminat.

Datele municipale sunt folosite academic, cu stocare privată găzduită
aprobată de proprietarul proiectului. Redistribuirea rămâne neconfirmată.
Simularea, telemetria, algoritmii, proiecția Firebase și integrarea
straturilor operaționale rămân sarcini ulterioare.
[Proveniența și limitele datelor GIS](../data/README.md)
