# -*- coding: utf-8 -*-
"""A feldolgozott beküldés beépítése a riportba (data.json + uzlet-riport.html).

    heti         a folyó hónap részeredményének cseréje
                 apply.py parsed.json --mod heti --datum "2026. október 14"
    honapvaltas  az előző (lezárt) hónap archiválása, új hónap első részeredménye
                 apply.py parsed.json --mod honapvaltas --honap "2026. november" --datum "2026. november 5"
    zaras        a folyó hónap teljes havi adata, opcionálisan a levonásokkal
                 apply.py parsed.json --mod zaras [--levonasok levonasok.tsv]
    javit        csak néhány üzlet javítása a folyó hónapban; elég a megváltozott sorokat küldeni.
                 A dátum, a levonások és a többi üzlet nem változik.
                 apply.py parsed.json --mod javit

A levonások fájlja: tabulátoros 'nev<TAB>levon' sorok, kanonikus üzletnévvel (a PM-kódokat
előtte fel kell oldani). Ha bármi nem stimmel, egyetlen fájlt sem ír, és nem nulla kóddal lép ki."""
import sys
sys.dont_write_bytecode = True   # ne keletkezzen __pycache__ a repóban
import argparse, collections, io, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from szabalyok import KATEGORIAK, SK_TETELEK, ft, honap_adatai, honap_kulcs, kovetkezo_kulcs, szoveg_csere
from check import aktiv_nevek, ellenoriz, kiegeszit

OD = collections.OrderedDict
SORREND = ['nev', 'leltar_pct', 'osszes', 'gomboc', 'ital', 'desseg', 'doboz', 'snack', 'ajandek',
           'selejt_pct', 'reszletek', 'megjegyzesek', 'franchise', 'teruletvezeto', 'pasta', 'selejt_ft', 'ptg']
SK_KAT = ['dough', 'drinks', 'dessert', 'boxes', 'merchandise', 'snack']


def leall(uzenet):
    print('NEM ÍRTAM SEMMIT. ' + uzenet)
    sys.exit(2)


def egesz(v):
    return None if v is None else int(round(v))


def menny(v):
    f = float(v)
    return int(f) if f == int(f) else f


def uzlet(b, regi):
    u = {'nev': b['nev'], 'leltar_pct': round(b['leltar_pct'], 2), 'osszes': egesz(b['osszes']),
         'selejt_pct': round(b['selejt_pct'], 2), 'selejt_ft': egesz(b['selejt_ft']),
         'ptg': OD((k, egesz((b.get('ptg') or {}).get(k))) for k in ('osszes', 'fiscat', 'cash'))}
    for k in KATEGORIAK:
        u[k] = egesz(b.get(k) or 0)
    tetelek = {k: [{'termek': t['termek'], 'mennyiseg': menny(t['mennyiseg'])} for t in lista if t['mennyiseg']]
               for k, lista in (b.get('reszletek') or {}).items()}
    tetelek = {k: v for k, v in tetelek.items() if v}
    if tetelek:
        u['reszletek'] = tetelek
    if b.get('megjegyzesek'):
        u['megjegyzesek'] = dict(b['megjegyzesek'])
    if b.get('pasta') is not None:
        u['pasta'] = egesz(b['pasta'])
    if regi.get('franchise'):
        u['franchise'] = True
    if regi.get('teruletvezeto'):
        u['teruletvezeto'] = regi['teruletvezeto']
    return OD((k, u[k]) for k in SORREND if k in u)


def sk_honap(sk, honap):
    ev, _, _, szam, angol = honap_adatai(honap)
    st = OD([('name', 'Kolarska'), ('inventory_pct', sk['inventory_pct'])]
            + [(k, egesz(sk.get(k) or 0)) for k in ['total'] + SK_KAT + ['pasta']]
            + [('scrap', egesz(sk.get('scrap'))), ('scrap_pct', sk.get('scrap_pct')),
               ('cash_register', OD([('total', egesz((sk.get('cash_register') or {}).get('total'))),
                                     ('upos', egesz((sk.get('cash_register') or {}).get('upos')))]))])
    tetelek = {k: [{'item': SK_TETELEK.get(t['termek'], t['termek']), 'qty': menny(t['mennyiseg'])} for t in lista]
               for k, lista in (sk.get('reszletek') or {}).items()}
    if tetelek:
        st['details'] = tetelek
    return OD([('key', f'{ev}-{szam:02d}'), ('label', f'{angol} {ev}'), ('stores', [st])])


def levonasok_olvas(fn, nevek):
    sorok = []
    with io.open(fn, encoding='utf-8') as f:
        for ln in f:
            c = [x.strip() for x in ln.rstrip('\n').split('\t')]
            if len(c) < 2 or c[0] in ('', 'nev'):
                continue
            if c[0] not in nevek:
                leall(f'Levonás ismeretlen üzlethez: {c[0]!r}. Csak kanonikus név lehet (a kódot előbb fel kell oldani).')
            sorok.append((c[0], int(re.sub(r'\D', '', c[1])), c[2] if len(c) > 2 else ''))
    return [OD([('nev', n), ('levon', v), ('megjegyzes', m)]) for n, v, m in sorted(sorok, key=lambda s: nevek.index(s[0]))]


# ── HTML ──────────────────────────────────────────────────────────────────────
def kompakt(o):
    return json.dumps(o, ensure_ascii=False, separators=(',', ':'))


def lista(l, beh):
    if not l:
        return '[]'
    return '[\n' + ',\n'.join(' ' * (beh + 2) + kompakt(x) for x in l) + '\n' + ' ' * beh + ']'


def inline_szoveg(d):
    """Az INLINE_DATA egységes, soronként olvasható alakja (üzletenként egy sor)."""
    reszek = []
    for k, v in d.items():
        kk = json.dumps(k, ensure_ascii=False)
        if k in ('uzletek', 'levonasok'):
            reszek.append(f'  {kk}: {lista(v, 2)}')
        elif k == 'elozo_honapok':
            honapok = ['    {\n'
                       f'      "meta": {kompakt(h["meta"])},\n'
                       f'      "levonasok": {lista(h.get("levonasok", []), 6)},\n'
                       f'      "uzletek": {lista(h["uzletek"], 6)}\n'
                       '    }' for h in v]
            reszek.append(f'  {kk}: [\n' + ',\n'.join(honapok) + '\n  ]')
        elif k == 'sk':
            belso = [f'    {json.dumps(sk, ensure_ascii=False)}: ' + (lista(sv, 4) if sk == 'months' else kompakt(sv))
                     for sk, sv in v.items()]
            reszek.append(f'  {kk}: {{\n' + ',\n'.join(belso) + '\n  }')
        elif k == 'trend':
            belso = [f'    {json.dumps(n, ensure_ascii=False)}: {kompakt(t)}' for n, t in v.items()]
            reszek.append(f'  {kk}: {{\n' + ',\n'.join(belso) + '\n  }')
        else:
            reszek.append(f'  {kk}: {kompakt(v)}')
    szoveg = '{\n' + ',\n'.join(reszek) + '\n}'
    assert json.loads(szoveg) == json.loads(json.dumps(d)), 'INLINE renderelés hiba'
    return szoveg


def trend_frissit(html, kulcs, ertekek, uj_oszlop):
    t0 = html.index('const TREND2026 = ['); t1 = html.index('];', t0)
    blokk, talalt = html[t0:t1], set()

    def sor(m):
        s, nev = m.group(0), m.group(1)
        ertek = 'null' if ertekek.get(nev) is None else str(ertekek[nev])
        if nev in ertekek:
            talalt.add(nev)
        if uj_oszlop:
            if f',{kulcs}:' in s:
                leall(f'A TREND2026-ban már van {kulcs} oszlop ({nev}).')
            return s.replace(',franchise:', f',{kulcs}:{ertek},franchise:', 1)
        if nev not in ertekek:
            return s
        uj, n = re.subn(rf',{kulcs}:(-?\d+|null)', f',{kulcs}:{ertek}', s, count=1)
        if n != 1:
            leall(f'A TREND2026 {nev} sorában nincs {kulcs} oszlop.')
        return uj

    blokk = re.sub(r'\{nev:"([^"]+)"[^}]*\}', sor, blokk)
    hianyzik = set(ertekek) - talalt
    if hianyzik:
        leall('Ezek az üzletek hiányoznak a TREND2026-ból (új üzlet?): ' + ', '.join(sorted(hianyzik)))
    return html[:t0] + blokk + html[t1:]


def honap_tombok(html, kulcs, felirat, kisbetus):
    for minta, uj in ((r"(const T2026_MONTHS = \[.*?)\];", rf"\1,'{felirat}'];"),
                      (r"(const T2026_KEYS = \[.*?)\];", rf"\1,'{kulcs}'];"),
                      (r"(const T2026_HONAP_KEY = \{.*?) \};", rf"\1,'{kisbetus}':'{kulcs}' }};")):
        html, n = re.subn(minta, uj, html, count=1)
        if n != 1:
            leall('Nem találom a hónap-tömböket a HTML-ben: ' + minta)
    return html


def trend_ev(html):
    m = re.search(r'const TREND_EV = (\d{4});', html)
    if not m:
        leall('Nem találom a TREND_EV értékét a HTML-ben.')
    return int(m.group(1))


def trend_evvaltas(html, ev, uzletek, kulcs, felirat, kisbetus):
    """Új év: a régi év trendtáblája az archívumba kerül, az új az első hónap oszlopával indul."""
    regi_ev = trend_ev(html)
    t0 = html.index('const TREND2026 = ['); t1 = html.index('];', t0) + 2
    sorok = []
    for m in re.finditer(r'\{nev:"([^"]+)"([^}]*)\}', html[t0:t1]):
        sor = OD([('nev', m.group(1))])
        for k, v in re.findall(r',(\w+):(-?\d+|null|true|false)', m.group(2)):
            sor[k] = json.loads(v)
        sorok.append(sor)
    tomb = lambda nev: re.findall(r"'([^']+)'", re.search(rf'const {nev} = \[(.*?)\];', html).group(1))
    a = re.search(r'const TREND_ARCHIV = (\{.*?\});', html, re.S)
    if not a or not sorok:
        leall('Nem találom a trendtáblát vagy a TREND_ARCHIV-ot a HTML-ben.')
    archiv = json.loads(a.group(1), object_pairs_hook=OD)
    archiv[str(regi_ev)] = OD([('honapok', tomb('T2026_MONTHS')), ('kulcsok', tomb('T2026_KEYS')), ('sorok', sorok)])
    archiv_js = '{\n' + ',\n'.join(
        f'  "{e}": {{"honapok":{kompakt(x["honapok"])},"kulcsok":{kompakt(x["kulcsok"])},"sorok":{lista(x["sorok"], 2)}}}'
        for e, x in archiv.items()) + '\n}'
    uj = ('const TREND2026 = [\n' + ''.join(
        f'  {{nev:"{u["nev"]}",{kulcs}:{u["osszes"]},franchise:{"true" if u.get("franchise") else "false"}}},\n'
        for u in uzletek) + '];')
    html = html[:t0] + uj + html[t1:]
    for minta, csere in ((r'const TREND_ARCHIV = \{.*?\};', f'const TREND_ARCHIV = {archiv_js};'),
                         (r'const TREND_EV = \d{4};', f'const TREND_EV = {ev};'),
                         (r'const T2026_MONTHS = \[.*?\];', f"const T2026_MONTHS = ['{felirat}'];"),
                         (r'const T2026_KEYS = \[.*?\];', f"const T2026_KEYS = ['{kulcs}'];"),
                         (r'const T2026_HONAP_KEY = \{.*?\};', f"const T2026_HONAP_KEY = {{ '{kisbetus}':'{kulcs}' }};")):
        html, n = re.subn(minta, lambda _: csere, html, count=1, flags=re.S)
        if n != 1:
            leall('Évváltás: nem találom a HTML-ben: ' + minta)
    return html


# ── fő ────────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('parsed')
    ap.add_argument('--root', default='.')
    ap.add_argument('--mod', required=True, choices=['heti', 'honapvaltas', 'zaras', 'javit'])
    ap.add_argument('--datum', help='meddig szólnak a számok, pl. "2026. október 14" (heti, honapvaltas)')
    ap.add_argument('--honap', help='az új hónap, pl. "2026. november" (honapvaltas)')
    ap.add_argument('--levonasok', help='tabulátoros nev/levon fájl (zaras)')
    ap.add_argument('--elfogad', action='append', default=[], metavar='NEV',
                    help='az üzlet összeg-eltérése nem állítja meg a beépítést (Otto: a forrás így adja)')
    ap.add_argument('--kivesz', action='append', default=[], metavar='NEV',
                    help='üzlet kivétele a folyó hónapból (pl. bezárt), Otto kérésére; többször is megadható')
    a = ap.parse_args()
    if a.mod in ('heti', 'honapvaltas') and not a.datum:
        leall('--datum kell.')
    if a.mod == 'honapvaltas' and not a.honap:
        leall('--honap kell.')

    dfn, hfn = os.path.join(a.root, 'data.json'), os.path.join(a.root, 'uzlet-riport.html')
    with io.open(a.parsed, encoding='utf-8') as f:
        parsed = json.load(f)
    with io.open(dfn, encoding='utf-8') as f:
        data = json.load(f, object_pairs_hook=OD)
    with io.open(hfn, encoding='utf-8') as f:
        html = f.read()

    if a.mod == 'honapvaltas':
        if data['meta'].get('reszido'):
            leall(f"A(z) {data['meta']['honap']} nincs lezárva (még részeredmény) — előbb a hónapzárás kell.")
        if a.honap == data['meta']['honap']:
            leall('Az új hónap ugyanaz, mint a folyó.')
        vart = kovetkezo_kulcs(honap_kulcs(data['meta']['honap']))
        if honap_kulcs(a.honap) != vart:
            leall(f"A(z) {data['meta']['honap']} után {vart} következik, nem {honap_kulcs(a.honap)}.")
    if a.mod == 'javit' and a.kivesz:
        leall('A --kivesz javításnál nem használható.')
    aktiv = aktiv_nevek(data, a.mod == 'honapvaltas', a.kivesz)
    elohiba = []
    if a.mod == 'javit':
        parsed, elohiba = kiegeszit(parsed, data)
    hiba, _, _ = ellenoriz(parsed, data, aktiv, kivesz=a.kivesz, elfogad=a.elfogad,
                           reszleges=a.mod == 'javit', honapvaltas=a.mod == 'honapvaltas')
    hiba = elohiba + hiba
    if hiba:
        leall('Előbb ezeket kell rendezni:\n  ' + '\n  '.join(hiba))

    honap = a.honap if a.mod == 'honapvaltas' else data['meta']['honap']
    ev, kulcs, felirat, _, _ = honap_adatai(honap)
    evvaltas = a.mod == 'honapvaltas' and ev == trend_ev(html) + 1
    if ev != trend_ev(html) and not evvaltas:
        leall(f'A riport trendtáblája {trend_ev(html)}-re szól, a beküldés viszont {ev}-re.')

    regi = {u['nev']: u for u in data['uzletek']}
    uj = [uzlet(b, regi[b['nev']]) for b in parsed['hu'] if b['nev'] in aktiv]
    if a.mod == 'javit':
        for u in uj:
            r = regi[u['nev']]
            print(f"{u['nev']}: {r['leltar_pct']:g}% -> {u['leltar_pct']:g}%, összes {ft(r['osszes'])} -> {ft(u['osszes'])} Ft"
                  + ''.join(f", {k} {ft(r.get(k) or 0)} -> {ft(u.get(k) or 0)}" for k in KATEGORIAK + ['pasta']
                            if (r.get(k) or 0) != (u.get(k) or 0)))
        javitott = {u['nev']: u for u in uj}
        uj = [javitott.get(n, u) for n, u in regi.items()]

    if a.mod == 'honapvaltas':
        data['elozo_honapok'].append(OD([('meta', OD([('honap', data['meta']['honap']), ('frissitve', data['meta']['frissitve'])])),
                                         ('levonasok', data['levonasok']), ('uzletek', data['uzletek'])]))
        data['levonasok'] = []
    if a.mod == 'zaras':
        if a.levonasok:
            data['levonasok'] = levonasok_olvas(a.levonasok, [u['nev'] for u in uj])
        meta = OD([('honap', honap), ('frissitve', f'{honap} teljes hónap' + ('' if a.levonasok else ' (levonások még nem véglegesek)'))])
    elif a.mod == 'javit':
        meta = data['meta']
    else:
        meta = OD([('honap', honap), ('frissitve', f'{a.datum}-ig (részeredmény, folyamatban)'),
                   ('reszido', True), ('reszido_datum', a.datum)])
    data['meta'] = meta
    data['uzletek'] = uj

    if parsed.get('sk'):
        skh = sk_honap(parsed['sk'], honap)
        honapok = data['sk']['months']
        i = next((i for i, m in enumerate(honapok) if m['key'] == skh['key']), None)
        if i is None:
            honapok.append(skh)
        else:
            honapok[i] = skh

    if evvaltas:
        html = trend_evvaltas(html, ev, uj, kulcs, felirat, honap.split()[-1].lower())
    else:
        if a.mod == 'honapvaltas':
            html = honap_tombok(html, kulcs, felirat, honap.split()[-1].lower())
        trend_ertekek = {u['nev']: u['osszes'] for u in uj}
        trend_ertekek.update({n: None for n in a.kivesz})      # a kivett üzlet hónapja üres (null) a trendben
        html = trend_frissit(html, kulcs, trend_ertekek, uj_oszlop=(a.mod == 'honapvaltas'))
    data = szoveg_csere(data)                                   # az archív hónapokban is (szabalyok.SZOVEG)
    i0 = html.index('const INLINE_DATA = {'); i1 = html.index('\n};', i0) + 3
    html = html[:i0] + 'const INLINE_DATA = ' + inline_szoveg(data) + ';' + html[i1:]

    with io.open(dfn, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    with io.open(hfn, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"Kész ({a.mod}): {meta['honap']} — {meta['frissitve']}. {len(uj)} üzlet, "
          f"hálózati összeg {ft(sum(u['osszes'] for u in uj))} Ft"
          + (f", levonás {len(data['levonasok'])} sor / {ft(sum(l['levon'] for l in data['levonasok']))} Ft" if a.mod == 'zaras' else '')
          + (f", SK {parsed['sk']['total']:g} EUR" if parsed.get('sk') else '') + '.')


if __name__ == '__main__':
    main()
