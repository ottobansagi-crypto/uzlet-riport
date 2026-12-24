# -*- coding: utf-8 -*-
"""Állandó szabályok a leltár-beküldések feldolgozásához. Ha Otto új szabályt mond
(új névváltozat, bezárt üzlet), itt kell átvezetni."""

# A forrásrendszer névváltozatai -> a riport kanonikus neve.
NEVEK = {
    '13N Erzsébet krt. 40.': 'Erzsébet krt. 30.',
    'Széll Kálmán Tér': 'Széll Kálmán',
    'PM PLÁZS': 'PLÁZS',
    'Kolarska SNP': 'Kolarska',
}

# Szövegcsere a megjegyzésekben és a tételnevekben: (regex, csere), kis-nagybetűtől függetlenül.
#   Otto, 2026. november: a "személyzeti víz" és a "mentes víz" (1,5l / 1,5 L / NA ...) helyett
#   egységesen "1,5l Naturaqua mentes". A "0,5 Mentes" / "Mentes 0,5l" más termék, marad.
SZOVEG = [
    (r'szem[eé]l\w*\s+v[ií]z', '1,5l Naturaqua mentes'),       # elgépelve is: "Személzyetí víz"
    (r'\b(?:NA\s+)?mentes\s+1[,.]5\s*l?\b(?:\s*v[ií]z)?', '1,5l Naturaqua mentes'),  # "Na Mentes 1,5l", "Mentes 1,5 l víz"
    # "mentes víz", elöl 1,5 / 1,5l / NA jelöléssel vagy anélkül; a "0,5 (l) Mentes víz" más termék, marad
    (r'(?<!0[,.]5\s)(?<!0[,.]5l\s)(?<!0[,.]5\sl\s)(?:(?:1[,.]5\s*l?|NA)\s*)?mentes víz', '1,5l Naturaqua mentes'),
    (r'\b1[,.]5\s*l?\s*(?:NA\s+)?mentes\b', '1,5l Naturaqua mentes'),      # "1,5 Mentes", "1,5l NA mentes"
    (r'\b1[,.]5\s*l\s+v[ií]z\b', '1,5l Naturaqua mentes'),               # "1,5l víz" (Otto, 2026. dec.: ez is az)
]


def szoveg_csere(o):
    """A SZOVEG cseréi egy szövegen, vagy rekurzívan egy dict/lista minden szövegén."""
    import re
    if isinstance(o, str):
        for minta, uj in SZOVEG:
            o = re.sub(minta, uj, o, flags=re.I)
        return o
    if isinstance(o, dict):
        return {k: szoveg_csere(v) for k, v in o.items()}
    if isinstance(o, list):
        return [szoveg_csere(v) for v in o]
    return o


# Bezárt / megszűnt üzletek -> az a hónap ('ÉÉÉÉ-HH'), amelytől már nem szerepelnek.
# A beküldésben még jöhetnek, de a check nem jelez miattuk, és hónapváltáskor kimaradnak.
#   PLÁZS, F1 Siófok: 2026 októberétől bezárt (Otto kérése).
#   BP PARK: 2026. október 4-én bezárt; az októberi hónapváltáskor még bent maradt, Otto kérésére
#            október közben kivettük (apply --kivesz), novembertől magától kimarad.
BEZART = {'Erzsébet krt 14': '2026-08', 'PLÁZS': '2026-10', 'F1 Siófok': '2026-10', 'BP PARK': '2026-11'}

# Üzletek, amelyek a beküldésben szerepelnek, de Otto szerint nem részei a riportnak (pl. még
# nem nyitott meg). Adattal érkezve is csendben kimaradnak. Ha egyszer be kell venni, innen kell
# törölni, és az új üzlet felvételéhez a szkriptet bővíteni (területvezető, franchise, TREND-sor).
#   Debrecen: Otto, 2026. november — "nem kell".
#   Truckok: Otto, 2026. december — nem kellenek.
NEM_RESZE = {'Debrecen', 'Truck 1', 'Truck 1 Kamion', 'Truck 2', 'Truck 3'}

# A riport hat kategóriája; ezek összege = "Összes eltérés". A pasta NEM számít bele.
KATEGORIAK = ['gomboc', 'ital', 'desseg', 'doboz', 'ajandek', 'snack']
TURES = 1   # Ft, kerekítés

# Magyar hónapnév -> (TREND2026 kulcs, oszlopfelirat, hónap száma, SK angol név)
HONAPOK = {
    'január': ('jan', 'Január', 1, 'January'),
    'február': ('feb', 'Február', 2, 'February'),
    'március': ('mar', 'Március', 3, 'March'),
    'április': ('apr', 'Április', 4, 'April'),
    'május': ('maj', 'Május', 5, 'May'),
    'június': ('jun', 'Június', 6, 'June'),
    'július': ('jul', 'Július', 7, 'July'),
    'augusztus': ('aug', 'Augusztus', 8, 'August'),
    'szeptember': ('sze', 'Szeptember', 9, 'September'),
    'október': ('okt', 'Október', 10, 'October'),
    'november': ('nov', 'November', 11, 'November'),
    'december': ('dec', 'December', 12, 'December'),
}

# A leltár % ellenőrzése: a selejt Ft-ból és %-ból kijön az az alap, amelyre a leltár % is vetül.
# Ennél nagyobb (százalékpont) eltérésnél rá kell kérdezni.
PCT_TURES = 0.3

# Gombóc-tételnevek, amelyek ugyanazt jelentik (a szöveges értékelésben egy mintaként kezelendők).
#   Otto, 2026. november: a "Szelet" ugyanaz, mint a 45-ös gombóc.
GOMBOC_AZONOS = {'Szelet': '45-ös gombóc'}

# Az SK lap angol nyelvű: a forrás magyar tételneveit le kell fordítani.
SK_TETELEK = {
    '45-ös gombóc': '45cm Bochnik',
    '32-es gombóc': '32cm Bochnik',
    '22-es gombóc': '22cm Bochnik',
}


def honap_adatai(honap):
    """'2026. október' -> (év, kulcs, felirat, szám, angol)"""
    ev, nev = honap.replace('.', ' ').split()[0], honap.split()[-1].lower()
    if nev not in HONAPOK:
        raise SystemExit(f'Ismeretlen hónapnév: {honap!r}')
    k, felirat, szam, angol = HONAPOK[nev]
    return int(ev), k, felirat, szam, angol


def honap_kulcs(honap):
    """'2026. október' -> '2026-10'"""
    ev, _, _, szam, _ = honap_adatai(honap)
    return f'{ev}-{szam:02d}'


def kovetkezo_kulcs(kulcs):
    """'2026-10' -> '2026-11', '2026-12' -> '2027-01'"""
    ev, ho = map(int, kulcs.split('-'))
    return f'{ev + ho // 12}-{ho % 12 + 1:02d}'


def ft(v):
    """Ezres tagolású forint-szám a jelentésekhez: -15197 -> '-15 197'."""
    return f'{int(round(v)):,}'.replace(',', ' ')
