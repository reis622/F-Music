import sys, os, json, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import core
ok = 0
def check(c, m):
    global ok
    assert c, m; ok += 1; print('GEÇTİ', m)
d = tempfile.mkdtemp(); dp = core.Depo(d)
s1 = {'baslik': 'A', 'url': 'u1'}; s2 = {'baslik': 'B', 'url': 'u2'}
check(dp.ayarlar()['eq'] == 'Normal', 'varsayılan ayar')
open(os.path.join(d, 'favoriler.json'), 'w').write('["x", {"url":"u9"}]')
check(dp.oku('favoriler', []) == [{'url': 'u9'}], 'bozuk favori kaydı filtrelenir')
open(os.path.join(d, 'gecmis.json'), 'w').write('{"a":1}')
check(dp.oku('gecmis', []) == [], 'liste olmayan geçmiş -> boş')
dp.gecmise_ekle(s1); dp.gecmise_ekle(s2); dp.gecmise_ekle(s1)
check([x['url'] for x in dp.oku('gecmis', [])] == ['u1', 'u2'], 'geçmiş tekil, en yeni başta')
check(dp.favori_degistir(s1) is True and dp.favori_mi('u1'), 'favori ekle')
check(dp.favori_degistir(s1) is False, 'favori çıkar')
dp.calma_listesi_kaydet('L', [s1, s2]); check(len(dp.calma_listeleri()['L']) == 2, 'çalma listesi kaydet')
dp.calma_listesi_sil('L'); check('L' not in dp.calma_listeleri(), 'çalma listesi sil')
open(os.path.join(d, 'ayarlar.json'), 'w').write('{"ses": 500, "eq": "yok"}')
a = dp.ayarlar(); check(a['ses'] == 100 and a['eq'] == 'Normal', 'geçersiz ayar düzeltilir')
k = core.Kuyruk([s1, s2], 0)
check(k.sonraki() == s2 and k.sonraki() is None and k.indeks == 1, 'kuyruk sonraki')
check(k.onceki() == s1 and k.onceki() == s1, 'kuyruk önceki')
k.siradakine_ekle({'url': 'u3'}); check(k.sarkilar[1]['url'] == 'u3', 'sıradakine ekle')
k.git(2); k.kaldir(0); check(k.mevcut['url'] == 'u2', 'kaldırınca indeks kayar')
lrc = "[00:12.50]Merhaba\n[01:02.00][01:30.00]Nakarat\n[ar:x]\n[00:01]Giriş"
p = core.lrc_ayristir(lrc)
check(p[0] == (1.0, 'Giriş') and p[1] == (12.5, 'Merhaba') and len(p) == 4, 'LRC ayrıştırma')
check(core.aktif_satir(p, 13) == 1 and core.aktif_satir(p, 0) == -1 and core.aktif_satir(p, 99) == 3, 'aktif satır')
lv = core.eq_band_seviyeleri('Bas Güçlendirme', [60, 230, 910, 3600, 14000])
check(lv[0] == 600 and lv[4] < 600, 'EQ bant eşleme')
check(core.eq_band_seviyeleri('Normal', [60, 230]) == [0, 0], 'EQ normal sıfır')
check(all(-1500 <= x <= 1500 for p_ in core.EQ_SIRA for x in core.eq_band_seviyeleri(p_, [60,230,910,3600,14000])), 'EQ sınırlar')
m = tempfile.mkdtemp(); os.mkdir(os.path.join(m, 'sub.mp3'))
for f in ('a.mp3', '.gizli.mp3', 'b.txt', 'c.M4A'): open(os.path.join(m, f), 'w').close()
check([x['baslik'] for x in core.yerel_dosyalar([m, '/yok'])] == ['a', 'c'], 'çevrimdışı tarama (klasör/gizli atlanır)')
check(core.temiz_baslik('Tarkan - Kuzu Kuzu (Official Video)') == 'Tarkan - Kuzu Kuzu', 'başlık temizleme')
check(core.sure_metni(125) == '2:05', 'süre metni')
# v1.2
kq = core.Kuyruk(sinir=3) if 'sinir' in core.Kuyruk.__init__.__code__.co_varnames else None
if kq is not None:
    for i in range(3): kq.ekle({'url': 'q%d' % i})
    check(kq.ekle({'url': 'x'}) is False and len(kq.sarkilar) == 3, 'kuyruk dolu: ekle False')
    check(kq.siradakine_ekle({'url': 'x'}) is False, 'kuyruk dolu: sıradakine False')
dd = tempfile.mkdtemp(); dp_ = core.Depo(dd)
open(os.path.join(dd, 'kuyruk.json'), 'w').write('{"sarkilar":[{"url":"a"}],"indeks":0,"konum":Infinity}')
kk = dp_.kuyruk_oku(); check(kk['konum'] == 0 or kk['konum'] < 1e9, 'kuyruk konum inf korumalı')
open(os.path.join(dd, 'kuyruk.json'), 'w').write('{"sarkilar":[{"url":"a"}],"indeks":0,"konum":NaN}')
kk = dp_.kuyruk_oku(); import math; check(math.isfinite(kk['konum']), 'kuyruk konum NaN korumalı')
dl = core.duz_metin_lrc('bir\n\niki\nüç', 120); pl = core.lrc_ayristir(dl)
check(len(pl) == 3 and pl[0][0] < pl[1][0] < pl[2][0] < 120, 'düz söz -> kayan LRC')
ad = [{'trackName': 'Kuzu Kuzu', 'artistName': 'Başkası Tamamen', 'syncedLyrics': '[00:01]x', 'duration': 200}]
check(core.soz_sec(ad, 'Tarkan', 'Kuzu Kuzu', 200) is None, 'yanlış sanatçı elenir')
ad[0]['artistName'] = 'Tarkan'
check(core.soz_sec(ad, 'Tarkan', 'Kuzu Kuzu', 200) == '[00:01]x', 'doğru sanatçı seçilir')
ad2 = [{'trackName': 'Kuzu Kuzu', 'artistName': 'Tarkan', 'plainLyrics': 'a\nb', 'duration': 200}]
check(core.soz_sec(ad2, 'Tarkan', 'Kuzu Kuzu', 200) == 'a\nb', 'düz söz kabul')
if '--net' in sys.argv:
    r = core.ara('tarkan kuzu kuzu', 5); check(len(r) > 0 and r[0]['url'].startswith('http'), f'YouTube arama ({len(r)} sonuç: {r[0]["baslik"]})')
    try:
        u = core.akis_url(r[0]['url']); check(u.startswith('http'), 'bestaudio akış URL')
    except Exception as e: print('UYARI akış URL alınamadı:', str(e)[:200])
    l = core.soz_bul('Tarkan - Kuzu Kuzu'); print('Söz:', 'bulundu' if l else 'bulunamadı')
    if l: check(len(core.lrc_ayristir(l)) > 5, 'gerçek LRC ayrıştırma')
print(ok, 'kontrol geçti')


def test_gecmis_tekil():
    import tempfile, json as _j, os as _o
    d = tempfile.mkdtemp()
    a = {'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'baslik': 'Never Gonna', 'sanatci': 'Rick'}
    b = {'url': 'https://youtu.be/dQw4w9WgXcQ?t=3', 'baslik': 'Never Gonna (Official Video)', 'sanatci': 'Rick'}
    c = {'url': 'https://www.youtube.com/watch?v=AAAAAAAAAAA', 'baslik': 'Başka', 'sanatci': 'X'}
    e = {'url': 'https://www.youtube.com/watch?v=BBBBBBBBBBB', 'baslik': 'başka', 'sanatci': 'x'}
    with open(_o.path.join(d, 'gecmis.json'), 'w') as f: _j.dump([a, c, b, e, a], f)
    dp_ = core.Depo(d)
    g = dp_.oku('gecmis', [])
    assert len(g) == 2, g
    with open(_o.path.join(d, 'gecmis.json')) as f: assert len(_j.load(f)) == 2   # yüklemede kalıcı temizlik
    dp_.gecmise_ekle(c); dp_.gecmise_ekle(b)
    g = dp_.oku('gecmis', [])
    assert [x['url'] for x in g] == [b['url'], c['url']], g   # tekrar çalınan en üste, tek kayıt
test_gecmis_tekil(); print("OK gecmis tekil")


def test_sik_sanatcilar():
    d = tempfile.mkdtemp(); de = core.Depo(d)
    s1 = {'url': 'https://youtu.be/AAAAAAAAAAA', 'baslik': 'Tarkan - Kuzu Kuzu'}
    s2 = {'url': 'https://youtu.be/BBBBBBBBBBB', 'baslik': 'Tarkan - Şımarık'}
    s3 = {'url': 'https://youtu.be/CCCCCCCCCCC', 'baslik': 'Sezen Aksu - Firuze'}
    for s in (s1, s1, s1, s2, s3, s3, s1):
        de.gecmise_ekle(s)
    assert len(de.oku('gecmis', [])) == 3          # geçmiş tekil
    sk = de.sik_sanatcilar()
    assert [a for a, n, l in sk] == ['Tarkan', 'Sezen Aksu'], sk
    assert sk[0][1] == 5 and sk[0][2][0]['url'] == s1['url']   # sayaç ayrı; çok çalınan önce
    assert de.oku('sayaclar', {})['yt:AAAAAAAAAAA']['n'] == 4
test_sik_sanatcilar(); print("OK sik sanatcilar")


def test_istatistik():
    import datetime as dt, os
    d = tempfile.mkdtemp(); de = core.Depo(d)
    s1 = {'url': 'https://youtu.be/AAAAAAAAAAA', 'baslik': 'Tarkan - Kuzu Kuzu'}
    s2 = {'url': 'https://youtu.be/BBBBBBBBBBB', 'baslik': 'Sezen Aksu - Firuze'}
    simdi = dt.datetime.combine(dt.date(2026, 10, 24), dt.time(21, 30)).timestamp()
    gun = 86400
    # oturum birleştirme: aynı oturum tek kayıt
    de.dinleme_kaydet(s1, 100, 'o1', zaman=simdi - 600); de.dinleme_kaydet(s1, 80, 'o1')
    assert len(de.dinlemeler()) == 1 and de.dinlemeler()[0]['sn'] == 180
    de.dinleme_kaydet(s1, 200, 'o2', zaman=simdi - gun)
    de.dinleme_kaydet(s2, 120, 'o3', zaman=simdi - 2 * gun)
    de.dinleme_kaydet(s2, 10, 'o4', zaman=simdi - 3 * gun)     # <30 sn: çalma sayılmaz
    de.dinleme_kaydet(s2, 300, 'o5', zaman=simdi - 5 * gun)    # seri kopuk
    de.dinleme_kaydet(s1, 60, 'o6', zaman=simdi - 4 * gun)
    assert de.dinleme_kaydet(s1, -5, 'x') is None and de.dinleme_kaydet(s1, float('nan'), 'x') is None
    st = de.istatistik(simdi=simdi)
    assert st['en_sanatci'] == 'Tarkan' and st['en_sanatci_n'] == 3, st
    assert st['en_sarki'] == 'Kuzu Kuzu' and st['en_sarki_n'] == 3
    assert st['bugun_sn'] == 180 and st['seri'] == 3, (st['bugun_sn'], st['seri'])
    assert st['toplam'] == 5 and st['sanatci_sayisi'] == 2
    assert st['gun7'][6] == 180 and st['gun7'][5] == 200 and st['gun7'][1] == 300 and st['gun7'][2] == 60
    assert st['zirve_saat'] in range(24) and len(st['saatler']) == 24
    # hafta: 24 Eki 2026 Cumartesi -> pazartesiden beri (19..24)
    assert st['hafta_sn'] == 180 + 200 + 120 + 10 + 300 + 60
    # bozuk JSON
    with open(de._yol('dinlemeler'), 'w') as f: f.write('[{"t": 1, "sn": 5}, {bozuk')
    assert de.dinlemeler() == [] and de.istatistik()['toplam'] == 0
    with open(de._yol('dinlemeler'), 'w') as f: f.write('[{"t": "x"}, 5, null, {"t": %f, "sn": 60, "a": "A"}]' % simdi)
    assert len(de.dinlemeler()) == 1 and de.istatistik(simdi=simdi)['toplam'] == 1
    de.dinleme_kaydet(s1, 40, 'o9')
    assert len(de.dinlemeler()) == 2
    st0 = core.Depo(tempfile.mkdtemp()).istatistik()
    assert st0['seri'] == 0 and st0['en_sanatci'] == '' and st0['zirve_saat'] == -1
    assert core.sure_kisa(3900) == '1 sa 5 dk' and core.sure_kisa(59) == '0 dk'
test_istatistik(); print("OK istatistik")


def test_soz_senkron():
    L = core.lrc_ayristir('[ti:x]\n[offset:+500]\n[00:01.50][00:10.250]Bir\n[00:05.00]\n[01:02:50]İki\n[00:20.123] Üç ♪ ')
    assert L == [(1.0, 'Bir'), (4.5, ''), (9.75, 'Bir'), (19.623, 'Üç'), (62.0, 'İki')], L
    L2 = core.lrc_ayristir('[offset:-250]\n[00:01.00]a\n[00:02.5]b')
    assert L2 == [(1.25, 'a'), (2.75, 'b')], L2
    # son satır <= konum; uzun satırda kalır, hızdan bağımsız
    S = [(0.0, 'a'), (5.0, 'b'), (30.0, 'c')]
    assert [core.aktif_satir(S, t) for t in (-1, 0, 4.99, 5, 29.9, 30, 999)] == [-1, 0, 0, 1, 1, 2, 2]
    assert core.aktif_satir([], 3) == -1 and core.aktif_satir(S, float('nan')) == -1
    assert core.aktif_satir([(1, 'a'), (1, 'b'), (2, 'c')], 1) == 1
    assert 0 < core.SOZ_ONDE <= 0.2


def test_soz_glif():
    for t, b in (('♪', ''), (' ♪ ♫ ', ''), ('Gül ♫ şen 🎵', 'Gül şen'), ('\ufffd\ue000', ''),
                 ('Çok güzel—“evet”…', 'Çok güzel—“evet”…'), ('ĞÜŞİÖÇ ğüşıöç âîû', 'ĞÜŞİÖÇ ğüşıöç âîû')):
        assert core.soz_temizle(t) == b, (t, core.soz_temizle(t))
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        print('fontTools yok: glif denetimi atlandı'); return
    import glob, os
    yollar = sorted(glob.glob(os.path.join(os.path.dirname(__file__), '..', 'app', 'assets', 'fonts', '*.ttf')))
    yollar = [y for y in yollar if os.path.basename(y) in ('Manrope-Medium.ttf', 'Manrope-Bold.ttf', 'Quicksand-Medium.ttf', 'Quicksand-Bold.ttf')]  # UI fonts only
    assert len(yollar) == 4
    ornek = core.soz_temizle(''.join(chr(o) for o in range(0x20, 0x3000)) + '‘’“”…—♪🎵')
    for y in yollar:
        cm = TTFont(y).getBestCmap()
        eksik = {c for c in ornek if ord(c) not in cm}
        assert not eksik, (os.path.basename(y), ''.join(sorted(eksik))[:40])


def test_sanatci_sarkilari():
    d = tempfile.mkdtemp(); de = core.Depo(d)
    a = {'url': 'https://youtu.be/AAAAAAAAAAA', 'baslik': 'Gülşen - Büyük Hatırın Var'}
    b = {'url': 'https://youtu.be/BBBBBBBBBBB', 'baslik': 'Bangır Bangır', 'kanal': 'Gülşen'}
    c = {'url': 'https://youtu.be/CCCCCCCCCCC', 'baslik': 'Gülşen & Murat Boz - Ne Yaptın'}
    x = {'url': 'https://youtu.be/XXXXXXXXXXX', 'baslik': 'Tarkan - Kuzu Kuzu'}
    eski = {'url': 'https://youtu.be/EEEEEEEEEEE', 'baslik': 'GÜLŞEN - Of Of'}
    de.yaz('gecmis', [eski])                       # 1.3 öncesi: sayaçsız geçmiş
    for s in (a, a, a, b, x, c, dict(a, baslik='Gülşen - Büyük Hatırın Var (Official Video)')):
        de.gecmise_ekle(s)
    de.yaz('favoriler', [{'url': 'https://youtu.be/FFFFFFFFFFF', 'baslik': 'Gülşen - Dinlenmemiş'}])
    l = de.sanatci_sarkilari('Gülşen')
    assert [s['url'][-11:] for s in l][0] == 'AAAAAAAAAAA', l
    assert {s['url'][-11:] for s in l} == {'AAAAAAAAAAA', 'BBBBBBBBBBB', 'CCCCCCCCCCC', 'EEEEEEEEEEE'}, l
    assert len(l) == 4 and de.sanatci_sarkilari('gulsen') == l and de.sanatci_sarkilari('') == []


test_soz_senkron(); print("OK soz senkron")
test_soz_glif(); print("OK soz glif")
test_sanatci_sarkilari(); print("OK sanatci sarkilari")
