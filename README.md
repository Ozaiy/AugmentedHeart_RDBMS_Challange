## Databaseontwerp

**`Medicatie`**
Medicatie tabel om alle medicaties één keer te hoeven noteren. Dit is om de data te normaliseren.

**`Patient`**
Patienten ook in hun eigen tabel om elke patient één keer te noteren en normaliseren. Als je patient en medicatie met dosering in de patienten tabel zet zul je meerdere keren dezelfde patient met andere medicatie + dosering en periode moeten noteren. Dit is inefficient.

**`Arts`**
Bevat een `ManyToManyField` naar `Patient` (via `patienten`). Want en Arts kan meerdere patienten hebben en een Patient kan meerdere Artsen hebben. Dit produceert een tabel in de database genaamd arts_patient die de twee linkt. 

**`Werkdag`**
Een aparte tabel met één rij per werkdag per arts (maandag t/m zondag als integer 0–6).
- Een arts kan werken op verschillende dagen van de week
- je direct op werkdagen kunt filteren met `values_list`, 
- Arts kan niet 2x op dezelfde dag werken door `UniqueConstraint`

**`Recept`**
Koppelt patient, medicatie en arts aan een periode + dosering. `eind_datum` is nullable om lopende recepten te ondersteunen. Voor de overlapvalidatie gebruik ik `clean()`, aangeroepen vanuit `save()`, zodat de contraint altijd gehandhaafd wordt ongeacht de aanroepende code. Dit komt door de manier waarop de `save()` functie wordt aangeroepen. Dit zorgt ervoor dat de `clean()` methode altijd wordt aangeroepen ook bij aanroepingen in code.

De overlaplogica werkt als volgt: twee periodes overlappen *niet* als de nieuwe einddatum vóór de bestaande startdatum ligt, of de bestaande einddatum vóór de nieuwe startdatum. Alles daarbuiten is een overlap. Een `None` einddatum wordt behandeld als oneindig, waardoor twee open-ended recepten voor dezelfde patient+medicatie altijd een conflict opleveren.

**`Afspraak`**
Koppelt patient en arts aan een datum, optioneel aan een recept. `recept` is nullable zodat handmatig geplande afspraken ook mogelijk blijven. Twee beperkingen worden gehandhaafd:
1. `UniqueConstraint` op `(arts, datum)` — één afspraak per arts per dag, afgedwongen op databaseniveau.
2. `clean()` controleert of de datum op een werkdag van de arts valt.

---

### Automatisch inplannen van de controleafspraak

Bij het aanmaken van een recept moet vier weken later automatisch een controleafspraak worden ingepland. Dit is geïmplementeerd als een Django `post_save` signaal op `Recept` (alleen bij `created=True`).

Het signaal:
1. berekent `startdatum + 28 dagen` als kandidaatdatum,
2. loopt dag voor dag vooruit totdat het een werkdag van de arts vindt waarop de arts nog geen afspraak heeft,
3. maakt de `Afspraak` aan op die datum.

Gebruik van een signaal in plaats van `save()` override houdt de `Recept`-logica en de planningslogica gescheiden en maakt de planningslogica onafhankelijk testbaar.

---

### Waar zitten de beperkingen?

| Eis | Mechanisme |
|---|---|
| Geen overlappende recepten (zelfde patient + medicatie) | `clean()` in `Recept`, aangeroepen via `save()` |
| Afspraak op werkdag van de arts | `clean()` in `Afspraak` |
| Max. 1 afspraak per arts per dag | `UniqueConstraint('arts', 'datum')` op databaseniveau |
| Unieke werkdag per arts | `UniqueConstraint('arts', 'dag_van_de_week')` op databaseniveau |
| Automatisch afspraak na 4 weken | `post_save` signaal op `Recept` |

Beperkingen die de data-integriteit raken (uniekheid) zitten op databaseniveau. Beperkingen die domeinlogica vereisen (overlappende periodes, werkdagcheck) zitten in `clean()` zodat de foutmelding begrijpelijk is.

---

### Tests

De tests voor constraints zijn verdeeld in vier klassen, elk gericht op één aspect:

- **`ReceptOverlapTests`** — dekt alle rangevallen: gedeeltelijke overlap, volledige insluiting, open-ended recepten, en controleert dat andere patiënten/medicaties geen conflict geven.
- **`WerkdagUniqueTests`** — verifieert de DB-constraint op databaseniveau via `IntegrityError`.
- **`AfspraakWerkdagTests`** — controleert afwijzing op niet-werkdagen en acceptatie op werkdagen.
- **`AfspraakUniekeDagTests`** — controleert dat een tweede afspraak op dezelfde dag geweigerd wordt, maar twee verschillende artsen wél mogen.
- **`SignaalAfspraakTests`** — test het volledige signaalgedrag: automatische aanmaak, correcte datum (≥ 4 weken), koppeling aan recept/patient, geen dubbele afspraak bij update, overslaan bij volle dag.

database relaties zijn ook getest.