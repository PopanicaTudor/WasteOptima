# PostgreSQL — T09

Schema privată `wasteoptima` conține 17 tabele și patru fracții de deșeuri.
Pe Supabase PostgreSQL 17.12 au fost aplicate și verificate cele trei migrații
T09. Reaplicarea lor a fost idempotentă. Migrația T10 este validată în
fixture și rămâne de aplicat pe Supabase după aprobare.
Pentru chei, cicluri de viață și responsabilitățile serviciilor viitoare, vezi
[modelul fizic și contractele](../docs/t09-database-design.md).

## Rulare în Windows PowerShell

Din rădăcina repository-ului, cu Docker Desktop pornit și imaginea backend deja
construită:

```powershell
docker pull postgres:17
& .\database\test-postgres.ps1 -Action status
& .\database\test-postgres.ps1 -Action migrate
& .\database\test-postgres.ps1
```

Pentru o altă etichetă a imaginii backend, folosește parametrul
`-BackendImage`. Pentru o selecție de teste, folosește de exemplu
`-PytestArguments @('-k', 'concurrent')`. Imaginea backend oferă versiunile
psycopg și pytest din `backend/requirements.txt`.

Fiecare comandă pornește o instanță PostgreSQL 17 nouă, execută acțiunea într-un
container Python și elimină resursele proprii în blocul `finally`. Comenzile
Python din acel container sunt `python -B -m database.migrate status` și
`python -B -m database.migrate migrate`. `status` folosește o tranzacție
read-only și afișează migrațiile aplicate și în așteptare. Comenzile PowerShell
`status` și `migrate` pornesc baze distincte. Suita de teste verifică
aplicarea repetată și starea intermediară în aceeași instanță.

## Izolarea bazei de test

Containerul PostgreSQL folosește stocare temporară tmpfs, o rețea Docker internă
dedicată și niciun port publicat. Scriptul generează numele bazei, parolele și
un nonce unic. Montează `database/` read-only în containerul Python. Testele
REST primesc și codul `backend/` read-only. Bootstrapul rolurilor și instalarea nonce-ului au loc
prin `docker exec` cu un socket local în containerul PostgreSQL înregistrat.

Conexiunile fixture-ului acceptă exclusiv parametrii generați de script. Înainte
de a permite scrieri, verifică destinația TCP efectivă, baza, rolurile de
sesiune, versiunea majoră PostgreSQL și nonce-ul într-o tranzacție read-only
pe aceeași conexiune. Lipsa datelor, configurările libpq ambientale și
`DATABASE_URL` duc la refuz. Suitele automate folosesc date sintetice. Un
import GIS aprobat sau o restaurare autorizată poate folosi artefactele reale
în aceeași izolare. Fixture-ul pornește separat de Compose și de `.env`.

## Migrații și verificare

| Ordine | Fișier | Responsabilitate |
|---|---|---|
| 1 | `0001_gis_reference.sql` | Versiuni GIS, metadate de artefacte, platforme și celule |
| 2 | `0002_simulation_core.sql` | Scenarii, rulări, infrastructură, alocări și nomenclator |
| 3 | `0003_collection_operations.sql` | Solicitări, trasee, opriri și încercări |
| 4 | `0004_rest_api_reads.sql` | Acces de citire pentru API la rulări, platformele rulărilor, containere, vehicule și trasee |
| 5 | `0005_telemetry_persistence.sql` | Istoric de telemetrie și granturi pentru inițializare și actualizarea stării |
| 6 | `0006_route_planning.sql` | Citirea solicitărilor și opririlor și granturi pe coloanele necesare planificării |

Runnerul presupune o schemă deja creată prin bootstrap. Verifică rolul de
sesiune, trece explicit la proprietar, fixează `search_path` la
`pg_catalog, pg_temp` și obține un lock consultativ de tranzacție înaintea
inspecției. Nivelul `READ COMMITTED` permite unui al doilea migrator să
vadă starea confirmată după eliberarea lockului. La prima rulare se creează
registrul `schema_migration` în aceeași tranzacție cu DDL-ul. Registrul
păstrează versiunea, numele, SHA-256 al octeților și data aplicării. Un eșec
produce rollback pentru întregul lot.

Migrațiile numerotate consecutiv sunt UTF-8 fără BOM și LF. Regulile Git
păstrează LF inclusiv pe Windows. Fișierele SQL aprobate sunt executate
integral. Runnerul admite doar formele SQL folosite de aceste migrații și
refuză comenzi de client, control de tranzacție sau DDL nontranzacțional.
Fișierele deja aplicate rămân fixe. O schimbare ulterioară se introduce
printr-o migrație nouă și un contract de catalog nou, după review.

`catalog_pg17.json` păstrează amprentele așteptate pentru bootstrap și fiecare
prefix de migrații. Au fost obținute o singură dată dintr-o instanță de
referință nouă, aplicând secvențial DDL-ul de referință. Verificatorul compară
structura registrului înainte de citirea istoricului, apoi verifică exact
prefixul și catalogul. Amprentele acoperă definițiile canonice ale coloanelor,
valorile implicite, cheile, constrângerile validate, indecșii și predicatele,
obiectele din schemă, proprietarii și accesul relevant. Diferențele sunt
raportate pe obiect sau grup. Contractul este specific PostgreSQL 17 și
bootstrapului local. Pentru o versiune nouă, compară definițiile din
catalog după aplicarea SQL-ului pe o instanță de referință izolată și
revizuiește amprentele înainte de distribuire. O bază verificată nu este
folosită pentru a recalcula contractul. Runnerul refuză driftul și istoricul
incompatibil fără reparații automate. Verificarea de catalog acoperă schema,
iar conținutul verificat acum în plus față de registru este nomenclatorul.

Verificatorul consultă separat `pg_catalog.pg_inherits` și refuză orice
relație de moștenire sau partiționare cu un părinte ori un copil în
`wasteoptima`, inclusiv între scheme. Aceeași verificare se execută pentru
`status`, migrare și import, în tranzacția protejată de lockul de migrare.
Testele dovedesc refuzul în ambele direcții cu registrul de migrații
neschimbat, inclusiv pentru un copil extern vizibil într-o citire obișnuită
a tabelei părinte. Relațiile aflate integral în afara schemei sunt permise.
Contractul de amprente al catalogului rămâne același.

## Roluri și utilizare găzduită

Pentru administrare, pornirea Flask și recuperare, vezi
[procedura de operare](../docs/t09-hosted-deployment.md).
Repetiția folosește aceeași izolare locală, TLS verificat și un administrator
non-superuser. Din rădăcina proiectului, după buildul imaginii GIS:

```powershell
& .\database\test-postgres.ps1 -Action hosted-test
```

| Rol | Acces |
|---|---|
| `postgres` | Administratorul bazei găzduite, folosit pentru bootstrap și activarea rolurilor. Fixture-ul găzduit folosește un administrator de test separat. |
| `wasteoptima_owner` | `NOLOGIN`, proprietar al schemei, obiectelor și registrului |
| `wasteoptima_migrator` | Login dedicat cu `SET ROLE`, fără moștenire sau drept de administrare a rolului proprietar |
| `wasteoptima_app` | Login comun Flask și worker, cu citire explicită și, după 0005, granturi limitate pentru inițializare și telemetrie |

Rolul de creare are implicit `EXECUTE` revocat pentru `PUBLIC` pe funcțiile
viitoare. Flask folosește `wasteoptima_app` prin Session pooler cu
`sslmode=verify-full`. Contractul păstrează granturile celor cinci tabele
de referință și adaugă în T10 doar citirea tabelelor `simulation_run`,
`run_platform`, `container`, `vehicle` și `route`. Migrarea, registrul și
publicarea rămân operațiuni ale migratorului. Contractul găzduit verifică separat
apartenențele și privilegiile mediului, inclusiv drepturile implicite
`PUBLIC` din baza găzduită. Data API este dezactivat, iar schema este
exclusă din publicațiile Realtime.

Migrația 0005 acordă `SELECT` pe `telemetry` pentru verificarea
redelivrărilor. Acordă `INSERT` pe scenarii, rulări, platformele rulării,
containere, vehicule și istoric. Actualizările sunt acordate doar pe
coloanele de stare și de ceas din rulări, containere și vehicule.
Istoricul este unic după UUID-ul mesajului și după combinația rulare,
tip de entitate, ID entitate și secvență. Noul contract de catalog se
aplică de la prefixul 5, iar contractele istorice rămân valabile.

Migrația 0006 adaugă citirea tabelelor `collection_request` și
`route_stop`. Pentru scriere acordă doar coloanele necesare inserării
solicitărilor, traseelor și opririlor, precum și actualizarea stării și
timpului solicitării. Contractul găzduit verifică aceste coloane separat.

## Validare și import GIS

Din rădăcina repository-ului, folosește imaginea separată GIS pentru testele
sintetice. Dependențele se instalează la build, înainte de crearea rețelei
interne. Imaginea Flask rămâne separată.

```powershell
docker build -f database/Dockerfile.gis-tests -t wasteoptima-gis-tests:t09 .
& .\database\test-postgres.ps1 -Action gis-test
& .\database\test-postgres.ps1
```

`gis-test` rulează teste de validare și import cu date generate în fixture.
Acțiunea implicită rulează testele de schemă, migrare și API REST fără
dependențe GIS. Parametrul
`-PostgresImage` selectează explicit o imagine PostgreSQL 17, inclusiv după
digest. Launcherul afișează ID-ul imaginii și versiunea serverului. Dacă
verificarea de catalog eșuează, investighează diferențele. Contractul de catalog
nu se actualizează automat. Curățarea încearcă eliminarea tuturor resurselor
înregistrate și păstrează eroarea inițială dacă apare și o eroare de curățare.

### Candidat și aprobare

Cu mediul local creat conform `requirements-gis.txt`, scrie manifestul într-un
director privat din afara repository-ului:

```powershell
$candidate = Join-Path ([System.IO.Path]::GetTempPath()) 'WasteOptima-T09-candidate.json'
& .\.venv\Scripts\python.exe -B -m scripts.validate_gis_dataset candidate --label sector6-reference --output $candidate
```

Varianta implicită include fișierele opționale existente. Pentru un candidat fără
originale, furnizează `--required-only --grid-file <metadate-grilă-verificată.json>`.
`--provenance-file` acceptă un obiect JSON cu proveniența documentată a surselor și
preprocesării. Înregistrează incertitudinile ca `null`. Inventarul v1 este descris
în [catalogul GIS](../data/README.md#inventarul-manifestului-t09).

Verifică proveniența, inventarul, drepturile de utilizare și amprenta candidatului.
Numai după aprobarea explicită pentru testul local, preia amprenta aprobată din
decizia de review și furnizeaz-o separat. Verificarea este read-only. Comanda
`gis-import` migrează o instanță temporară, importă versiunea verificată, verifică
reimportul în aceeași instanță și elimină fixture-ul.

```powershell
$approvedFingerprint = '<SHA-256 aprobat explicit pentru testul local>'
& .\.venv\Scripts\python.exe -B -m scripts.validate_gis_dataset verify --manifest $candidate --fingerprint $approvedFingerprint
& .\database\test-postgres.ps1 -Action gis-import -ApprovedManifest $candidate -ApprovedFingerprint $approvedFingerprint
```

Containerul GIS primește codul și numai artefactele individuale enumerate
în manifest, toate read-only. Opțiunea `-GisRoot` permite localizarea unei
copii autorizate sau sintetice cu aceeași structură de fișiere. Testele
documentează publicarea atomică, corupția detectată la reimport și două
importuri concurente. Această cale rămâne limitată la fixture. Aprobarea
pentru testul local nu autorizează publicarea găzduită.
