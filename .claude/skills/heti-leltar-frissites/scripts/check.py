# -*- coding: utf-8 -*-
"""A feldolgozott beküldés ellenőrzése a riport jelenlegi állapotához képest.

    python3 check.py <parsed.json> [--root <repó>] [--honapvaltas | --javitas | --javit]

--javitas: ugyanarra a napra küldött javított tábla. Ilyenkor a legtöbb üzlet szándékosan
változatlan, ezért "nem frissült" jelzés helyett a változott üzleteket sorolja fel.
--javit: csak néhány üzlet (akár csak néhány sora) jött. A hiányzó sorokat a riport mostani
adatából egészíti ki, és csak a küldött üzleteket ellenőrzi.

Kimenet soronként:  HIBA (beépítés előtt Ottótól javítás kell) / FIGYELEM (rá kell kérdezni)
/ INFO (érdemes megemlíteni). Kilépési kód: 2 ha van HIBA, 1 ha csak FIGYELEM, különben 0."""
import sys
sys.dont_write_bytecode = True   # ne keletkezzen __pycache__ a repóban
import argparse, io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from szabalyok import BEZART, KATEGORIAK, NEM_RESZE, PCT_TURES, TURES, ft, honap_kulcs, kovetkezo_kulcs, szoveg_csere

KAT_NEVEK = [('gomboc', 'gombóc'), ('ital', 'ital'), ('desseg', 'édesség'), ('doboz', 'papíráru'),
             ('ajandek', 'ajándék'), ('snack', 'snack')]
OSSZEVETETT = ['leltar_pct', 'osszes', 'gomboc', 'ital', 'desseg', 'doboz', 'ajandek', 'snack', 'selejt_ft']
NAGY_TETEL = 50000


def ures(b):
    return b.get('leltar_pct') is None and not any(b.get(k) for k in OSSZEVETETT)


def aktiv_nevek(data, honapvaltas=False, kivesz=()):
    """Az üzletek, amelyeket a beküldésben várunk. Egy bezárt üzlet addig marad benne, amíg a folyó
    hónapban még szerepel (pl. szeptember zárásakor); hónapváltáskor az új hónapból kimarad.
    A kivesz-ben megadott üzletek (Otto kérésére) a folyó hónapból is kikerülnek."""
    uj = kovetkezo_kulcs(honap_kulcs(data['meta']['honap'])) if honapvaltas else None
    return [u['nev'] for u in data['uzletek']
            if not (uj and u['nev'] in BEZART and BEZART[u['nev']] <= uj) and u['nev'] not in kivesz]


def vart_szazalek(b):
    """A leltár %, ami az összes eltéréshez illik (a selejt Ft / selejt % adja az alapot), vagy None."""
    if not b.get('selejt_ft') or not b.get('selejt_pct') or b.get('osszes') is None:
        return None
    return 100 + b['osszes'] * b['selejt_pct'] / b['selejt_ft']


def kiegeszit(parsed, data):
    """Részleges javítás: a küldött üzletek a nem küldött soraikkal együtt, a riport mostani adatából.
    Ami sor jött, az teljes egészében (a tétellel és a megjegyzéssel együtt) felülírja a régit."""
    akt = {u['nev']: u for u in data['uzletek']}
    kesz, hiba = [], []
    for b in parsed['hu']:
        u = akt.get(b['nev'])
        if u is None:
            hiba.append(f"{b['nev']}: nincs ilyen üzlet a folyó hónapban, nem lehet javítani.")
            continue
        uj = {k: v for k, v in u.items() if k not in ('reszletek', 'megjegyzesek')}
        uj.update({k: v for k, v in b.items() if k not in ('reszletek', 'megjegyzesek')})
        for mezo in ('reszletek', 'megjegyzesek'):
            uj[mezo] = {k: v for k, v in (u.get(mezo) or {}).items() if k not in b}
            uj[mezo].update(b.get(mezo) or {})
        kesz.append(uj)
    if not parsed['hu'] and not parsed.get('sk'):
        hiba.append('Nincs a javításban egyetlen üzlet sem.')
    sk = parsed.get('sk')
    if sk:
        kell = ['inventory_pct', 'total', 'dough', 'drinks', 'dessert', 'boxes', 'merchandise', 'snack', 'scrap', 'scrap_pct']
        nincs = [k for k in kell if sk.get(k) is None]
        if nincs:
            hiba.append(f"SK Kolarska: a javításhoz a teljes blokk kell, hiányzik: {', '.join(nincs)}.")
    return {'hu': kesz, 'sk': sk}, hiba


def ellenoriz(parsed, data, aktiv=None, javitas=False, kivesz=(), elfogad=(), reszleges=False, honapvaltas=False):
    hiba, figy, info, valtozott = [], [], [], []
    aktiv = aktiv_nevek(data, kivesz=kivesz) if aktiv is None else aktiv
    akt = {u['nev']: u for u in data['uzletek'] if u['nev'] in aktiv}
    for n in kivesz:
        if n not in {u['nev'] for u in data['uzletek']}:
            hiba.append(f'{n}: nincs ilyen üzlet a folyó hónapban, nem lehet kivenni.')
    bekuldott = [b for b in parsed['hu'] if b['nev'] not in kivesz and b['nev'] not in NEM_RESZE
                 and not (b['nev'] in BEZART and b['nev'] not in akt)]

    for b in bekuldott:
        if b['nev'] in akt:
            continue
        if ures(b):
            info.append(f"{b['nev']}: új név, minden érték üres vagy nulla — kimarad (ha már nyitott üzlet, szólj Ottónak).")
        else:
            hiba.append(f"{b['nev']}: új üzlet adattal — kell hozzá Ottótól a területvezető és hogy franchise-e.")
    nevek = {b['nev'] for b in bekuldott}
    for n in akt:
        if n not in nevek and not reszleges:
            hiba.append(f'{n}: hiányzik a beküldésből.')

    elozo_fc = azonos_fc = 0
    for b in bekuldott:
        if b['nev'] not in akt or ures(b):
            continue
        u = akt[b['nev']]
        if b.get('osszes') is None or b.get('leltar_pct') is None:
            hiba.append(f"{b['nev']}: hiányzik az összes eltérés vagy a százalék.")
            continue
        kat = sum(b.get(k) or 0 for k in KATEGORIAK)
        if abs(kat - b['osszes']) > TURES:
            sor = (f"{b['nev']}: az összes eltérés {ft(b['osszes'])}, a kategóriák összege {ft(kat)} "
                   f"(különbség {'+' if kat > b['osszes'] else ''}{ft(kat - b['osszes'])})")
            if b['nev'] in elfogad:        # Otto megerősítette: a forrás (V31) így adja
                info.append(sor + ' — elfogadva, a forrás így adja.')
            else:
                hiba.append(sor + '.')
        p, o = b['leltar_pct'], b['osszes']
        if (p < 100 and o > 0) or (p > 100 and o < 0):
            figy.append(f"{b['nev']}: {p}% mellett {ft(o)} Ft — a százalék és a forint előjele ellentmond.")
        azonos = [k for k in OSSZEVETETT if (b.get(k) or 0) == (u.get(k) or 0)]
        vart = vart_szazalek(b)
        if vart is not None and abs(p - vart) > PCT_TURES and not (javitas and len(azonos) == len(OSSZEVETETT)):
            figy.append(f"{b['nev']}: a {p}% nem illik az összeghez — {ft(o)} Ft mellett kb. {vart:.2f}% lenne.")
        if javitas:
            t, ut = b.get('ptg') or {}, u.get('ptg') or {}
            if (len(azonos) < len(OSSZEVETETT)
                    or any((b.get(k) or 0) != (u.get(k) or 0) for k in ('pasta', 'selejt_pct'))
                    or any((t.get(k) or 0) != (ut.get(k) or 0) for k in ('osszes', 'fiscat', 'cash'))
                    or (b.get('megjegyzesek') or {}) != szoveg_csere(u.get('megjegyzesek') or {})):
                valtozott.append(b['nev'])
        elif len(azonos) >= 6 and o != 0:
            figy.append(f"{b['nev']}: {len(azonos)} mező változatlan az előző beküldéshez képest "
                        f"({', '.join(azonos)}) — lehet, hogy nem frissült.")
        if not javitas and (b.get('selejt_ft') or 0) < (u.get('selejt_ft') or 0) and data['meta'].get('reszido'):
            info.append(f"{b['nev']}: a selejt csökkent ({ft(u['selejt_ft'])} -> {ft(b['selejt_ft'])}); "
                        f"hónap közben kumulatív, csak hónapváltáskor csökkenhet.")
        t, ut = b.get('ptg') or {}, u.get('ptg') or {}
        if t.get('fiscat') is not None:
            elozo_fc += 1
            if (t.get('fiscat'), t.get('cash')) == (ut.get('fiscat'), ut.get('cash')) and (t.get('fiscat') or t.get('cash')):
                azonos_fc += 1
        for k in KATEGORIAK + ['pasta']:
            v = b.get(k)
            if v is not None and abs(v) >= NAGY_TETEL:
                megj = (b.get('megjegyzesek') or {}).get(k, '')
                info.append(f"{b['nev']}: {k} {ft(v)} Ft{' — ' + megj if megj else ''}.")
    # Befagyott PTG összes: havi halmozott szám, hónapról hónapra nem lehet forintra azonos.
    elozo_honap = data['uzletek'] if honapvaltas else (data['elozo_honapok'] or [{'uzletek': []}])[-1]['uzletek']
    regi_ptg = {u['nev']: (u.get('ptg') or {}).get('osszes') for u in elozo_honap}
    fagyott = []
    for b in bekuldott:
        t = b.get('ptg') or {}
        if b['nev'] not in akt or t.get('osszes') is None or t['osszes'] != regi_ptg.get(b['nev']):
            continue
        if abs(t['osszes'] - (t.get('fiscat') or 0) - (t.get('cash') or 0)) > TURES:   # ha egyezik, élő szám
            fagyott.append(f"{b['nev']} ({ft(t['osszes'])}; Fiscat + Cash: {ft((t.get('fiscat') or 0) + (t.get('cash') or 0))})")
    if fagyott:
        figy.append('PTG összes ugyanaz, mint az előző hónapban, a forráscella valószínűleg nem frissül: '
                    + ', '.join(fagyott) + '.')
    if javitas:
        info.insert(0, f"Változott {len(valtozott)} üzlet: {', '.join(valtozott) or '—'}.")
    elif elozo_fc and azonos_fc >= elozo_fc / 2:
        figy.append(f'PTG: {azonos_fc} üzletnél a Fiscat és a Cash pontosan az előző beküldés értéke — '
                    f'valószínűleg nem frissült a PTG.')

    sk = parsed.get('sk')
    if sk:
        kat = sum(sk.get(k) or 0 for k in ['dough', 'drinks', 'dessert', 'boxes', 'merchandise', 'snack'])
        if sk.get('total') is None or abs(kat - sk['total']) > TURES:
            hiba.append(f"SK Kolarska: total {sk.get('total')}, a kategóriák összege {kat:g}.")
    return hiba, figy, info


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('parsed')
    ap.add_argument('--root', default='.')
    mod = ap.add_mutually_exclusive_group()
    mod.add_argument('--honapvaltas', action='store_true', help='az új hónap első beküldése')
    mod.add_argument('--javitas', action='store_true', help='javított tábla ugyanarra a napra')
    mod.add_argument('--javit', action='store_true', help='csak néhány üzlet, vagy azok néhány sora jött')
    ap.add_argument('--elfogad', action='append', default=[], metavar='NEV',
                    help='az üzlet összeg-eltérése (összes != kategóriák) nem HIBA, mert Otto szerint a forrás így adja')
    ap.add_argument('--kivesz', action='append', default=[], metavar='NEV',
                    help='üzlet kivétele a folyó hónapból (pl. bezárt), Otto kérésére; többször is megadható')
    a = ap.parse_args()
    with io.open(a.parsed, encoding='utf-8') as f:
        parsed = json.load(f)
    with io.open(os.path.join(a.root, 'data.json'), encoding='utf-8') as f:
        data = json.load(f)
    aktiv = aktiv_nevek(data, a.honapvaltas, a.kivesz)
    elohiba = []
    if a.javit:
        parsed, elohiba = kiegeszit(parsed, data)
    hiba, figy, info = ellenoriz(parsed, data, aktiv, javitas=a.javitas or a.javit, kivesz=a.kivesz,
                                 elfogad=a.elfogad, reszleges=a.javit, honapvaltas=a.honapvaltas)
    hiba = elohiba + hiba
    hu = [b for b in parsed['hu'] if b['nev'] in aktiv]
    if a.javit:          # az összkép a teljes hálózaté, a javított üzletekkel együtt
        kuldott = {b['nev']: b for b in hu}
        hu = [kuldott.get(u['nev'], u) for u in data['uzletek']]
        print(f"Részleges javítás: {len(kuldott)} üzlet. Az alábbi összegek a teljes hálózatéi, a javítással együtt.")
    print(f"Ellenőrizve: {len(hu)} üzlet, hálózati összeg {ft(sum(b.get('osszes') or 0 for b in hu))} Ft"
          f"{', SK is' if parsed.get('sk') else ''}.")
    # Az összkép tényei (a szöveges értékeléshez): ne becsüld, ezekből írd.
    elojel = lambda v: ('+' if v > 0 else '') + ft(v)
    kat = ', '.join(f'{nev} {elojel(sum(b.get(k) or 0 for b in hu))}' for k, nev in KAT_NEVEK)
    print(f"Kategóriák (hálózat): {kat}; pasta {elojel(sum(b.get('pasta') or 0 for b in hu))} (nem része az összesnek).")
    print(f"20 ezer feletti hiány: {sum((b.get('osszes') or 0) <= -20000 for b in hu)} üzlet, "
          f"ebből 50 ezer feletti: {sum((b.get('osszes') or 0) <= -50000 for b in hu)}.")
    for cimke, lista in (('HIBA', hiba), ('FIGYELEM', figy), ('INFO', info)):
        for s in lista:
            print(f'{cimke:9}{s}')
    if not (hiba or figy or info):
        print('Minden rendben.')
    sys.exit(2 if hiba else 1 if figy else 0)


if __name__ == '__main__':
    main()
