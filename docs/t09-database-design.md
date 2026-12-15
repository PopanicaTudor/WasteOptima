# T09 — Modelul fizic PostgreSQL

T09 a livrat schema privată `wasteoptima` cu 17 tabele pe PostgreSQL 17. PostgreSQL
este sursa de adevăr, iar Firebase RTDB va reflecta starea confirmată.
Coordonatele relaționale sunt WGS84 în ordinea longitudine, latitudine.
Grafurile direcționate GraphML și rasterele GeoTIFF rămân artefacte externe.
Recalcularea spațială folosește bibliotecile Python existente. Modelul nu
depinde de PostGIS. Pentru migrații și teste vezi [ghidul local](../database/README.md).

## Tabele, chei și relații

| Tabel | Cheie primară și relații |
|---|---|
| `schema_migration` | Versiune întreagă. Nume unic, hash SHA-256 și timp de aplicare. |
| `gis_dataset_version` | UUID de versiune. Etichetă și amprentă unice, versiune de manifest și metadate de proveniență și grilă. |
| `gis_artifact` | Versiune și rol. FK la versiune. Locator relativ, format, CRS opțional, octeți și SHA-256. |
| `collection_platform` | Versiune și ID sursă întreg. FK la versiune. Coordonate, noduri OSM `bigint`, indicator SCC și distanțe. |
| `population_cell` | Versiune și ID determinist `bigint`. Coordonatele de grilă sunt unice în versiune. FK la versiune și opțional la platforma de referință din aceeași versiune, cu distanță asociată. |
| `simulation_scenario` | UUID de scenariu. FK la versiune. Configurație JSONB editabilă, versionată. |
| `simulation_run` | UUID de rulare. FK la scenariu și versiunea lui. Strategie, seed, origine, ceas, orizont, interval, snapshot JSONB, amprente și versiuni. |
| `run_platform` | Rulare și UUID platformă. FK la rulare și versiunea ei. FK opțional la platforma de referință. Cheie logică unică în rulare. |
| `population_assignment` | Rulare și ID celulă. FK la rulare și versiune, la celula aceleiași versiuni și la o platformă activă a rulării. |
| `waste_fraction` | Cod text fix. Afișează denumirile în română. |
| `container` | Rulare și UUID. FK la platformă activă și fracție. O fracție o singură dată pe platformă. Stare inițială și curentă, capacitate și cursorul dispozitivului. |
| `vehicle` | Rulare și UUID. FK la rulare și fracție. Cheie logică unică, nod inițial, capacitate, încărcare inițială și curentă, poziție, stare și cursor. |
| `disposal_point` | Rulare și UUID. FK la rulare. Cheie logică unică, coordonate și nod de rutare. |
| `collection_request` | Rulare și UUID. FK la container și fracția lui. Tip, prioritate, stare și timpi simulați. |
| `route` | Rulare și UUID. FK la vehicul și fracția lui. Predecesor opțional în aceeași rulare și fracție. Geometrie, distanță, stare și timpi de plan. |
| `route_stop` | Rulare, traseu și număr pozitiv de ordine. FK la traseu și fracție. Exact o solicitare compatibilă sau un punct de descărcare din aceeași rulare. |
| `collection_operation` | Rulare și UUID. FK la oprirea exactă. Număr de încercare unic pe oprire, comenzi și confirmări unice în rulare, rezultat și timpi. |

```plantuml
@startuml
hide circle
skinparam linetype ortho
package wasteoptima {
  entity "schema_migration" as M {
    * version : integer <<PK>>
  }
  entity "gis_dataset_version" as G {
    * gis_dataset_id : uuid <<PK>>
  }
  entity "gis_artifact" as A {
    * gis_dataset_id : uuid <<PK, FK>>
    * artifact_kind : text <<PK>>
  }
  entity "collection_platform" as P {
    * gis_dataset_id : uuid <<PK, FK>>
    * source_platform_id : integer <<PK>>
  }
  entity "population_cell" as C {
    * gis_dataset_id : uuid <<PK, FK>>
    * population_cell_id : bigint <<PK>>
    --
    baseline_platform_id : integer <<FK>>
  }
  entity "simulation_scenario" as S {
    * scenario_id : uuid <<PK>>
    --
    gis_dataset_id : uuid <<FK>>
  }
  entity "simulation_run" as R {
    * run_id : uuid <<PK>>
    --
    scenario_id : uuid <<FK>>
    gis_dataset_id : uuid <<FK>>
  }
  entity "run_platform" as RP {
    * run_id : uuid <<PK, FK>>
    * run_platform_id : uuid <<PK>>
    --
    gis_dataset_id : uuid <<FK>>
    reference_platform_id : integer <<FK>>
    is_active : boolean
  }
  entity "population_assignment" as PA {
    * run_id : uuid <<PK, FK>>
    * population_cell_id : bigint <<PK, FK>>
    --
    gis_dataset_id : uuid <<FK>>
    run_platform_id : uuid <<FK>>
    platform_active : boolean <<FK>>
  }
  entity "waste_fraction" as F {
    * fraction_code : text <<PK>>
  }
  entity "container" as CT {
    * run_id : uuid <<PK, FK>>
    * container_id : uuid <<PK>>
    --
    run_platform_id : uuid <<FK>>
    platform_active : boolean <<FK>>
    fraction_code : text <<FK>>
  }
  entity "vehicle" as V {
    * run_id : uuid <<PK, FK>>
    * vehicle_id : uuid <<PK>>
    --
    fraction_code : text <<FK>>
  }
  entity "disposal_point" as D {
    * run_id : uuid <<PK, FK>>
    * disposal_point_id : uuid <<PK>>
  }
  entity "collection_request" as Q {
    * run_id : uuid <<PK, FK>>
    * request_id : uuid <<PK>>
    --
    container_id : uuid <<FK>>
    fraction_code : text <<FK>>
  }
  entity "route" as RT {
    * run_id : uuid <<PK, FK>>
    * route_id : uuid <<PK>>
    --
    vehicle_id : uuid <<FK>>
    fraction_code : text <<FK>>
    replaces_route_id : uuid <<FK>>
  }
  entity "route_stop" as ST {
    * run_id : uuid <<PK, FK>>
    * route_id : uuid <<PK, FK>>
    * stop_no : integer <<PK>>
    --
    fraction_code : text <<FK>>
    request_id : uuid <<FK>>
    disposal_point_id : uuid <<FK>>
  }
  entity "collection_operation" as O {
    * run_id : uuid <<PK, FK>>
    * operation_id : uuid <<PK>>
    --
    route_id : uuid <<FK>>
    stop_no : integer <<FK>>
  }
}
G ||--o{ A : versiune
G ||--o{ P : versiune
G ||--o{ C : versiune
P |o--o{ C : referință opțională în versiune
G ||--o{ S
S ||--o{ R : scenariu + versiune
R ||--o{ RP : rulare + versiune
P |o--o{ RP : referință opțională în versiune
R ||--o{ PA : rulare + versiune
C ||--o{ PA : celulă + versiune
RP ||--o{ PA : rulare + platformă activă
RP ||--o{ CT : rulare + platformă activă
F ||--o{ CT
R ||--o{ V
F ||--o{ V
R ||--o{ D
CT ||--o{ Q : rulare + container + fracție
V ||--o{ RT : rulare + vehicul + fracție
RT |o--o{ RT : predecesor în rulare și fracție
RT ||--o{ ST : rulare + traseu + fracție
Q |o--o{ ST : colectare în rulare și fracție
D |o--o{ ST : descărcare în rulare
ST ||--o{ O : rulare + traseu + ordine
note right of ST
  Exact o țintă
end note
@enduml
```

## Integritate și indecși

- FK-urile compuse izolează versiunile GIS, rulările și fracțiile. Referințele
  opționale folosesc intenționat `MATCH SIMPLE` cu domeniul obligatoriu și
  identificatorul opțional. Câmpurile de baseline și cursor admit NULL împreună.
  Pentru containere și alocări, `platform_active` este obligatoriu și trebuie
  să fie adevărat. FK-ul verifică aceeași valoare în platforma părinte.
- SQL validează hash-uri de 32 de octeți, obiecte JSONB, întregi și
  coordonate în limite, distanțe finite, estimări pozitive
  `numeric(20,12)`, timpi finiți și ordinea acestora. Geometria traseului
  este un `LineString` GeoJSON cu cel puțin două perechi numerice.
  Serviciul validează limitele coordonatelor, orientarea, ordinea lon/lat,
  convenția pentru același nod și apartenența la graful direcționat.
- Indecșii unici parțiali impun, separat, o solicitare activă pe container
  (`pending/assigned/in_progress`), un traseu `active` pe vehicul, o rezervare
  `planned/in_progress` pe solicitare, o încercare deschisă
  (`pending/sent/executing`) și o încercare `succeeded` pe oprire. Coada
  solicitărilor `pending` folosește prioritatea descrescătoare, apoi timpul
  și UUID-ul. Există indecși pentru alocări per platformă, istoricul rulărilor
  per scenariu, traseele per vehicul și operațiunile încheiate. Indecșii
  istorici suplimentari rămân pentru T20/T24, după verificarea interogărilor.
- Codurile utilizate în PostgreSQL și rezervate pentru MQTT, REST și Firebase
  sunt `PLASTIC_METAL` (Plastic și metal), `PAPER_CARDBOARD`
  (Hârtie și carton), `BIODEGRADABLE` (Biodegradabil) și `RESIDUAL` (Rezidual).
  Capacitatea, volumul și încărcarea sunt întregi `bigint` în mililitri,
  mișcarea este în milimetri. Gradul de umplere se calculează cu
  `100::numeric * volume_ml / capacity_ml` pentru a evita overflow-ul
  intermediar. Excesul generat se stochează separat.
- Timpii sunt `timestamptz`. Timpul simulat pornește de la originea fixată și
  este limitat de orizont. Ordinea cronologică a execuției se verifică în
  serviciu. Prioritatea este un `smallint` nenegativ, cu valoare mai mare
  servită prima. Seed-ul este un întreg semnat pe 64 de biți. Generatorul
  viitor trebuie să fixeze o codificare canonică, independentă de platforma
  de execuție.

## Inițializarea și izolarea rulărilor

Tranziții permise în serviciu:

- `draft → initialized → running`, apoi `running ↔ paused`.
- `running → completed` la orizontul simulat.
- `initialized/running/paused → stopped/failed`. Stările `completed`,
  `stopped` și `failed` sunt terminale.

Fiecare editare a ciornei blochează rândul părinte și incrementează
`draft_revision` în tranzacția editării, inclusiv la modificări ale
copiilor. Inițializarea capturează o revizie și un set coerent de intrări.
Calculele costisitoare se pot face în afara lockului de scriere.
Inițializarea recuperează lockul, verifică starea și aceeași revizie,
validează nodurile, toate cele patru fracții pe fiecare platformă activă,
flota și descărcarea, acoperirea tuturor celulelor pozitive și conservarea
populației. Persistă infrastructura, alocările, snapshotul, amprenta și
tranziția atomic. Alocarea se recalculează în EPSG:32635 la cea mai apropiată
platformă activă, cu departajare după cheia logică stabilă. Configurația,
infrastructura și valorile inițiale sunt fixe după sigilare. Un What-if
creează o rulare independentă. Cheia și FK-urile verifică validitatea și
unicitatea unei alocări, iar serviciul răspunde pentru completitudine,
istoricul tranzițiilor și imutabilitatea intrărilor sigilate.

Configurația de referință are 62 de platforme, 248 de containere, cinci
vehicule, prag de 80% și telemetrie la cinci secunde. Pentru demonstrația
inițială sunt suficiente 10–20 de platforme. Schema păstrează valorile
implicite pentru prag și interval. Efectivele, capacitățile, punctele de
descărcare și ratele rămân configurații ale viitoarelor rulări.

## Trasee, replanificare și operațiuni

Solicitările `fulfilled` și `cancelled` au timp de închidere între
momentul creării și ultima actualizare. Un traseu `planned` nu are timp
de activare, iar traseele `active` și `completed` îl cer. Traseele
`completed`, `superseded`, `cancelled` și `failed` au timp de închidere.
Anularea, înlocuirea sau eșecul înainte de activare sunt reprezentabile.

T19/T24 verifică eligibilitatea solicitării, disponibilitatea vehiculului,
capacitatea, fracția, starea traseului și ordinea opririlor sub lockuri în
ordine consecventă. Un nou traseu se leagă de un plan anterior deja
persistat și blocat, cu aceeași rulare și fracție. Legătura și țintele
publicate rămân imuabile. SQL respinge legătura la sine. Legăturile imuabile
către planuri deja existente împiedică ciclurile în calea de scriere
controlată. Vehiculul se poate schimba cu unul compatibil. Planurile,
opririle și operațiunile istorice se păstrează. Rezervările vechi se închid
înainte de înlocuire, după rezolvarea sau izolarea comenzilor în zbor.

O reîncercare de livrare refolosește `command_id`. O nouă încercare
operațională urmează unui eșec rezolvat și primește alt ID. Simulatorul trebuie
să păstreze rezultatul comenzii pentru repetări, inclusiv după restart.
Confirmarea și schimbările solicitării, opririi și stării dispozitivelor se
scriu atomic cu transferul. Succesul are volum nenegativ și timpi de start și
final valizi. Eșecul are cod și timp final și poate preceda începerea.
Încercările deschise nu au rezultat terminal. Eșecul sau anularea nu
transferă deșeuri. Volumul zero este reprezentabil pentru o vizită reușită
fără material, iar politica de vizitare va decide când se înregistrează
succes sau omitere. SQL validează forma rezultatului și unicitatea.
Serviciul răspunde de eligibilitate, aplicare unică și capacitatea transferului.
T19/T24 trebuie să decidă dacă replanifică numai la noduri sau țin și un
cursor autoritativ pe muchia direcționată. Geometria de afișare nu
identifică singură muchia.

## Telemetrie, Firebase și comparații

`draft_revision` detectează editările înainte de sigilare.
`simulation_run.state_version` versionază metadatele și ceasul rulării.
Secvența pozitivă și timpul simulat ale fiecărui dispozitiv au un cursor
independent. T18 va folosi revizii de proiecție per resursă, inclusiv
marcaje de ștergere, deoarece modificările backend pot fi independente de
secvența simulatorului. Proiecția RTDB a stării confirmate va include
`status`, `simulated_time`, `containers`, `vehicles`, `active_routes`,
`active_alerts` și `live_metrics` pe rulare.

T11/T12 vor valida identitatea din topic și payload, vor deduplica după
mesaj și separat după dispozitiv și secvență, și vor compara conținutul
duplicatelor. ACK AMQP urmează COMMIT. La restart, producătorul continuă
dintr-un checkpoint durabil sau începe o rulare izolată. Telemetria și
confirmarea partajează domeniul de ordonare per dispozitiv. Un mesaj
întârziat poate completa istoricul fără a regresa starea curentă.
Curățarea istoricului cere finalizarea indicatorilor și oprirea ingestiei
pentru rularea terminală sau un prag durabil de replay. T18 va publica
prin outbox atomic, cu reîncercări, revendicare și confirmare a versiunii
exacte, snapshot consistent și excluderea publisherilor vechi. Firebase
Auth și regulile RTDB rămân separate de granturile PostgreSQL.

Snapshotul rezolvat complet păstrează strategia, algoritmii, politicile,
inclusiv traseele și intervalele tradiționale. Amprenta comună canonizează
versiunea GIS, alocările, cheile logice, infrastructura, stările inițiale,
flota, descărcarea, originea simulată, tick-urile, orizontul, seed-ul,
parametrii generatorului și ipotezele comune de mișcare, serviciu și
eșec. Sunt excluse ID-urile generate, valorile exclusiv de prezentare și
diferențele de strategie aprobate explicit. Oferta de deșeuri depinde
de cheia logică și de tick, independent de colectare. Digestul acoperă
oferta ordonată înainte de limitarea la capacitate. T25 compară
amprentele, digesturile, definițiile indicatorilor și ferestrele
compatibile. Populația afectată se însumează o singură dată per platformă
cu cel puțin un container saturat pentru fiecare moment simulat.
Pragul de colectare și saturația fizică au semnificații distincte.

## Manifestul GIS v1 și importul de referință

Versiunile GIS sunt publicate atomic și rămân imuabile prin calea de import
controlată și prin accesul read-only al runtime-ului. Manifestul v1 fixează
rolurile, fișierele exacte, CRS-ul, ordinea axelor, proveniența și normalizarea.
Locatorii POSIX sunt relativi la repository, au valori fixe în inventarul v1
și sunt verificați și după rezolvarea legăturilor și joncțiunilor. Parser-ele
primesc aceiași octeți în memorie care au fost măsurați și verificați cu SHA-256.

Identitatea manifestului este SHA-256 al JSON-ului compact UTF-8 fără BOM,
cu chei sortate, fără spații între tokeni și cu lista de artefacte sortată după
rol. Câmpul `fingerprint` și newline-ul final din fișier sunt excluse din
calcul. Eticheta de versiune, locatorii relativi, artefactele opționale
declarate și metadatele declarate de proveniență participă la identitate.
Fișierele locale absolute, ora importului și alte metadate de prezentare sunt
în afara manifestului. Valorile JSON numerice sunt întregi, iar zecimalele
sunt șiruri. Opționalitatea se reprezintă prin lipsa rolului sau explicit prin
`null` în metadate. Fiecare artefact declarat conține format, CRS, axele,
rolul, locatorul, lungimea în octeți și SHA-256 complet. Se păstrează
numărătorile și amprentele rândurilor normalizate în manifest.

Identitatea unei celule
este `(gis_dataset_id, population_cell_id)`. Formula este
`1 + source_row * source_width + source_col`, cu dimensiuni pozitive,
indici zero-based în interiorul grilei sursă și aritmetică verificată
pentru `bigint`. Se fixează CRS-ul sursă, transformarea afină, dimensiunile,
regulile NoData și offsetul decupajului. GeoTIFF-ul decupat și metadatele
verificate permit verificarea consecvenței dintre artefactul decupat aprobat,
grila sursă fixată în manifest și punctele GeoJSON. Verificarea completitudinii
față de rasterul original necesită și acel fișier. Când este disponibil,
validatorul proiectează toate geometriile limitei în CRS-ul rasterului,
formează reuniunea și recalculează decuparea în memorie cu aceleași opțiuni
Rasterio ca preprocesarea. Folosește `crop=True`, `filled=False` și
`all_touched=False`, combină masca geometrică și NoData sursă și include numai
valori finite și nenegative. Verifică dimensiunea, alinierea și masca integrală,
inclusiv pixelii cu populație zero. Valorile valide trebuie să coincidă exact
după conversia în Float32. Transformarea afină admite o diferență absolută
de cel mult `1e-7` în unitățile CRS-ului.

Punctele trebuie să corespundă centrelor pixelilor pozitivi, prin reproiectare
cu axele în ordinea `always_xy`. Valoarea estimată citește tokenul zecimal original GeoJSON
direct ca `Decimal`, apoi îl cuantizează o singură dată la 12 poziții cu
`ROUND_HALF_EVEN`. Compararea cu rasterul și conservarea pe valorile
persistabile folosesc zecimale. Agregatele binare deja prezente în exportul
îmbogățit se reconciliază cu toleranță numerică. Amprentele rândurilor
normalizează populația ca șir cu 12 zecimale, iar coordonatele și distanțele
binary64 prin reprezentare hexazecimală exactă, cu zeroul semnat uniformizat.
Rândurile se ordonează după ID-urile de referință.

Geometria completă a fiecărei muchii GeoJSON se compară cu geometria WKT
din GraphML sau cu segmentul drept între nodurile muchiei, după convenția
exportului OSMnx. Comparația acceptă orientarea inversă și o toleranță de
`1e-8` grade pe vertex, de ordinul unui milimetru, pentru diferențele de
serializare. Distanțele la drum și la drum rutabil se recalculează separat
în EPSG:32635 cu câte un index spațial pentru segmentul cel mai apropiat.
Distanța la nodul de rutare se verifică în același sistem. Toleranța
absolută de `1e-6` m acoperă rotunjirea la export și reproiectare. Nu
există prag maxim de respingere pentru o distanță declarată corect.
`requirements-gis.txt` fixează `affine==3.0.1` pentru operatorii de
transformare folosiți pe Windows și în imaginea GIS.

În GraphML, atributul opțional `directed` se validează înainte de parsarea
cu NetworkX. În graful orientat sunt acceptate absența atributului, `true`
și `1`. Valorile `false` și `0` sunt respinse ca muchii neorientate,
iar celelalte valori sunt respinse ca literali nevalizi. Se elimină doar
spațiul, tabul și caracterele XML de linie de la extremități. Testele
acoperă valorile numerice, spațiile XML și tokenurile nevalide.

Importul verifică manifestul și conținutul înainte de conectare. Tranzacția
`READ COMMITTED` preia rolul proprietar, obține lockul partajat al migrărilor
și verifică registrul și contractul schemei pe aceeași sesiune. Obține apoi
lockul exclusiv de publicare GIS. Migrările folosesc lock exclusiv pe cheia de
migrare. Ordinea fixă permite validarea concurentă și serializează publicarea.
Inserările parametrizate în lot scriu versiunea, inventarul, platformele și
celulele. Se verifică în aceeași tranzacție relațiile baseline, populația și
amprentele rândurilor, apoi se face COMMIT. La eșec se face rollback integral.

Reimportul cu aceeași amprentă verifică metadatele de identitate, inventarul și
amprentele rândurilor citite din PostgreSQL, cu aceleași reguli de ordonare.
Totalurile și numărătorile sunt verificări suplimentare. Aceeași etichetă cu
alt conținut, lipsa unui artefact persistent și diferențele de conținut
persistent duc la refuz. Importul nu repară o versiune publicată și nu creează
scenarii, rulări, alocări de rulare sau infrastructură operațională. Validarea
T09 a confirmat importul și reimportul versiunii aprobate
`sector6-reference-2026-12` în fixture și în mediul găzduit. Recitirea
binară păstrează valorile `double precision` folosite la hash. Reimportul
a returnat același UUID cu `created=false`, iar restaurarea backupului real
a confirmat aceleași amprente, 667 de platforme, 3.374 de celule pozitive și
populația estimată `377120.929603027188`. Importul sintetic verifică și
refuzul unei moșteniri externe care implică schema aplicației, înaintea
publicării. [Comenzi și aprobare](../database/README.md#validare-și-import-gis)

Proprietarul proiectului a aprobat stocarea privată găzduită în scop academic.
Drepturile de redistribuire a datelor municipale rămân neconfirmate.
Platformele de referință nu dovedesc existența infrastructurii
operaționale, iar estimarea populației nu reprezintă un recensământ oficial.
Păstrează datele GIS în directoarele locale ignorate și menține atribuirea
OSM/ODbL și GHS-POP/Copernicus. Vezi [datele și licențele](../data/README.md).
