---
name: termelo-ertekeles
description: Use when updating the termelő riport with a new month, or when Otto asks for the termelő havi szöveges értékelés (the "Sziasztok!" e-mail with gombóc, liszt and alapanyag eltérések). Covers where the V31 data lives, which columns to read, and how to generate the text.
---

# Termelő riport — havi frissítés és szöveges értékelés

A termelő riport három menüpontja (Havi gombóc gyártás, Élelmiszer eltérés, Nem élelmiszer
eltérés; az Élelmiszer eltérés fül korábbi neve Alapanyag eltérés volt) a
`termelo/termelo-data.json` fájlból él. Minden hónapban ezt kell bővíteni, utána
a szöveges értékelés egy futtatás.

## A szöveges értékelés

```
python3 .claude/skills/termelo-ertekeles/scripts/ertekeles.py [--honap 2026-10] [--nullak]
```

Két blokkot ír ki. Elöl a **kiküldhető levél** Otto formájában, mögötte a **TÉNYEK**
blokk. A levél nyers számai a riport adatából jönnek, a záró bekezdés viszont
szabályból készül — ha nem illik a hónapra, azt kell átírni, nem a számokat.

A levél formája (Otto korábbi leveleiből):
nyitó mondat a gombócról és a liszt-felhasználásról, mellé a kiszállítás szerinti
fogyás; `alapanyag eltérések:` lista mértékegységgel, **százalék és forint nélkül**;
az `Édességek:` és `Italok:` külön blokkban; a végén 1–3 mondat arról, mi tűnik ki.
Az ezreseket nem tagoljuk (39342, nem 39 342). A nullára kerekedő tételek
(pl. +0,02 kg) kimaradnak, mert zajt csinálnak — `--nullak` kapcsolóval behozhatók.

## Honnan jön az adat

**FONTOS: a V31 táblázatokba SOHA nem írunk, csak olvassuk.**

| mi | hol |
|---|---|
| gombóc, dagasztás, liszt | „Alapanyag fogyások" munkafüzet → `dagasztások száma` lap |
| alapanyag eltérés | „V31 2025" munkafüzet → `2026 10` típusú havi lap |

Ha a `dagasztások száma` lapon a hónap sora még üres, a számok a „Dagasztás" munkafüzet
`Dagasztás tábla ÉÉÉÉ hónap` lapjának aljáról jönnek: `dagasztás` sor (nagy, TK, 32-es, 32 TK,
22-es), `Total usage sima liszt`, `Total usage TK liszt`, `Total gombóc`. A napi „táblázat"
sorok összegének egyeznie kell az `Összesen` sorral; a „rendszer" sortól való eltérést jelezni kell.
A dagasztás a V31 zárása előtt is beolvasható: ilyenkor csak a `honapok` és a `meta` bővül.

A havi lap oszlopai (ellenőrizve 2026 szeptember/október):

| oszlop | tartalom |
|---|---|
| C | vételezés típus (Alapanyag / Édesség / Italok / Csomagolóanyag / Tisztítószerek / Irodaszerek / Egyeb anyag) |
| E, F, G | termék neve, mértékegység, bekerülési ár (100%) |
| J | nyitó leltár |
| U | elvárt záró |
| AG | tényleges záró |
| AV | hiány — **ez az eltérés** |
| BS | bevét |

Ebből: `fogyás = J + BS − U`. Az **eltérés a havi lap AV („hiány”) oszlopa** — ugyanezt mutatja
a mindentudó BX oszlopa (ellentétes előjellel) és ezt használja Otto a leveleiben. Általában
megegyezik `AG − U`-val, de ha hó közben korrigáltak (2026 novemberben pl. Sonka Cotto: AV −0,78,
AG − U −0,28), az AV a mérvadó. Előjel: **mínusz = hiány, plusz = többlet**.

Az AR („aktuáliseltérés”) az utolsó hó közbeni számolás óta keletkezett eltérés, az AS–AU
(MHH3–MHH1) a hó közbeni számolásoké; `AV = AR + AS + AT + AU`.
Az adat a 3. sortól indul. A teljes lapot egyben érdemes lekérni (`'2026 11'!A1:BS545`): a válasz
fájlba mentődik, és Pythonnal soronként feldolgozható, így a sorok nem csúszhatnak el. A `mindentudó` lap ugyanezeket a termékeket tartalmazza,
de eggyel lejjebb tolva (V31 havi lap 3. sora = mindentudó 4. sora).

## Nem élelmiszer fül (kiemelt eltérések) és fogyóeszköz

Minden terméksor kap egy `tipus` mezőt a havi lap C oszlopából (V31 vételezés típus). A
„Nem élelmiszer eltérés" fül (cím: „Nem élelmiszer – kiemelt eltérések”) csak az `alapanyag.nem_alapanyag.termekek` listában kijelölt tételeket mutatja,
`csoportok` sorrendben (Tisztítószerek, Egyeb anyag), minden hónapban ugyanazt a listát: Otto
2026. novemberi vezetői hiánylistájának tisztítószer és eszköz tételei (7 tisztítószer + Kv gép).
Édesség és ital IDE NEM KELL (Otto), azok az Élelmiszer eltérés fülön vannak.
Az Élelmiszer eltérés fül kiemelt tételei azok, amelyeknél a termékobjektum `kategoria` mezője ki
van töltve; új hónap beolvasásakor ezt az előző hónapból, név szerint kell átvinni. 2026 decemberétől
Otto kérésére kiemelt: Tre Marie (2 féle), Grisbi (pisztáciás, mangós) → Édességek; Bodza-Limonádé,
Red Bull Pisztácia, Red Bull Zero → Italok. A Red Bull Pisztácia novembertől szerepel a V31-ben.
Új tételt csak Otto kérésére veszünk fel, a V31 névvel pontosan egyezően.

Az `alapanyag.fogyoeszkoz.termekek` listában lévő tételek (Vákumzacskó, KV kapszula, KOBRA
mikroszálas törlőkendő, Deogen gépi mosogatószer) biztosan elfogynak, de a V31 nem könyveli
őket fogyásként. Ezek nem eltérésként, hanem külön kártyán, felhasználásként (−eltérés)
jelennek meg, az utolsó 3 hónappal. A listát Otto határozza meg: a mosogatószivacs,
gumikesztyű és hasonlók szándékosan nincsenek benne, mert ott a hiány is valódi lehet.

## Ellenőrzés új hónap beolvasásakor

A Sheets API formázott szöveget ad vissza, és egy elcsúszott sor csendben rossz
adatot csinál. Ezért:

1. **Láncolás:** az új hónap nyitója egyezzen az előző hónap zárójával. 2026
   októberben 517-ből 487 egyezett, a többi hónapeleji korrekció a V31-ben — ez
   normális, de 10% alatt kell maradnia.
2. **Ár-próba:** ahol van mennyiség és ár, a származtatott érték jöjjön ki.
3. **Blokk-minták:** több szétszórt sortartományt kérj le újra, és vesd össze a
   beolvasottal. Kézi sorszámolásra ne hagyatkozz — 2026 októberben két oszlopnál
   is elcsúszott, és csak így derült ki.

## Tesztek

```
python3 -m unittest discover -s .claude/skills/termelo-ertekeles/tests -v
```
