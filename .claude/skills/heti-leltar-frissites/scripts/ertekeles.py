# -*- coding: utf-8 -*-
"""A havi szöveges értékelés tényei a riport jelenlegi állapotából (data.json + TREND2026).

    python3 ertekeles.py [--root <repó>]

Nem szöveget ír, hanem kigyűjti, amire a szöveg épül: a hónap helye az évben, a 20 ezer feletti
hiánnyal záró üzletek száma havonta, a fő hiány-kategória, a tartósan hiányos üzletek alakulása,
az előjelet váltók, a több üzletben ismétlődő minták (gombóc-méretek, víz, papíráru, pasta),
valamint a kiemelhető egyedi tételek (pl. egy üzlet pasta- vagy édességhiánya, lopás a megjegyzésben).
A szöveget ezekből kell megírni, nem becslésből."""
import sys
sys.dont_write_bytecode = True   # ne keletkezzen __pycache__ a repóban
import argparse, io, json, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from szabalyok import GOMBOC_AZONOS, HONAPOK, KATEGORIAK, ft, szoveg_csere

KUSZOB = -20000
NAGY_GOMBOC_DB = 3      # gombóc: e fölött számít nagy eltérésnek (db)
SZELET_PER_GOMBOC = 8   # 1 db 45-ös gombóc = 8 szelet
KIEMEL = 10000          # a kiemelhető tételek küszöbe (Ft, mindkét irányban)
KAT_NEV = {'gomboc': 'gombóc', 'ital': 'ital', 'desseg': 'édesség', 'doboz': 'papíráru',
           'ajandek': 'ajándéktárgy', 'snack': 'snack', 'pasta': 'pasta'}
KULCS_NEV = {v[0]: k for k, v in HONAPOK.items()}          # 'okt' -> 'október'


def honapnev(honap):
    return honap.split()[-1].lower()                         # '2026. október' -> 'október'


def trend_sorok(html):
    b = html[html.index('const TREND2026 = ['):]
    b = b[:b.index('];')]
    sorok = {}
    for m in re.finditer(r'\{nev:"([^"]+)"([^}]*)\}', b):
        sorok[m.group(1)] = {k: (None if v == 'null' else int(v))
                            for k, v in re.findall(r'(\w+):(-?\d+|null)', m.group(2)) if k in KULCS_NEV}
    return sorok


def trend_evek(html, akt_ev):
    """Üzletenként {(év, 'okt'): összeg}, a folyó évből és a TREND_ARCHIV éveiből."""
    evek = {akt_ev: trend_sorok(html)}
    archiv = re.search(r'const TREND_ARCHIV = (\{.*?\});', html, re.S)
    for ev, a in (json.loads(archiv.group(1)) if archiv else {}).items():
        evek[int(ev)] = {s['nev']: {k: s[k] for k in a['kulcsok'] if k in s} for s in a['sorok']}
    ki = {}
    for ev, sorok in evek.items():
        for nev, r in sorok.items():
            ki.setdefault(nev, {}).update({(ev, k): v for k, v in r.items()})
    return ki


def viz_iranya(u):
    """'többlet' / 'hiány' / None: merre tér el az 1,5l Naturaqua az ital-megjegyzés szerint. Ha a
    megjegyzés kiírja ("többlet: ... , hiány: ..."), az számít; különben az ital-összeg előjele."""
    megj = szoveg_csere((u.get('megjegyzesek') or {}).get('ital', ''))
    m = re.search(r'naturaqua', megj, re.I)
    if not m or not u.get('ital'):
        return None
    elotte = re.findall(r'(többlet|hiány)\s*:', megj[:m.start()], re.I)
    utana = re.match(r'[^,;.]*?(többlet|hiány)(?!\s*:)', megj[m.end():], re.I)
    if elotte or utana:
        return (elotte[-1] if elotte else utana.group(1)).lower()
    return 'többlet' if u['ital'] > 0 else 'hiány'


def elojel(v):
    return ('+' if v > 0 else '') + ft(v)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', default='.')
    a = ap.parse_args()
    with io.open(os.path.join(a.root, 'data.json'), encoding='utf-8') as f:
        d = json.load(f)
    with io.open(os.path.join(a.root, 'uzlet-riport.html'), encoding='utf-8') as f:
        html = f.read()

    akt_nev = honapnev(d['meta']['honap'])
    akt_ev = int(re.search(r'const TREND_EV = (\d{4});', html).group(1))
    reszido = bool(d['meta'].get('reszido'))
    us = d['uzletek']
    aktiv = [u['nev'] for u in us]
    # Hónapkulcs: (év, 'okt'). Januárban a korábbi év hónapjai is kellenek az összehasonlításhoz.
    sorok = trend_evek(html, akt_ev)
    rend = [v[0] for v in HONAPOK.values()]
    kulcsok = sorted({k for r in sorok.values() for k in r}, key=lambda k: (k[0], rend.index(k[1])))
    akt_kulcs = (akt_ev, HONAPOK[akt_nev][0])
    kulcsok = kulcsok[:kulcsok.index(akt_kulcs) + 1][-12:]              # legfeljebb 12 hónap, a folyóval együtt
    lezart = [k for k in kulcsok if not (reszido and k == akt_kulcs)]
    elozo_kulcs = kulcsok[-2] if len(kulcsok) > 1 else None
    tobb_ev = len({k[0] for k in kulcsok}) > 1
    hnev = lambda k: (f'{k[0]}. ' if tobb_ev else '') + KULCS_NEV[k[1]]

    print(f"Hónap: {d['meta']['honap']}{' (részeredmény)' if reszido else ''}")

    # 1. A hónap helye az évben (januártól az előző hónapokkal együtt)
    havi = {k: sum((r.get(k) or 0) for r in sorok.values()) for k in kulcsok}
    print('Hálózat havonta: ' + ', '.join(f'{hnev(k)} {elojel(havi[k])}' for k in kulcsok))
    if lezart:
        legjobb = max(lezart, key=lambda k: havi[k])
        legrosszabb = min(lezart, key=lambda k: havi[k])
        print(('Az utóbbi hónapok legjobbja: ' if tobb_ev else 'Az év legjobb hónapja eddig: ')
              + f'{hnev(legjobb)}; a legrosszabb: {hnev(legrosszabb)}.')

    # 2. 20 ezer feletti hiánnyal záró üzletek és levonások havonta
    honapok = d['elozo_honapok'] + [{'meta': d['meta'], 'uzletek': us, 'levonasok': d['levonasok']}]
    print('20 ezer feletti hiány (üzletszám): ' + ', '.join(
        f"{honapnev(h['meta']['honap'])} {sum(u['osszes'] <= KUSZOB for u in h['uzletek'])}" for h in honapok))
    print('Levonás összesen: ' + ', '.join(
        f"{honapnev(h['meta']['honap'])} {ft(sum(l['levon'] for l in h.get('levonasok', [])))}" for h in honapok))

    # 3. Kategóriák a hónapban
    kat = {k: sum(u.get(k) or 0 for u in us) for k in KATEGORIAK}
    fo = min(kat, key=kat.get)
    print('Kategóriák: ' + ', '.join(f'{KAT_NEV[k]} {elojel(v)}' for k, v in kat.items())
          + (f'; fő hiány: {KAT_NEV[fo]}' if kat[fo] < 0 else '; nincs hiányos kategória')
          + f"; pasta {elojel(sum(u.get('pasta') or 0 for u in us))} (tájékoztató).")

    # 4. Tartósan hiányos üzletek: az előző hónapok többségében (több mint felében) 20 ezer feletti hiány
    javult, maradt = [], []
    for n in aktiv:
        r = sorok.get(n, {})
        elotte = [r[k] for k in lezart if k != akt_kulcs and r.get(k) is not None]
        if len(elotte) < 4 or sum(v <= KUSZOB for v in elotte) <= 0.5 * len(elotte) or r.get(akt_kulcs) is None:
            continue
        cimke = f'{n} ({sum(v <= KUSZOB for v in elotte)}/{len(elotte)} hónap)'
        (maradt if r[akt_kulcs] <= KUSZOB else javult).append(cimke)
    print('Javult (eddig tartósan hiányos, most 20 ezer alatt): ' + (', '.join(javult) or '—'))
    print('Tartósan hiányos maradt: ' + (', '.join(maradt) or '—'))

    # 5. Előjelet váltott az előző hónaphoz képest (legalább 20 ezres mozgással)
    if elozo_kulcs:
        valto = []
        for n in aktiv:
            r = sorok.get(n, {})
            e, m = r.get(elozo_kulcs), r.get(akt_kulcs)
            if e is not None and m is not None and (e > 0) != (m > 0) and abs(m - e) >= 20000:
                valto.append((abs(m - e), f'{n} ({elojel(e)} -> {elojel(m)})'))
        print(f'Előjelet váltott ({KULCS_NEV[elozo_kulcs[1]]} -> {akt_nev}): '
              + (', '.join(s for _, s in sorted(valto, reverse=True)) or '—'))

    # 6. Gombóc darabszámban (Otto, 2026. december): nagy eltérés 3 gombóc felett; az 1–3 db és a pár
    #    szelet nem számottevő, külön nem kell említeni. A szelet a 45-ös gombóc nyolcada. A darabszámnak
    #    nincs előjele, az irányt a gombóc-kategória forintja adja.
    nagy = {'hiány': [], 'többlet': []}
    for u in us:
        if not u.get('gomboc'):
            continue
        for t in (u.get('reszletek') or {}).get('gomboc', []):
            db = (t.get('mennyiseg') or 0) / (SZELET_PER_GOMBOC if t['termek'] == 'Szelet' else 1)
            if db > NAGY_GOMBOC_DB:
                termek = GOMBOC_AZONOS.get(t['termek'], t['termek']).replace(' gombóc', '')
                irany = 'hiány' if u['gomboc'] < 0 else 'többlet'
                nagy[irany].append((-db, f"{u['nev']} ({f'{db:g}'.replace('.', ',')} db {termek})"))
    print(f'Nagyobb gombóc-eltérés ({NAGY_GOMBOC_DB} db felett; az ennél kisebb és a pár szelet nem számottevő) — '
          + '; '.join(f"{k}: {', '.join(s for _, s in sorted(v)) or '—'}" for k, v in nagy.items()))

    # 7. Megjegyzésekből kiolvasható minták
    viz_t = [u['nev'] for u in sorted(us, key=lambda u: -(u.get('ital') or 0)) if viz_iranya(u) == 'többlet']
    viz_h = [u['nev'] for u in sorted(us, key=lambda u: u.get('ital') or 0) if viz_iranya(u) == 'hiány']
    if viz_t or viz_h:
        print(f"Mentes víz (1,5l Naturaqua) a megjegyzésekben — többlet: {', '.join(viz_t) or '—'}; hiány: {', '.join(viz_h) or '—'}")
    papir = [u['nev'] for u in sorted(us, key=lambda u: u.get('doboz') or 0)
             if (u.get('doboz') or 0) < 0 and re.search(r'doboz|zacsk', (u.get('megjegyzesek') or {}).get('doboz', ''), re.I)]
    if papir:
        print(f"Papíráru-hiány tételesen (doboz, zacskó): {', '.join(papir)}")
    pasta_h = [u['nev'] for u in sorted(us, key=lambda u: u.get('pasta') or 0) if (u.get('pasta') or 0) <= KUSZOB]
    pasta_t = [u['nev'] for u in sorted(us, key=lambda u: -(u.get('pasta') or 0)) if (u.get('pasta') or 0) >= -KUSZOB]
    if pasta_h or pasta_t:
        print(f"Pasta (tájékoztató, 20 ezer felett) — hiány: {', '.join(pasta_h) or '—'}; többlet: {', '.join(pasta_t) or '—'}")

    # 8. Kiemelhető tételek: a gombócon kívüli kategóriák nagy (10 ezer feletti) üzleti tételei a
    #    megjegyzéssel, és hogy a legnagyobb tétel a hálózati összeg mekkora része (pl. "egy üzletből jön").
    print('Kiemelhető tételek (10 ezer felett; a % a legnagyobb tétel része a hálózati összegből):')
    for k in [k for k in KATEGORIAK if k != 'gomboc'] + ['pasta']:
        nagy = sorted((u for u in us if abs(u.get(k) or 0) >= KIEMEL), key=lambda u: -abs(u[k]))
        if not nagy:
            continue
        osszeg = sum(u.get(k) or 0 for u in us)
        tetelek = []
        for i, u in enumerate(nagy):
            megj = (u.get('megjegyzesek') or {}).get(k, '')
            t = f"{u['nev']} {elojel(u[k])}" + (f' „{megj}”' if megj else '')
            if i == 0 and osszeg and (u[k] > 0) == (osszeg > 0) and abs(osszeg) >= KIEMEL:
                t += f' — a hálózati összeg {round(100 * u[k] / osszeg)}%-a'
            tetelek.append(t)
        print(f"  {KAT_NEV.get(k, k)} (hálózat {elojel(osszeg)}): " + '; '.join(tetelek))
    lopas = [f"{u['nev']} ({KAT_NEV.get(k, k)})" for u in us for k, m in (u.get('megjegyzesek') or {}).items()
             if re.search(r'lop', m, re.I)]
    if lopas:
        print('Lopás a megjegyzésekben: ' + ', '.join(lopas))


if __name__ == '__main__':
    main()
