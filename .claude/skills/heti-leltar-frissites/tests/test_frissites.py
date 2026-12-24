# -*- coding: utf-8 -*-
"""A heti leltár-frissítés szkriptjeinek tesztjei, valós beküldésekkel.

Minden teszt egy korábbi élesített állapotból indul (fixtures/allapot/<commit>.json.gz:
a data.json, a TREND2026 blokk és a hónap-tömbök akkori tartalma), végigfuttatja a
szkripteket a valós beküldésen, és összeveti az eredményt azzal, ami akkor kézzel
élesbe ment. A riport HTML-kódja a mostani; csak az adatrészeket cseréljük a régire,
így a tesztekhez nem kell git-történet. Futtatás a repó gyökeréből:

    python3 -m unittest discover -s .claude/skills/heti-leltar-frissites/tests -v
"""
import gzip, json, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), 'scripts')
sys.path.insert(0, SCRIPTS)
from szabalyok import szoveg_csere   # a régi pillanatképek a szövegcsere-szabály előttiek
FIX = os.path.join(HERE, 'fixtures')
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
SABLON = os.path.join(REPO, 'uzlet-riport.html')       # a mostani riport-kód


def snapshot(commit):
    with gzip.open(os.path.join(FIX, 'allapot', commit + '.json.gz'), 'rt', encoding='utf-8') as f:
        return json.load(f)


def html_allapottal(snap):
    """A mostani riport-HTML, benne a régi állapot adatrészeivel."""
    with open(SABLON, encoding='utf-8') as f:
        h = f.read()
    t0 = h.index('const TREND2026 = ['); t1 = h.index('];', t0) + 2
    h = h[:t0] + snap['trend_block'] + h[t1:]
    for pat, uj in zip((r'const T2026_MONTHS = \[.*?\];', r'const T2026_KEYS = \[.*?\];', r'const T2026_HONAP_KEY = \{.*?\};'),
                       snap['month_arrays']):
        h = re.sub(pat, lambda m: uj, h, count=1)
    i0 = h.index('const INLINE_DATA = {'); i1 = h.index('\n};', i0) + 3
    return h[:i0] + 'const INLINE_DATA = ' + json.dumps(snap['data'], ensure_ascii=False, indent=2) + ';' + h[i1:]


def run(script, *args, check=True):
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args],
                       capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f'{script} hibával állt le ({p.returncode}):\n{p.stdout}\n{p.stderr}')
    return p


def trend_rows(html):
    """A TREND2026 tömb sorai névre kulcsolva (a sorrend és a szóközök nem számítanak)."""
    block = html[html.index('const TREND2026 = ['):]
    block = block[:block.index('];')]
    return {m.group(1): m.group(0) for m in re.finditer(r'\{nev:"([^"]+)"[^}]*\}', block)}


def month_arrays(html):
    return [re.search(p, html).group(0) for p in
            (r'const T2026_MONTHS = \[.*?\];', r'const T2026_KEYS = \[.*?\];', r'const T2026_HONAP_KEY = \{.*?\};')]


def inline_data(html):
    i0 = html.index('const INLINE_DATA = {')
    i1 = html.index('\n};', i0)
    return json.loads(html[i0 + len('const INLINE_DATA = '):i1 + 2])


def norm(d):
    d = json.loads(json.dumps(d))
    d.get('sk', {}).pop('pending', None)          # a pending kulcs utólag került be, tartalma mindig []
    return json.dumps(d, sort_keys=True, ensure_ascii=False, indent=1)


class Alap(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='frissites-teszt-')
        self.addCleanup(shutil.rmtree, self.root)

    def allapot(self, commit):
        snap = snapshot(commit)
        with open(os.path.join(self.root, 'data.json'), 'w', encoding='utf-8') as fh:
            json.dump(snap['data'], fh, ensure_ascii=False, indent=2); fh.write('\n')
        with open(os.path.join(self.root, 'uzlet-riport.html'), 'w', encoding='utf-8') as fh:
            fh.write(html_allapottal(snap))
        self.kiindulo_data = self.olvas('data.json')

    def parse(self, fixture):
        out = os.path.join(self.root, 'parsed.json')
        run('parse.py', os.path.join(FIX, fixture), '-o', out)
        return out

    def olvas(self, f):
        with open(os.path.join(self.root, f), encoding='utf-8') as fh:
            return fh.read()

    def egyezik(self, vart_commit, honap_tombok=False):
        data = json.loads(self.olvas('data.json'))
        html = self.olvas('uzlet-riport.html')
        vart = snapshot(vart_commit)
        self.assertEqual(norm(data), norm(szoveg_csere(vart['data'])))
        self.assertEqual(norm(inline_data(html)), norm(data), 'az INLINE_DATA eltér a data.json-tól')
        self.assertEqual(trend_rows(html), trend_rows(vart['trend_block']))
        if honap_tombok:
            self.assertEqual(month_arrays(html), vart['month_arrays'])


class TestHeti(Alap):
    def test_okt14_javitott_ugyanaz_mint_ami_elesbe_ment(self):
        self.allapot('b9df2f5')                     # október 8, javított
        p = self.parse('okt14_javitott.txt')
        run('check.py', p, '--root', self.root, check=False)
        run('apply.py', p, '--root', self.root, '--mod', 'heti', '--datum', '2026. október 14')
        self.egyezik('de758d4')


class TestHonapvaltas(Alap):
    def test_okt08_szeptember_archivalva(self):
        self.allapot('8c7ff8f')                     # szeptember lezárva, levonásokkal
        p = self.parse('okt08_javitott_nyers.txt')
        run('apply.py', p, '--root', self.root, '--mod', 'honapvaltas',
            '--honap', '2026. október', '--datum', '2026. október 8')
        self.egyezik('b9df2f5', honap_tombok=True)

    def test_lezaratlan_honapot_nem_archival(self):
        self.allapot('70a6c7a')                     # szeptember még részeredmény
        p = self.parse('okt08_javitott_nyers.txt')
        r = run('apply.py', p, '--root', self.root, '--mod', 'honapvaltas',
                '--honap', '2026. október', '--datum', '2026. október 8', check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('nincs lezárva', r.stdout + r.stderr)


class TestKivesz(Alap):
    def test_bezart_uzlet_kivetele_a_folyo_honapbol(self):
        # BP PARK október 4-én bezárt; Otto kérésére a folyó hónapból is kikerül.
        self.allapot('b9df2f5')
        p = self.parse('okt14_javitott.txt')
        r = run('check.py', p, '--root', self.root, '--kivesz', 'BP PARK', check=False)
        self.assertNotIn('BP PARK', r.stdout)
        self.assertNotIn('HIBA', r.stdout)
        run('apply.py', p, '--root', self.root, '--mod', 'heti', '--datum', '2026. október 14', '--kivesz', 'BP PARK')
        data = json.loads(self.olvas('data.json'))
        self.assertNotIn('BP PARK', [u['nev'] for u in data['uzletek']])
        self.assertEqual(len(data['uzletek']), 31)
        self.assertEqual(sum(u['osszes'] for u in data['uzletek']), -34883 + 28862)
        self.assertIn('okt:null', trend_rows(self.olvas('uzlet-riport.html'))['BP PARK'])
        self.assertEqual(norm(inline_data(self.olvas('uzlet-riport.html'))), norm(data))

    def test_ismeretlen_uzlet_kivetele_hiba(self):
        self.allapot('b9df2f5')
        p = self.parse('okt14_javitott.txt')
        r = run('apply.py', p, '--root', self.root, '--mod', 'heti', '--datum', '2026. október 14',
                '--kivesz', 'Nincsilyen', check=False)
        self.assertNotEqual(r.returncode, 0)


class TestErtekeles(Alap):
    def test_oktoberi_tenyek(self):
        # Az októberi hónapzárás (Miskolc-javítás utáni) állapota: a szöveges értékelés tényei.
        self.allapot('5554c6f')
        out = run('ertekeles.py', '--root', self.root).stdout
        self.assertIn('Az év legjobb hónapja eddig: október', out)
        self.assertRegex(out, r'20 ezer feletti hiány.*augusztus 21.*szeptember 13.*október 9')
        self.assertRegex(out, r'Javult.*Károly krt')
        self.assertRegex(out, r'Tartósan hiányos maradt.*Oktogon')
        for n in ('Gomba Móricz', 'Szeged', 'Fashion', 'Dob'):     # 5/9 előző hónap is többség
            self.assertRegex(out, r'Tartósan hiányos maradt.*' + n)
        self.assertRegex(out, r'Előjelet váltott.*Corvin')
        self.assertRegex(out, r'Nagyobb gombóc-eltérés.*hiány:.*Oktogon \(4 db 45-ös\)')
        self.assertRegex(out, r'Nagyobb gombóc-eltérés.*többlet:.*D2 Baross \(8 db 32-es\)')
        self.assertRegex(out, r'víz.*Wesselényi utca')
        self.assertIn('fő hiány: papíráru', out)


class TestKiemeltTetelek(Alap):
    def test_novemberi_kiemelt_tetelek(self):
        # November 12-i részeredmény: a "Kiemelt tételek" rész tényei (Otto, 2026. november).
        self.allapot('86a2aac')
        out = run('ertekeles.py', '--root', self.root).stdout
        self.assertIn('Kiemelhető tételek', out)
        self.assertRegex(out, r'pasta.*Törökvész -136 332.*6000 gramm.*85%')
        self.assertRegex(out, r'édesség.*Törökvész -14 897.*10 tiramisu.*95%')
        self.assertRegex(out, r'snack.*Oktogon -21 939.*lopás')
        self.assertRegex(out, r'ital.*Blaha -26 430')
        self.assertNotRegex(out, r'(?m)^  gombóc')              # a gombóc a mintáknál van, nem itt
        self.assertRegex(out, r'Lopás a megjegyzésekben: Oktogon \(snack\)')

    def test_szelet_a_45os_gomboc(self):
        # Otto, 2026. november: a "Szelet" ugyanaz, mint a 45-ös gombóc, nem külön minta.
        self.allapot('86a2aac')
        out = run('ertekeles.py', '--root', self.root).stdout
        self.assertNotIn('Szelet', out)
        self.assertNotRegex(out, r'Nagyobb gombóc-eltérés.*Jászai Mari tér')   # 7 szelet < 1 gombóc


class TestGombocDarab(Alap):
    def test_csak_3_gomboc_feletti_elteres(self):
        # Otto, 2026. december: nagy gombóc-eltérés 3 gombóc felett; az 1–3 db és a pár szelet nem
        # számottevő, külön nem kell említeni. A darabszámnak nincs előjele, az irány a gombóc Ft-ból jön.
        self.allapot('43e7260')                     # 2026. november, zárva, levonásokkal
        out = run('ertekeles.py', '--root', self.root).stdout
        sor = next(l for l in out.splitlines() if l.startswith('Nagyobb gombóc-eltérés'))
        for n in ('Oktogon (10 db 45-ös)', 'Miskolc (7,5 db 45-ös)', 'Pécs (5 db 45-ös)', 'Újpest (5 db 32-es)'):
            self.assertIn(n, sor.split('többlet:')[0])
        self.assertIn('Király utca (5 db 45-ös)', sor.split('többlet:')[1])
        for n in ('Széll Kálmán', 'D2 Baross', 'Ferenciek tere', 'Corvin'):   # 3 db, 1 db, 7 szelet, 2 db
            self.assertNotIn(n, sor)


class TestSzovegCsere(Alap):
    def test_szemelyzeti_viz_helyett_naturaqua(self):
        # Otto, 2026. november: a "személyzeti víz" helyett "1,5l Naturaqua mentes" kell.
        with open(self.parse('szept_teljes_nyers.txt'), encoding='utf-8') as fh:
            szoveg = fh.read()
        self.assertNotIn('személyzeti víz', szoveg.lower())
        self.assertIn('1,5karton 1,5l Naturaqua mentes többlet', szoveg)

    def test_mentes_viz_valtozatai(self):
        for regi, uj in [('3 karton 1,5 L Mentes víz', '3 karton 1,5l Naturaqua mentes'),
                         ('79 db 1,5 Mentes víz, biztos jol ütik fel?', '79 db 1,5l Naturaqua mentes, biztos jol ütik fel?'),
                         ('Mentes víz', '1,5l Naturaqua mentes'),
                         ('1 karton 1,5l mentes víz', '1 karton 1,5l Naturaqua mentes'),
                         ('3 karton NA mentes víz', '3 karton 1,5l Naturaqua mentes'),
                         ('3 karton Személzyetí víz', '3 karton 1,5l Naturaqua mentes'),   # elgépelés (Széll, okt.)
                         ('személyzeti viz', '1,5l Naturaqua mentes'),
                         # 2026. november 12-i beküldés: "víz" nélküli változatok
                         ('16db 1,5l NA mentes, 12db Cappy Ice', '16db 1,5l Naturaqua mentes, 12db Cappy Ice'),
                         ('1 karton 1,5 Mentes', '1 karton 1,5l Naturaqua mentes'),
                         ('1 karton 0,5 Zero, 2 karton Na Mentes 1,5l', '1 karton 0,5 Zero, 2 karton 1,5l Naturaqua mentes'),
                         ('3 karton 1,5l Naturaqua mentes', '3 karton 1,5l Naturaqua mentes'),   # nem cserél újra
                         # 2026. november 18-i beküldés
                         ('1 karton Mentes 1,5 l víz', '1 karton 1,5l Naturaqua mentes'),
                         ('1 karton 0,5 Mentes víz', '1 karton 0,5 Mentes víz'),       # a 0,5-ös más termék
                         ('0,5l Mentes víz', '0,5l Mentes víz'),
                         ('3 karton 1,5 L mentes', '3 karton 1,5l Naturaqua mentes'),
                         # 2026. november 30-i beküldés: "mentes" nélkül is ez (Otto)
                         ('16db 1,5l víz', '16db 1,5l Naturaqua mentes'),
                         ('24db 1,5 L víz', '24db 1,5l Naturaqua mentes'),
                         ('8db 0,5 Mentes víz és 2-3 termék', '8db 0,5 Mentes víz és 2-3 termék'),
                         ('Mentes 0,5l', 'Mentes 0,5l'), ('0,5 Mentes', '0,5 Mentes')]:
            self.assertEqual(szoveg_csere(regi), uj)

    def test_nagybetus_tetelnev_is(self):
        self.assertEqual(szoveg_csere({'termek': 'Személyzeti víz'}), {'termek': '1,5l Naturaqua mentes'})


class TestZaras(Alap):
    def test_szeptember_zarasa_levonasokkal(self):
        self.allapot('70a6c7a')                     # szeptember 24-i részeredmény
        p = self.parse('szept_teljes_javitott.txt')
        run('apply.py', p, '--root', self.root, '--mod', 'zaras',
            '--levonasok', os.path.join(FIX, 'szept_levonasok.tsv'))
        self.egyezik('b16a384')


class TestCheck(Alap):
    def test_okt14_nyers_hibai(self):
        self.allapot('b9df2f5')
        p = self.parse('okt14_nyers.txt')
        # Az ismeretlen-név jelzéshez egy kitalált név kell: a Debrecen azóta ismert (NEM_RESZE).
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        next(b for b in d['hu'] if b['nev'] == 'Debrecen')['nev'] = 'Teszt Újüzlet'
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
        r = run('check.py', p, '--root', self.root, check=False)
        out = r.stdout
        self.assertNotEqual(r.returncode, 0, out)
        self.assertRegex(out, r'Bazilika.*15 785.*18 153')          # összeg nem jön ki
        self.assertRegex(out, r'BP PARK.*változatlan')               # előző beküldésből maradt
        self.assertRegex(out, r'Teszt Újüzlet: új név')              # ismeretlen üzlet
        self.assertNotRegex(out, r'PLÁZS|Siófok')                    # bezártak: csendben kimaradnak

    def test_okt14_javitott_nincs_hiba(self):
        # A BP PARK javított sorában is 6 mező az október 8-i (Otto megerősítette) — ez jogos
        # FIGYELEM marad, de HIBA (beépítést gátló) nem lehet.
        self.allapot('b9df2f5')
        p = self.parse('okt14_javitott.txt')
        r = run('check.py', p, '--root', self.root, check=False)
        self.assertNotEqual(r.returncode, 2, r.stdout)
        self.assertNotIn('HIBA', r.stdout)
        # Az összkép tényeihez: hálózati kategória-összegek és küszöb-darabszámok
        self.assertIn('gombóc +34 933', r.stdout)
        self.assertIn('papíráru -97 550', r.stdout)
        self.assertRegex(r.stdout, r'20 ezer feletti hiány: 8 üzlet.*50 ezer feletti: 0')

    def test_javitas_ugyanarra_a_napra(self):
        # Ugyanarra a napra küldött javított tábla: a legtöbb üzlet szándékosan változatlan,
        # ezért "nem frissült" figyelmeztetés helyett a változott üzleteket kell felsorolni.
        self.allapot('de758d4')                     # október 14, javított (élesben)
        p = self.parse('okt14_nyers.txt')           # ehhez képest csak a Bazilika és a BP PARK más
        out = run('check.py', p, '--root', self.root, '--javitas', check=False).stdout
        self.assertIn('Változott 2 üzlet: Bazilika, BP PARK', out)
        self.assertNotIn('változatlan', out)
        self.assertNotIn('nem frissült a PTG', out)

    def test_nem_resze_uzlet_adattal_is_kimarad(self):
        # Debrecen: Otto szerint nem része a riportnak — adattal érkezve sem lehet HIBA.
        self.allapot('b9df2f5')
        p = self.parse('okt14_javitott.txt')
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        deb = next(b for b in d['hu'] if b['nev'] == 'Debrecen')
        deb.update({'leltar_pct': 0.0, 'osszes': -1480.0, 'ital': -1480.0, 'selejt_pct': 0.0})
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
        out = run('check.py', p, '--root', self.root, check=False).stdout
        self.assertNotIn('Debrecen', out)
        self.assertNotIn('HIBA', out)

    def test_apply_nem_fut_hibas_osszeggel(self):
        self.allapot('b9df2f5')
        p = self.parse('okt14_nyers.txt')
        r = run('apply.py', p, '--root', self.root, '--mod', 'heti', '--datum', '2026. október 14', check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.olvas('data.json'), self.kiindulo_data, 'hiba esetén nem írhat fájlt')

    def test_elfogadott_osszeg_elteres(self):
        # Otto, 2026. december: a forrás (V31) így adja a sort, el kell fogadni. Az --elfogad csak a
        # megnevezett üzlet összeg-eltérését engedi át (INFO lesz), minden más HIBA marad.
        self.allapot('b9df2f5')
        p = self.parse('okt14_nyers.txt')
        r = run('check.py', p, '--root', self.root, '--elfogad', 'Bazilika', check=False)
        self.assertNotIn('HIBA', r.stdout)
        self.assertRegex(r.stdout, r'INFO .*Bazilika.*elfogadva')
        r = run('apply.py', p, '--root', self.root, '--mod', 'heti', '--datum', '2026. október 14', '--elfogad', 'Bazilika')
        data = json.loads(self.olvas('data.json'))
        self.assertEqual(next(u for u in data['uzletek'] if u['nev'] == 'Bazilika')['osszes'], 15785)
        r = run('apply.py', p, '--root', self.root, '--mod', 'heti', '--datum', '2026. október 14',
                '--elfogad', 'Corvin', check=False)        # más üzlet elfogadása nem engedi át a Bazilikát
        self.assertNotEqual(r.returncode, 0)


class TestJavit(Alap):
    """Részleges javítás: csak a megváltozott üzlet (akár csak néhány sora) kell, a teljes tábla nem."""
    def javit(self, szoveg, *opciok, check=True):
        f = os.path.join(self.root, 'jav.txt')
        with open(f, 'w', encoding='utf-8') as fh:
            fh.write(szoveg)
        out = os.path.join(self.root, 'jav.json')
        run('parse.py', f, '-o', out)
        return run('apply.py', out, '--root', self.root, '--mod', 'javit', *opciok, check=check)

    def uzletek(self):
        return {u['nev']: u for u in json.loads(self.olvas('data.json'))['uzletek']}

    def test_csak_a_szazalek(self):
        self.allapot('43e7260')
        elotte, meta, lev = self.uzletek(), json.loads(self.kiindulo_data)['meta'], json.loads(self.kiindulo_data)['levonasok']
        self.javit('Corvin\nSzázalékos mutató\t99,50%\n')
        utana, d = self.uzletek(), json.loads(self.olvas('data.json'))
        self.assertEqual(utana['Corvin'], {**elotte['Corvin'], 'leltar_pct': 99.5})
        self.assertEqual({n: u for n, u in utana.items() if n != 'Corvin'}, {n: u for n, u in elotte.items() if n != 'Corvin'})
        self.assertEqual((d['meta'], d['levonasok']), (meta, lev))       # a zárás és a levonások maradnak
        self.assertEqual(norm(inline_data(self.olvas('uzlet-riport.html'))), norm(d))

    def test_teljes_blokk_trenddel_es_megjegyzessel(self):
        self.allapot('86a2aac')
        r = self.javit('Törökvész\nSzázalékos mutató\t99,71%\nÖsszes eltérés\t-16 047\nGombóc eltérés\t-14 069\t\t1\t45-ös gombóc\n'
                       'Pasta\t-101\n')
        u = self.uzletek()['Törökvész']
        self.assertEqual((u['osszes'], u['gomboc'], u['pasta']), (-16047, -14069, -101))
        self.assertEqual(u['reszletek']['gomboc'], [{'termek': '45-ös gombóc', 'mennyiseg': 1}])
        self.assertNotIn('pasta', u['megjegyzesek'])                     # a küldött sorban nem volt megjegyzés
        self.assertEqual(u['megjegyzesek']['desseg'], '10 tiramisu')     # a nem küldött sor marad
        self.assertIn('nov:-16047', trend_rows(self.olvas('uzlet-riport.html'))['Törökvész'])
        self.assertIn('Törökvész', r.stdout)
        self.assertRegex(r.stdout, r'-44 944 -> -16 047')

    def test_hibas_osszeg_nem_megy_be(self):
        self.allapot('86a2aac')
        r = self.javit('Corvin\nItal eltérés\t-2 380\n', check=False)    # az összes nem változott vele
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.olvas('data.json'), self.kiindulo_data)

    def test_mas_uzlet_elfogadott_hibaja_nem_akadaly(self):
        self.allapot('43e7260')                     # a Blaha összege itt elfogadottan eltér
        self.javit('Szeged\nSzázalékos mutató\t99,90%\n')

    def test_ismeretlen_vagy_bezart_uzlet(self):
        self.allapot('43e7260')
        for nev in ('Nincsilyen', 'BP PARK'):
            r = self.javit(f'{nev}\nSzázalékos mutató\t99,90%\n', check=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(nev, r.stdout)
        self.assertEqual(self.olvas('data.json'), self.kiindulo_data)


class TestEvvaltas(Alap):
    def lezart_december(self):
        """A novemberi zárásból csinált, lezárt decemberi állapot."""
        self.allapot('43e7260')
        self.p = os.path.join(self.root, 'p.json')
        d = json.loads(self.kiindulo_data)
        with open(self.p, 'w', encoding='utf-8') as fh:
            json.dump({'hu': [{k: v for k, v in u.items() if k not in ('franchise', 'teruletvezeto')} for u in d['uzletek']],
                       'sk': None}, fh, ensure_ascii=False)
        run('apply.py', self.p, '--root', self.root, '--mod', 'honapvaltas', '--honap', '2026. december',
            '--datum', '2026. december 9', '--elfogad', 'Blaha')
        run('apply.py', self.p, '--root', self.root, '--mod', 'zaras', '--elfogad', 'Blaha')

    def januar(self, *opciok, honap='2027. január', check=True):
        return run('apply.py', self.p, '--root', self.root, '--mod', 'honapvaltas', '--honap', honap,
                   '--datum', '2027. január 8', '--elfogad', 'Blaha', check=check)

    def test_januar_uj_trend_a_regi_archivba(self):
        self.lezart_december()
        regi = trend_rows(self.olvas('uzlet-riport.html'))
        self.januar()
        html, d = self.olvas('uzlet-riport.html'), json.loads(self.olvas('data.json'))
        self.assertEqual(d['meta']['honap'], '2027. január')
        self.assertEqual(d['elozo_honapok'][-1]['meta']['honap'], '2026. december')
        self.assertIn('const TREND_EV = 2027;', html)
        self.assertEqual(month_arrays(html), ["const T2026_MONTHS = ['Január'];", "const T2026_KEYS = ['jan'];",
                                              "const T2026_HONAP_KEY = { 'január':'jan' };"])
        uj = trend_rows(html)
        self.assertEqual(set(uj), {u['nev'] for u in d['uzletek']})      # a bezárt üzletek kimaradnak
        self.assertEqual(uj['Miskolc'], '{nev:"Miskolc",jan:-105379,franchise:true}')
        archiv = json.loads(re.search(r'const TREND_ARCHIV = (\{.*?\});', html, re.S).group(1))
        self.assertEqual(list(archiv), ['2026'])
        self.assertEqual(len(archiv['2026']['honapok']), 12)
        self.assertEqual(set(r['nev'] for r in archiv['2026']['sorok']), set(regi))
        self.assertEqual(next(r for r in archiv['2026']['sorok'] if r['nev'] == 'Miskolc')['jul'], -133088)

    def test_januar_utan_heti_es_februar(self):
        self.lezart_december(); self.januar()
        run('apply.py', self.p, '--root', self.root, '--mod', 'heti', '--datum', '2027. január 15', '--elfogad', 'Blaha')
        run('apply.py', self.p, '--root', self.root, '--mod', 'zaras', '--elfogad', 'Blaha')
        self.januar(honap='2027. február')
        self.assertIn('jan:-105379,feb:-105379,franchise:true', trend_rows(self.olvas('uzlet-riport.html'))['Miskolc'])
        self.assertIn("const T2026_KEYS = ['jan','feb'];", self.olvas('uzlet-riport.html'))

    def test_kihagyott_honap_hiba(self):
        self.lezart_december()
        elott = self.olvas('data.json')
        for honap in ('2027. február', '2028. január'):
            self.assertNotEqual(self.januar(honap=honap, check=False).returncode, 0)
        self.assertEqual(self.olvas('data.json'), elott)

    def test_ertekeles_januarban_az_elozo_evbol_is_dolgozik(self):
        self.lezart_december(); self.januar()
        out = run('ertekeles.py', '--root', self.root).stdout
        self.assertRegex(out, r'Tartósan hiányos maradt:.*Oktogon \(\d+/11 hónap\)')
        self.assertIn('Előjelet váltott (december -> január)', out)
        self.assertIn('2026. október -72 062', out)                      # évszámmal, mert két év keveredik


class TestEllenorzesUj(Alap):
    def test_szazalek_nem_illik_az_osszeghez(self):
        self.allapot('43e7260')
        f = os.path.join(self.root, 'j.txt')
        for pct, jelez in (('98,10%', True), ('99,5%', False)):          # Oktogon, 2026. november: -146 179 Ft
            with open(f, 'w', encoding='utf-8') as fh:
                fh.write(f'Oktogon\nSzázalékos mutató\t{pct}\n')
            run('parse.py', f, '-o', f + '.json')
            r = run('check.py', f + '.json', '--root', self.root, '--javit', check=False)
            self.assertEqual('az összeghez' in r.stdout, jelez, r.stdout)

    def test_befagyott_ptg(self):
        self.allapot('86a2aac')                     # 2026. november 12.
        d = json.loads(self.kiindulo_data)
        # Kispest: véletlenül azonos (-1 Ft), de a Fiscat + Cash összegével egyezik -> nem befagyott
        for lista in (d['uzletek'], d['elozo_honapok'][-1]['uzletek']):
            next(u for u in lista if u['nev'] == 'Kispest')['ptg'] = {'osszes': -1, 'fiscat': 0, 'cash': -1}
        with open(os.path.join(self.root, 'data.json'), 'w', encoding='utf-8') as fh:
            json.dump(d, fh, ensure_ascii=False)
        p = os.path.join(self.root, 'p.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'hu': d['uzletek'], 'sk': None}, fh, ensure_ascii=False)
        r = run('check.py', p, '--root', self.root, '--javitas', check=False)
        sor = next(l for l in r.stdout.splitlines() if 'PTG összes' in l)
        for n in ('Dob', 'Károly krt', 'Kazinczy'):
            self.assertIn(n, sor)
        for n in ('Oktogon', 'D1 Buda', 'K1 Westend', 'Kispest'):
            self.assertNotIn(n, sor)


class TestVizIrany(Alap):
    def test_a_megjegyzesben_kiirt_irany_szamit(self):
        # 2026. december 16., Fashion: az ital összesen hiány, de a mentes vízből többlet volt.
        self.allapot('86a2aac')
        f = os.path.join(self.root, 'j.txt')
        with open(f, 'w', encoding='utf-8') as fh:
            fh.write('Fashion\nItal eltérés\t-6 180\t\t\t\t\ttöbblet: 1,5l mentes víz , hiány: Zero 0,5\n'
                     'Corvin\nItal eltérés\t19 710\t\t\t\t\t1# 0,5 Mentes víz\n')
        run('parse.py', f, '-o', f + '.json')
        run('apply.py', f + '.json', '--root', self.root, '--mod', 'javit')
        sor = next(l for l in run('ertekeles.py', '--root', self.root).stdout.splitlines() if 'Naturaqua) a megj' in l)
        tobblet, hiany = sor.split('hiány:')
        self.assertIn('Fashion', tobblet); self.assertNotIn('Fashion', hiany)
        self.assertNotIn('Corvin', sor)                                  # a 0,5-ös más termék


if __name__ == '__main__':
    unittest.main()
