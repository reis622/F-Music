# -*- coding: utf-8 -*-
"""Saf Python mantığı: arama, kuyruk, JSON depolama, şarkı sözü. Android'e bağımlı değil."""
__version__ = "1.5.19"

import urllib.error, json, math, os, re, ssl, threading, time, random, urllib.request, urllib.parse

# ---------- SSL: Android'de OpenSSL varsayılan CA yolu yok -> certifi paketini kullan ----------
_SSL = None


def ssl_baglam():
    global _SSL
    if _SSL is None:
        try:
            import certifi
            ca = certifi.where()
            os.environ.setdefault('SSL_CERT_FILE', ca)
            _SSL = ssl.create_default_context(cafile=ca)
        except Exception:
            _SSL = ssl.create_default_context()
    return _SSL


# 1.4.2: Deezer API + Deezer CDN için kalıcı (keep-alive) HTTPS bağlantısı. İş parçacığı başına,
# sunucu başına bir bağlantı (http.client iş parçacığı güvenli değil). Kopan bağlantı (sunucu kapattı,
# ağ değişti) -> yeni bağlantıyla bir kez yeniden denenir. 2xx dışı yanıt -> eski urllib yolu.
import http.client
_KA_YEREL = threading.local()


def _ka_host(host):
    host = (host or '').lower()
    return host == 'api.deezer.com' or host.endswith('.dzcdn.net')


def _ka_sozluk():
    d = getattr(_KA_YEREL, 'b', None)
    if d is None: d = _KA_YEREL.b = {}
    return d


class _KaYonlendir(Exception):
    pass


def _ka_ac(url, zaman_asimi, basliklar):
    u = urllib.parse.urlsplit(url)
    yol = (u.path or '/') + ('?' + u.query if u.query else '')
    d = _ka_sozluk(); anahtar = u.netloc
    for deneme in (0, 1):
        c = d.get(anahtar)
        yeni = c is None
        if yeni:
            c = d[anahtar] = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=zaman_asimi,
                                                          context=ssl_baglam())
        try:
            c.timeout = zaman_asimi
            if c.sock is not None: c.sock.settimeout(zaman_asimi)
            c.request('GET', yol, headers=basliklar)
            r = c.getresponse()
            veri = r.read()
            if r.getheader('Connection', '').lower() == 'close' or r.will_close:
                c.close(); d.pop(anahtar, None)
            if not 200 <= r.status < 300: raise _KaYonlendir(r.status)
            return veri
        except _KaYonlendir:
            raise
        except (http.client.RemoteDisconnected, http.client.BadStatusLine, http.client.CannotSendRequest,
                http.client.ResponseNotReady, http.client.IncompleteRead, ConnectionError, ssl.SSLError, OSError) as e:
            try: c.close()
            except Exception: pass
            d.pop(anahtar, None)
            if deneme or (yeni and isinstance(e, TimeoutError)): raise   # zaman aşımı: süre değişmez
    raise OSError('keep-alive')


def ac(url, zaman_asimi=8, basliklar=None):
    basliklar = basliklar or {'User-Agent': 'Mozilla/5.0'}
    if url.startswith('https://') and _ka_host(urllib.parse.urlsplit(url).hostname):
        try: return _ka_ac(url, zaman_asimi, basliklar)
        except _KaYonlendir: pass   # 3xx/4xx/5xx: urllib aynı davranışı (yönlendirme / HTTPError) korur
    req = urllib.request.Request(url, headers=basliklar)
    with urllib.request.urlopen(req, timeout=zaman_asimi, context=ssl_baglam()) as r:
        return r.read()


# ---------- uygulama içi hata günlüğü ----------
GUNLUK_YOLU = None


def gunluk(*parca):
    """Hataları/zamanlamaları uygulama klasöründeki hata_gunlugu.txt'ye yazar (200 KB sınırı)."""
    satir = time.strftime('%H:%M:%S ') + ' '.join(str(x) for x in parca)
    try: print('[muzik]', satir)
    except Exception: pass
    if not GUNLUK_YOLU: return
    try:
        if os.path.exists(GUNLUK_YOLU) and os.path.getsize(GUNLUK_YOLU) > 200_000:
            os.replace(GUNLUK_YOLU, GUNLUK_YOLU + '.1')
        with open(GUNLUK_YOLU, 'a', encoding='utf-8') as f:
            f.write(satir + '\n')
    except Exception:
        pass

KUYRUK_SINIR = 300   # kuyruk üst sınırı (çalınmış eskiler kırpılır)
AUDIO_EXT = ('.mp3', '.m4a', '.aac', '.ogg', '.opus', '.flac', '.wav', '.webm')

# Hz -> dB kazanç. Android Equalizer bantlarına en yakın frekansa eşlenir.
EQ_PRESETLERI = {
    "Normal": {},
    "Bas Güçlendirme": {60: 6, 230: 3},
    "Tiz": {3600: 4, 14000: 6},
    "Vokal": {230: -3, 910: 2, 3600: 5, 14000: -1},
    "Rock": {60: 5, 230: 2, 910: -2, 3600: 3, 14000: 4},
    "Pop": {60: -1, 230: 3, 910: 3, 3600: 4, 14000: -1},
    "Klasik": {60: 3, 910: -2, 14000: 3},
    "Elektronik": {60: 6, 910: -2, 14000: 4},
}
BASS_BOOST = {"Bas Güçlendirme": 800, "Elektronik": 600, "Rock": 300}
EQ_SIRA = list(EQ_PRESETLERI)


def eq_band_seviyeleri(preset, merkezler_hz, min_mb=-1500, max_mb=1500):
    """Her Android bandı için millibel seviyesi.
    Preset noktaları arasında log-frekansta doğrusal interpolasyon; uç noktaların dışında
    kazanç bir oktav içinde 0'a iner (ör. bas preset'i tiz bantlara dokunmaz)."""
    import math
    p = sorted((float(f), float(g)) for f, g in EQ_PRESETLERI.get(preset, {}).items())
    out = []
    for m in merkezler_hz:
        m = max(float(m or 1), 1.0)
        if not p:
            out.append(0); continue
        lm = math.log2(m)
        noktalar = [(math.log2(f), g) for f, g in p]
        if lm <= noktalar[0][0]:
            x0, g0 = noktalar[0]
            g = g0 if x0 <= math.log2(120) else g0 * max(0.0, 1 - (x0 - lm))
        elif lm >= noktalar[-1][0]:
            g = noktalar[-1][1] if noktalar[-1][0] >= math.log2(10000) else noktalar[-1][1] * max(0.0, 1 - (lm - noktalar[-1][0]))
        else:
            for (x0, g0), (x1, g1) in zip(noktalar, noktalar[1:]):
                if x0 <= lm <= x1:
                    g = g0 + (g1 - g0) * (lm - x0) / (x1 - x0); break
        out.append(int(max(min_mb, min(max_mb, round(g * 100)))))
    return out


def _norm(t):
    import unicodedata
    t = unicodedata.normalize('NFKD', str(t or '').casefold())
    t = ''.join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r'\((official|lyrics?|audio|video|hd|4k|resmi)[^)]*\)|\[[^\]]*\]', ' ', t)
    return re.sub(r'[^0-9a-z]+', ' ', t).strip()


# 1.4.5 (tb145): ek yalnızca BİTİŞİK ('EminemMusic') ya da açık '- Topic' / 'VEVO' / 'Official' ise atılır;
# ayrı sözcük ' TV' / ' Music' ('Duman TV', 'DJ Music') korunur — kitaplıkta çıplak ad varsa sanatci_birlestir birleştirir.
_SANATCI_EK = re.compile(r'(?:\s*-\s*topic|\s*vevo|\s+official|\s+resmi|(?<=[a-zçğıöşü0-9])(?:Music|Müzik|TV|Records|Official|Resmi))$')
_SANATCI_EK_I = re.compile(r'(?:\s*-\s*topic|\s*vevo|\s+official)$', re.I)
_AYRIK_EK = re.compile(r' (?:music|muzik|tv|records)$')


def sanatci_temiz(ad):
    """1.4.5: 'EminemMusic' / 'EminemVEVO' / 'Eminem - Topic' -> 'Eminem'; 'Duman TV' / 'DJ Music' olduğu gibi kalır
    (yalnızca sanatçı gruplama; söz/Deezer eşlemesinde KULLANILMAZ)."""
    ad = str(ad or '').strip()
    while True:
        y = _SANATCI_EK_I.sub('', _SANATCI_EK.sub('', ad)).strip()
        if y == ad or len(y) < 2: return ad
        ad = y


def sanatci_norm(ad):
    """1.4.5: sanatçı gruplama anahtarı: ekler atılır, büyük/küçük harf ve Türkçe ı/i farkı yok."""
    return _norm(sanatci_temiz(ad).replace('ı', 'i').replace('I', 'i'))


def sanatci_birlestir(anahtarlar):
    """{anahtar: hedef}: ayrı sözcük ' tv'/' music' eki yalnızca çıplak ad kitaplıkta ZATEN varsa atılır ('duman tv' -> 'duman')."""
    a = set(anahtarlar); out = {}
    for k in a:
        y = _AYRIK_EK.sub('', k)
        out[k] = y if y != k and len(y) >= 2 and y in a else k
    return out


def sarki_anahtarlari(s):
    """Tekilleştirme anahtarları: YouTube kimliği/bağlantı ve normalize başlık+sanatçı."""
    k = set()
    u = str(s.get('url') or s.get('id') or '')
    m = re.search(r'(?:v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})', u)
    if m: k.add('yt:' + m.group(1))
    elif re.fullmatch(r'[A-Za-z0-9_-]{11}', u): k.add('yt:' + u)
    elif u: k.add('u:' + u.split('#')[0].rstrip('/'))
    b = _norm(s.get('baslik') or s.get('title'))
    if b: k.add('t:' + b + '|' + _norm(s.get('sanatci') or s.get('artist')))
    return k


def tekillestir(lst):
    """Sırayı koruyarak (ilk = en yeni) yinelenenleri at."""
    gor, out = set(), []
    for x in lst:
        k = sarki_anahtarlari(x)
        if k & gor: continue
        gor |= k; out.append(x)
    return out


HIZLAR = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)


class Depo:
    """JSON tabanlı kalıcı veri (ayarlar, favoriler, geçmiş, listeler)."""
    def __init__(self, klasor):
        self.klasor = klasor
        os.makedirs(klasor, exist_ok=True)
        self._kilit = threading.Lock()
        self._gecmis_temizle()

    def _gecmis_temizle(self):
        """Yüklemede eski yinelenen geçmiş kayıtlarını kalıcı olarak temizle."""
        try:
            with open(self._yol('gecmis'), encoding='utf-8') as f: ham = json.load(f)
            if isinstance(ham, list):
                tem = tekillestir([x for x in ham if isinstance(x, dict) and x.get('url')])
                if len(tem) != len(ham): self.yaz('gecmis', tem)
        except Exception:
            pass

    def _yol(self, ad):
        return os.path.join(self.klasor, ad + '.json')

    def oku(self, ad, varsayilan):
        try:
            with open(self._yol(ad), encoding='utf-8') as f:
                v = json.load(f)
            if type(v) is not type(varsayilan):
                return varsayilan
            if isinstance(v, list):
                v = [x for x in v if isinstance(x, dict) and x.get('url')] if ad in ('favoriler', 'gecmis', 'kuyruk') else v
                if ad == 'gecmis': v = tekillestir(v)
            return v
        except Exception:
            return varsayilan

    def yaz(self, ad, veri):
        with self._kilit:
            tmp = self._yol(ad) + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(veri, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self._yol(ad))

    # yardımcılar
    HIZLAR = HIZLAR
    AYAR_VARSAYILAN = {"ses": 100, "sessiz": False, "eq": "Normal", "radyo": True,
                       "soz_rengi": "Altın Gümüş", "son_aramalar": [],
                       "hiz": 1.0, "soz_yazi": "Manrope", "ipucu_goruldu": False, "tema": "B",
                       "normalize": True, "onerme": [], "onerme_sanatci": []}

    @staticmethod
    def _bool(v, vars_):
        if isinstance(v, bool): return v
        if isinstance(v, (int, float)): return bool(v)
        if isinstance(v, str):
            t = v.strip().lower()
            if t in ('true', '1', 'evet', 'yes', 'on', 'açık'): return True
            if t in ('false', '0', 'hayir', 'hayır', 'no', 'off', 'kapalı', ''): return False
        return vars_

    def ayarlar(self):
        """Her alan tip-güvenli; bozuk/elle düzenlenmiş dosya asla çöktürmez."""
        a = dict(self.AYAR_VARSAYILAN)
        ham = self.oku('ayarlar', {})
        if not isinstance(ham, dict): ham = {}
        try:
            v = ham.get('ses', 100)
            if isinstance(v, bool): v = 100
            v = int(float(str(v).strip().rstrip('%'))) if v is not None else 100
            a['ses'] = max(0, min(100, v))
        except Exception:
            a['ses'] = 100
        a['sessiz'] = self._bool(ham.get('sessiz'), False)
        a['radyo'] = self._bool(ham.get('radyo'), True)
        a['tekrar'] = self._bool(ham.get('tekrar'), False)   # 1.4.0: tek şarkı tekrar
        eq = ham.get('eq')
        a['eq'] = eq if isinstance(eq, str) and eq in EQ_PRESETLERI else 'Normal'
        sr = ham.get('soz_rengi')
        a['soz_rengi'] = sr if isinstance(sr, str) and sr else 'Altın Gümüş'
        try:
            hz = float(ham.get('hiz', 1.0))
            a['hiz'] = hz if hz in HIZLAR else 1.0
        except Exception:
            a['hiz'] = 1.0
        sy = ham.get('soz_yazi')
        a['soz_yazi'] = sy if isinstance(sy, str) and sy else 'Manrope'
        a['ipucu_goruldu'] = self._bool(ham.get('ipucu_goruldu'), False)
        sa = ham.get('son_aramalar')
        a['son_aramalar'] = arama_tekil(sa)[:SON_ARAMA_SINIR] if isinstance(sa, list) else []
        tm = ham.get('tema')
        a['tema'] = tm if tm in ('A', 'B', 'C', 'D', 'E', 'F', 'G') else 'B'
        ag = ham.get('ara_gizli')
        a['ara_gizli'] = [x for x in ag if isinstance(x, str)][:500] if isinstance(ag, list) else []
        a['normalize'] = self._bool(ham.get('normalize'), True)
        om = ham.get('onerme')
        a['onerme'] = [{'url': x['url'], 'baslik': str(x.get('baslik', '')), 'kanal': str(x.get('kanal', ''))}
                       for x in om if isinstance(x, dict) and isinstance(x.get('url'), str)][:ONERME_SINIR] if isinstance(om, list) else []
        osa = ham.get('onerme_sanatci')
        a['onerme_sanatci'] = [x for x in osa if isinstance(x, str) and x.strip()][:ONERME_SINIR] if isinstance(osa, list) else []
        return a

    # ---------- 'Bunu önerme': öneri / Senin için / radyo'dan küresel gizleme ----------
    def onerme_ekle(self, sarki, sanatci=False):
        a = self.ayarlar()
        lst = [x for x in a['onerme'] if x['url'] != sarki.get('url')]
        lst.insert(0, {'url': sarki.get('url', ''), 'baslik': sarki.get('baslik', ''), 'kanal': sarki.get('kanal', '')})
        sl = a['onerme_sanatci']
        if sanatci:
            sn = baslik_ayir(sarki.get('baslik', ''), sarki.get('kanal', ''))[0]
            if sn and _norm(sn) not in {_norm(x) for x in sl}: sl = [sn] + sl
        self.ayar_yaz(onerme=lst[:ONERME_SINIR], onerme_sanatci=sl[:ONERME_SINIR])

    def onerme_kaldir(self, url=None, sanatci=None):
        a = self.ayarlar()
        lst = [x for x in a['onerme'] if x['url'] != url] if url else a['onerme']
        sl = [x for x in a['onerme_sanatci'] if _norm(x) != _norm(sanatci)] if sanatci else a['onerme_sanatci']
        self.ayar_yaz(onerme=lst, onerme_sanatci=sl)

    def onerilmez_mi(self, sarki, a=None):
        return onerilmez(sarki, *(lambda a: (a['onerme'], a['onerme_sanatci']))(a or self.ayarlar()))

    def onerme_suz(self, lst):
        a = self.ayarlar()
        return [x for x in lst if not onerilmez(x, a['onerme'], a['onerme_sanatci'])]

    # ---------- akıllı karışık: liste bitene dek tekrar yok; durum kalıcı ----------
    def karisik_sirala(self, lst, rng=None):
        """Aynı liste için önce henüz çalınmamışlar; hepsi çalındıysa tur sıfırlanır."""
        d = self.oku('karisik', {})
        if not isinstance(d, dict): d = {}
        k = liste_anahtari(lst)
        calinan = set(d.get(k) or []) if isinstance(d.get(k), list) else set()
        urller = {x.get('url') for x in lst}
        if urller <= calinan: calinan = set()
        sira = akilli_karistir(lst, calinan, rng)
        d = {kk: v for kk, v in d.items() if kk != k and isinstance(v, list)}
        d[k] = sorted(calinan & urller)
        if len(d) > 30: d = dict(list(d.items())[-30:])
        self.yaz('karisik', d)
        return sira, k

    def karisik_calindi(self, k, url):
        d = self.oku('karisik', {})
        if not isinstance(d, dict) or not isinstance(d.get(k), list) or url in d[k]: return
        d[k].append(url); self.yaz('karisik', d)

    def ayar_yaz(self, **degisen):
        a = self.ayarlar(); a.update(degisen); self.yaz('ayarlar', a); return a

    def arama_ekle(self, sorgu):
        sorgu = ' '.join((sorgu or '').split())
        if not sorgu: return
        lst = arama_tekil([sorgu] + list(self.ayarlar().get('son_aramalar') or []))
        self.ayar_yaz(son_aramalar=lst[:SON_ARAMA_SINIR])

    def son_aramalar(self):
        """Tekil (büyük/küçük harf duyarsız), en yeni önce, en çok SON_ARAMA_SINIR arama."""
        return arama_tekil(self.ayarlar().get('son_aramalar') or [])[:SON_ARAMA_SINIR]

    def arama_sil(self, sorgu):
        k = arama_anahtar(sorgu)
        self.ayar_yaz(son_aramalar=[x for x in self.son_aramalar() if arama_anahtar(x) != k])

    def aramalari_temizle(self):
        self.ayar_yaz(son_aramalar=[])

    def ara_gizli(self):
        return set(self.ayarlar().get('ara_gizli') or [])

    def ara_gizle(self, *urller):
        """Arama panelindeki 'son çalınanlar' satırını gizle (geçmiş/istatistik silinmez)."""
        g = [u for u in (self.ayarlar().get('ara_gizli') or []) if u not in urller]
        self.ayar_yaz(ara_gizli=(list(u for u in urller if u) + g)[:500])

    def kuyruk_oku(self):
        """{'sarkilar': [...], 'indeks': int, 'konum': float}; eski liste biçimi de okunur."""
        try:
            with open(self._yol('kuyruk'), encoding='utf-8') as f:
                v = json.load(f)
        except Exception:
            v = None
        if isinstance(v, list):
            v = {'sarkilar': v, 'indeks': -1, 'konum': 0}
        if not isinstance(v, dict): v = {}
        sarkilar = [x for x in (v.get('sarkilar') or []) if isinstance(x, dict) and isinstance(x.get('url'), str)] \
            if isinstance(v.get('sarkilar'), list) else []
        try: i = int(v.get('indeks', -1))
        except Exception: i = -1
        if not (0 <= i < len(sarkilar)): i = -1 if not sarkilar else min(max(i, -1), len(sarkilar) - 1)
        try: k = max(0.0, float(v.get('konum', 0) or 0))
        except Exception: k = 0.0
        if not math.isfinite(k): k = 0.0
        try: su = max(0.0, float(v.get('sure', 0) or 0))
        except Exception: su = 0.0
        if not math.isfinite(su): su = 0.0
        return {'sarkilar': sarkilar[-KUYRUK_SINIR:], 'indeks': i if len(sarkilar) <= KUYRUK_SINIR else max(-1, i - (len(sarkilar) - KUYRUK_SINIR)), 'konum': k,
                'sure': su, 'calan': v.get('calan') if isinstance(v.get('calan'), dict) and isinstance(v['calan'].get('url'), str) else None}

    def kuyruk_yaz(self, kuyruk, konum=0.0, sure=0.0, calan=None):
        self.yaz('kuyruk', {'sarkilar': kuyruk.sarkilar, 'indeks': kuyruk.indeks, 'konum': round(float(konum or 0), 1),
                            'sure': round(float(sure or 0), 1), 'calan': calan})

    def listeye_ekle(self, ad, sarki, en_basa=False, limit=None, tekil=True):
        lst = self.oku(ad, [])
        if tekil:
            if ad == 'gecmis':
                ks = sarki_anahtarlari(sarki)
                lst = [x for x in lst if not (sarki_anahtarlari(x) & ks)]
            else:
                lst = [x for x in lst if x.get('url') != sarki.get('url')]
        if en_basa: lst.insert(0, sarki)
        else: lst.append(sarki)
        if limit: lst = lst[:limit]
        self.yaz(ad, lst)
        return lst

    def favori_mi(self, url):
        return any(x.get('url') == url for x in self.oku('favoriler', []))

    def favori_degistir(self, sarki):
        lst = self.oku('favoriler', [])
        if any(x.get('url') == sarki.get('url') for x in lst):
            lst = [x for x in lst if x.get('url') != sarki.get('url')]; self.yaz('favoriler', lst); return False
        lst.append(sarki); self.yaz('favoriler', lst); return True

    def dinleme_say(self, sarki):
        """Çalma sayacı (tekilleştirilmiş geçmişten ayrı): anahtar -> {s: şarkı, n: adet, t: son}."""
        ks = sorted(sarki_anahtarlari(sarki))
        if not ks: return 0
        d = self.oku('sayaclar', {})
        anahtar = next((k for k in ks if k in d), None) or next((k for k in ks if k.startswith(('yt:', 'u:'))), ks[0])
        e = d.get(anahtar) if isinstance(d.get(anahtar), dict) else {'n': 0}
        e['n'] = int(e.get('n', 0)) + 1; e['s'] = dict(sarki); e['t'] = time.time()
        d[anahtar] = e
        if len(d) > 2000:
            d = dict(sorted(d.items(), key=lambda kv: kv[1].get('t', 0), reverse=True)[:1500])
        self.yaz('sayaclar', d)
        return e['n']

    def sanatci_adlari(self):
        """Dinlenen/geçmişteki/favori sanatçı adları (çok çalınan önce) — otomatik tamamlama için."""
        say = {}
        for e in self.oku('sayaclar', {}).values():
            if isinstance(e, dict) and isinstance(e.get('s'), dict):
                x = e['s']
                a = (baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))[0] or x.get('sanatci') or '').strip()
                if a: a = sanatci_temiz(a); say[a] = say.get(a, 0) + int(e.get('n', 1) or 1) + 1
        for kaynak in ('gecmis', 'favoriler'):
            for e in self.oku(kaynak, []):
                if isinstance(e, dict):
                    a, _ = baslik_ayir(e.get('baslik', ''), e.get('kanal', ''))
                    if a: a = sanatci_temiz(a); say[a] = say.get(a, 0) + 1
        tek, out = set(), []
        bir = sanatci_birlestir(sanatci_norm(a) for a in say)
        for a, _ in sorted(say.items(), key=lambda x: -x[1]):
            k = bir.get(sanatci_norm(a))
            if k and k not in tek: tek.add(k); out.append(a)
        return out[:200]

    def sik_sanatcilar(self, n=12, en_az=2):
        """[(sanatçı, toplam çalma, [şarkılar (çok çalınan önce)])] — çalma sayısına göre."""
        gr = {}
        for e in self.oku('sayaclar', {}).values():
            if not isinstance(e, dict) or not isinstance(e.get('s'), dict): continue
            s = e['s']
            ad = (baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))[0] or s.get('sanatci') or '').strip()
            if not ad: continue
            ad = sanatci_temiz(ad); k = sanatci_norm(ad)
            g = gr.setdefault(k, {'ad': ad, 'n': 0, 'l': []})
            g['n'] += int(e.get('n', 0)); g['l'].append((int(e.get('n', 0)), e.get('t', 0), s))
        for k, h in sanatci_birlestir(list(gr)).items():   # 'Duman TV' grubu kitaplıktaki 'Duman'a katılır
            if h != k: g = gr.pop(k); gr[h]['n'] += g['n']; gr[h]['l'] += g['l']
        out = [(g['ad'], g['n'], [x[2] for x in sorted(g['l'], key=lambda x: (-x[0], -x[1]))])
               for g in gr.values() if g['n'] >= en_az]
        out.sort(key=lambda x: (-x[1], x[0].casefold()))
        return out[:n]

    # ---------- dinleme istatistikleri ----------
    DINLEME_SINIR = 20000

    def dinlemeler(self):
        """Geçerli kayıtlar: {t: başlangıç epoch, sn: dinlenen sn, a: sanatçı, b: başlık, k: anahtar, o: oturum}."""
        out = []
        for x in self.oku('dinlemeler', []):
            try:
                if not isinstance(x, dict): continue
                t = float(x.get('t')); sn = float(x.get('sn', 0))
                if not (math.isfinite(t) and math.isfinite(sn)) or t <= 0 or sn < 0: continue
                out.append({'t': t, 'sn': min(sn, 6 * 3600), 'a': str(x.get('a') or ''), 'b': str(x.get('b') or ''),
                            'k': str(x.get('k') or ''), 'o': str(x.get('o') or '')})
            except Exception:
                continue
        return out

    def dinleme_kaydet(self, sarki, saniye, oturum=None, zaman=None):
        """Gerçek dinlenen saniyeyi ekler; aynı oturumun son kaydına toplanır."""
        try: saniye = float(saniye)
        except Exception: return None
        if not math.isfinite(saniye) or saniye <= 0 or not isinstance(sarki, dict): return None
        lst = self.dinlemeler()
        oturum = str(oturum or '')
        if oturum and lst and lst[-1]['o'] == oturum:
            lst[-1]['sn'] = round(lst[-1]['sn'] + saniye, 1)
        else:
            a, b = baslik_ayir(sarki.get('baslik', ''), sarki.get('kanal', ''))
            ks = sorted(sarki_anahtarlari(sarki))
            k = next((x for x in ks if x.startswith(('yt:', 'u:'))), ks[0] if ks else '')
            lst.append({'t': float(zaman if zaman is not None else time.time() - saniye), 'sn': round(saniye, 1),
                        'a': (a or sarki.get('sanatci') or '').strip(), 'b': (b or sarki.get('baslik') or '').strip(),
                        'k': k, 'o': oturum})
        self.yaz('dinlemeler', lst[-self.DINLEME_SINIR:])
        return lst[-1]

    def istatistik(self, simdi=None, en_az_sn=30):
        """Özet sözlük: en çok sanatçı/şarkı, bugün/hafta süre, seri, saat dağılımı, toplam, 7 gün."""
        import datetime as _dt
        simdi = time.time() if simdi is None else simdi
        lst = self.dinlemeler()
        bugun = _dt.date.fromtimestamp(simdi)
        hafta_bas = bugun - _dt.timedelta(days=bugun.weekday())
        saat = [0.0] * 24; gun7 = [0.0] * 7; gunler = set()
        sanat, sarki = {}, {}
        bugun_sn = hafta_sn = 0.0; adet = 0
        for x in lst:
            d = _dt.datetime.fromtimestamp(x['t']); g = d.date(); sn = x['sn']
            if g == bugun: bugun_sn += sn
            if hafta_bas <= g <= bugun: hafta_sn += sn
            fark = (bugun - g).days
            if 0 <= fark < 7: gun7[6 - fark] += sn
            saat[d.hour] += sn
            if sn >= en_az_sn:
                adet += 1; gunler.add(g)
                if x['a']:
                    k = _norm(x['a']); e = sanat.setdefault(k, [x['a'], 0, 0.0]); e[1] += 1; e[2] += sn
                kk = x['k'] or _norm(x['b'] + '|' + x['a'])
                e = sarki.setdefault(kk, [x['b'], x['a'], 0, 0.0]); e[2] += 1; e[3] += sn
        seri = 0; g = bugun if bugun in gunler else bugun - _dt.timedelta(days=1)
        while g in gunler: seri += 1; g -= _dt.timedelta(days=1)
        en_s = max(sanat.values(), key=lambda e: (e[1], e[2]), default=None)
        en_k = max(sarki.values(), key=lambda e: (e[2], e[3]), default=None)
        return {'en_sanatci': en_s[0] if en_s else '', 'en_sanatci_n': en_s[1] if en_s else 0,
                'en_sarki': en_k[0] if en_k else '', 'en_sarki_sanatci': en_k[1] if en_k else '',
                'en_sarki_n': en_k[2] if en_k else 0,
                'bugun_sn': bugun_sn, 'hafta_sn': hafta_sn, 'seri': seri, 'saatler': saat,
                'zirve_saat': max(range(24), key=lambda h: saat[h]) if any(saat) else -1,
                'toplam': adet, 'sanatci_sayisi': len(sanat), 'gun7': gun7,
                'gun7_etiket': [(bugun - _dt.timedelta(days=6 - i)).weekday() for i in range(7)]}

    def sanatci_sarkilari(self, ad):
        """Kullanıcının GERÇEKTEN dinlediği (sayaç + geçmiş) o sanatçıya ait tüm şarkılar, tekil;
        çok çalınan önce, sonra en yeni. İnternetten getirme yok."""
        hedef = sanatci_norm(ad)
        if not hedef: return []

        def eslesir(s):
            a = (baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))[0] or s.get('sanatci') or s.get('kanal') or '')
            k = sanatci_norm(a)
            if k == hedef or _AYRIK_EK.sub('', k) == hedef: return True
            parca = re.split(r'\s*(?:,|&|\+|\bve\b|\bfeat\.?|\bft\.?|\bx\b)\s*', a, flags=re.I)
            return any(sanatci_norm(p) == hedef for p in parca if p)

        aday = []   # (çalma, zaman, şarkı)
        for e in self.oku('sayaclar', {}).values():
            if isinstance(e, dict) and isinstance(e.get('s'), dict) and eslesir(e['s']):
                aday.append((int(e.get('n', 0) or 0), float(e.get('t', 0) or 0), e['s']))
        gecmis = self.oku('gecmis', [])
        for i, s in enumerate(gecmis):
            if eslesir(s): aday.append((1, -i, s))   # geçmiş en yeni başta
        aday.sort(key=lambda x: (-x[0], -x[1]))
        out, gor = [], set()
        for n, t, s in aday:
            ks = sarki_anahtarlari(s)
            if ks & gor: continue
            gor |= ks; out.append(dict(s))
        return out

    def gecmis_sanatcilar(self):
        """1.4.5 Geçmiş sekmesi: her sanatçı bir kez -> [(ad, çalma, şarkı sayısı)], en son dinlenen önce."""
        sik = {sanatci_norm(a): (a, n) for a, n, _ in self.sik_sanatcilar(n=10 ** 6, en_az=0)}
        out, gor = [], set()
        for s in self.oku('gecmis', []):
            if not isinstance(s, dict): continue
            a = (baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))[0] or s.get('sanatci') or '').strip()
            k = sanatci_norm(a); k = _AYRIK_EK.sub('', k) if _AYRIK_EK.sub('', k) in sik else k
            if not k or k in gor: continue
            gor.add(k); ad, n = sik.get(k, (sanatci_temiz(a), 0))
            out.append((ad, n, len(self.sanatci_sarkilari(ad))))
        return out

    def gecmise_ekle(self, sarki):
        try: self.dinleme_say(sarki)
        except Exception: pass
        return self.listeye_ekle('gecmis', sarki, en_basa=True, limit=100)

    def calma_listeleri(self):
        d = self.oku('listeler', {})
        return {str(k): [x for x in v if isinstance(x, dict) and isinstance(x.get('url'), str)] for k, v in d.items() if isinstance(v, list)}

    def calma_listesi_kaydet(self, isim, sarkilar):
        d = self.calma_listeleri(); d[isim] = list(sarkilar); self.yaz('listeler', d)

    def calma_listesi_sil(self, isim):
        d = self.calma_listeleri(); d.pop(isim, None); self.yaz('listeler', d)


class Kuyruk:
    def __init__(self, sarkilar=None, indeks=-1, sinir=None):
        self.sinir = sinir or KUYRUK_SINIR
        self.sarkilar = list(sarkilar or [])
        self.indeks = indeks if -1 <= indeks < len(self.sarkilar) else -1
        self.calan_silindi = False
        self._kirp()

    @property
    def mevcut(self):
        return self.sarkilar[self.indeks] if 0 <= self.indeks < len(self.sarkilar) and not self.calan_silindi else None

    @property
    def vurgu(self):
        """Listede vurgulanacak satır (çalan silindiyse yok)."""
        return -1 if self.calan_silindi else self.indeks

    def _kirp(self):
        fazla = len(self.sarkilar) - self.sinir
        if fazla <= 0: return
        # önce çalınmış (indeksin gerisindeki) şarkıları at
        at = min(fazla, max(0, self.indeks))
        if at:
            del self.sarkilar[:at]; self.indeks -= at; fazla -= at
        if fazla > 0:
            del self.sarkilar[len(self.sarkilar) - fazla:]
            if self.indeks >= len(self.sarkilar): self.indeks = len(self.sarkilar) - 1

    def yer_var(self):
        """Eklemeye yer var mı (çalınmış eskiler atılabiliyorsa evet)."""
        return len(self.sarkilar) - max(0, self.indeks) < self.sinir

    def ekle(self, s):
        if not self.yer_var(): return False
        self.sarkilar.append(s); self._kirp(); return True

    def siradakine_ekle(self, s):
        if not self.yer_var(): return False
        self.sarkilar.insert(self.indeks + 1, s); self._kirp(); return True

    def degistir(self, sarkilar, indeks=0):
        self.sarkilar = list(sarkilar); self.indeks = indeks if sarkilar else -1
        self.calan_silindi = False
        if len(self.sarkilar) > self.sinir:
            bas = max(0, min(self.indeks, len(self.sarkilar) - self.sinir))
            self.sarkilar = self.sarkilar[bas:bas + self.sinir]; self.indeks -= bas

    def sonraki(self):
        if self.indeks + 1 < len(self.sarkilar):
            self.indeks += 1; self.calan_silindi = False; return self.mevcut
        return None

    def onceki(self):
        if self.calan_silindi:
            self.calan_silindi = False
            if 0 <= self.indeks < len(self.sarkilar): return self.mevcut
        if self.indeks > 0:
            self.indeks -= 1; return self.mevcut
        return self.mevcut

    def git(self, i):
        if 0 <= i < len(self.sarkilar):
            self.indeks = i; self.calan_silindi = False; return self.mevcut

    def kaldir(self, i):
        if 0 <= i < len(self.sarkilar):
            self.sarkilar.pop(i)
            if i < self.indeks:
                self.indeks -= 1
            elif i == self.indeks:
                # çalan şarkı silindi: çalma sürer, "sonraki" silinenin yerine gelen şarkıyı çalar
                self.indeks -= 1; self.calan_silindi = True if self.indeks >= -1 else False
                if self.indeks < 0:
                    self.indeks = -1
            if not self.sarkilar:
                self.indeks = -1; self.calan_silindi = False

    def tasi(self, i, j):
        """Sürükle-bırak: i'deki şarkıyı j'ye taşı; çalanın indeksi korunur."""
        n = len(self.sarkilar)
        if not (0 <= i < n) or n == 0: return False
        j = max(0, min(n - 1, j))
        if i == j: return False
        x = self.sarkilar.pop(i); self.sarkilar.insert(j, x)
        k = self.indeks
        if k == i: self.indeks = j
        elif i < k <= j: self.indeks = k - 1
        elif j <= k < i: self.indeks = k + 1
        return True

    def siradakine_tasi(self, i):
        """Sıradaki çal: i'yi çalanın hemen arkasına al."""
        return self.tasi(i, self.indeks + 1 if i > self.indeks else self.indeks)

    def temizle(self):
        self.sarkilar = []; self.indeks = -1; self.calan_silindi = False

    def kalan(self):
        return max(0, len(self.sarkilar) - self.indeks - 1)


# ---------- YouTube ----------
def _ydl(opts):
    import yt_dlp
    base = {'quiet': True, 'no_warnings': True, 'noprogress': True, 'socket_timeout': 15}
    base.update(opts)
    return yt_dlp.YoutubeDL(base)


def sure_metni(sn, bos="?"):
    """1.4.2: TEK süre biçimi (oynatıcı, arama, kuyruk, bildirim): en yakın saniyeye yuvarlar
    (263.9 sn -> 4:24; önceden kesiliyordu -> oynatıcıda 4:23, aramada 4:24)."""
    try: sn = int(round(float(sn or 0)))
    except Exception: sn = 0
    if sn <= 0: return bos
    s, d = sn // 3600, (sn % 3600) // 60
    return f"{s}:{d:02d}:{sn % 60:02d}" if s else f"{d}:{sn % 60:02d}"


def ara(sorgu, adet=10):
    with _ydl({'extract_flat': True}) as y:
        info = y.extract_info(f"ytsearch{adet}:{sorgu}", download=False)
    out = []
    for e in info.get('entries') or []:
        if not e or not e.get('id'): continue
        out.append({'baslik': e.get('title') or 'Başlıksız',
                    'url': e.get('url') if str(e.get('url', '')).startswith('http') else f"https://www.youtube.com/watch?v={e['id']}",
                    'kanal': e.get('channel') or e.get('uploader') or '',
                    'sure': int(e.get('duration') or 0), 'id': e['id']})
    return out


AKIS_OPTS = {
    'format': 'bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio/best',
    'noplaylist': True, 'skip_download': True, 'socket_timeout': 10,
    'extract_flat': False, 'check_formats': False, 'lazy_playlist': True,
    'cachedir': False, 'writesubtitles': False, 'writeautomaticsub': False,
    'getcomments': False, 'retries': 2, 'extractor_retries': 1,
    # 1.4.2: TEK hızlı istemci (JS/imza yok, m4a verir). Birden çok istemci her biri için
    # ayrı ağ isteği demekti (~1.24 sn -> ~0.57 sn). Başarısızsa _coz yedek istemcilere düşer.
    # 1.5.16: android_vr artık googlevideo'da 403 veriyor (yt-dlp 2026.08.19 varsayılandan çıkardı) -> birincil
    # istemci visionos. visionos oynatma adresi için izleme sayfasını İSTER (player_skip: webpage ile
    # 'Sign in to confirm you're not a bot' dönüyor), bu yüzden player_skip burada YOK; yalnız
    # AKIS_SAYFASIZ listesindeki istemciler için _ydl_akis ekler.
    'extractor_args': {'youtube': {'player_client': ['visionos'],
                                   'skip': ['dash', 'hls', 'translated_subs']}},
}
_AKIS_ONBELLEK = {}      # url -> (akis, son_kullanma)
_AKIS_KILIT = threading.Lock()
_AKIS_SURUYOR = {}       # url -> threading.Event (aynı adresi iki kez çözme)
_YDL = threading.local()   # YoutubeDL iş parçacığı güvenli DEĞİL: her iş parçacığına ayrı örnek
_AKIS_ADAY = {}          # url -> [(akis, user_agent, ext, format_id)] (oynatma hatasında sıradaki denenir)
AKIS_BEKLE = 15          # sn: aynı adresin süren çözümünü en fazla bu kadar bekle
# Hızlı istemciler başarısızsa: JS gerektirmeyen diğer istemciler (webpage/configs atlanmaz)
# 1.5.16: visionos başa eklendi: diğer istemciler (SABR) adres vermeyince yt-dlp varsayılanına düşmek ~3 sn
# kaybettiriyordu; visionos'un adresleri aynı çözümde gelir. android_vr bilerek YOK (403).
AKIS_YEDEK_ISTEMCI = ['visionos', 'android', 'ios', 'tv_simply', 'web_music', 'mweb']
AKIS_SAYFASIZ = ('android', 'android_vr')   # bunlar izleme sayfası/JS olmadan çalışır; visionos çalışmaz
AKIS_BOZUK_ISTEMCI = re.compile(r'[?&]c=ANDROID_VR(?:&|$)')   # googlevideo 403 verir: önbellekten de at


def _expire(akis):
    m = re.search(r'[?&]expire=(\d+)', akis or '')
    if m: return int(m.group(1)) - 300
    return time.time() + 3 * 3600


AKIS_HIZLI_ISTEMCI = ['visionos', 'android']   # tek tek denenir; son başarılı olan önce (yapışkan)
_HIZLI_SIRA = list(AKIS_HIZLI_ISTEMCI)


def _ydl_akis(istemci='visionos'):
    """İş parçacığı + istemci başına tek YoutubeDL örneği (yeniden oluşturmak telefonda ~1 sn; paylaşmak yarış yaratır)."""
    d = getattr(_YDL, 'd', None)
    if d is None: d = _YDL.d = {}
    y = d.get(istemci)
    if y is None:
        o = dict(AKIS_OPTS); ea = dict(o['extractor_args']['youtube']); ea['player_client'] = [istemci]
        if istemci in AKIS_SAYFASIZ: ea['player_skip'] = ['webpage', 'configs', 'js']   # hızlı yol (sayfa indirilmez)
        o['extractor_args'] = {'youtube': ea}
        y = d[istemci] = _ydl(o)
    return y


def isit():
    """Uygulama açılışında arka planda: yt_dlp içe aktarımı + örnek oluşturma (ilk çalma gecikmesini keser)."""
    def is_():
        t0 = time.time()
        try:
            import yt_dlp  # noqa: F401
            _ydl(dict(AKIS_OPTS))
            gunluk('isinma %.2f sn' % (time.time() - t0))
        except Exception as e:
            gunluk('isinma hata', e)
    threading.Thread(target=is_, daemon=True, name='isit').start()


def akis_aralik(akis):
    """1.5.16b: visionos (googlevideo) adresleri Range başlığı OLMADAN istenince ~30 KB/s'e kısılır;
    Android MediaPlayer ilk isteği Range başlığı olmadan yapar -> hazırlık 12 sn sınırını aşar, her şarkı bekler.
    Adrese &range=0-(clen-1) eklenince başlıksız istek de tam hızda gelir; sonraki Range başlıklı istekler
    (ileri/geri sarma, parça parça indirme) yine 206 döner. Yalnız googlevideo + bilinen clen + range yoksa."""
    try:
        if not isinstance(akis, str) or not akis.startswith(('http://', 'https://')): return akis
        p = urllib.parse.urlsplit(akis)
        h = (p.hostname or '').lower()
        if not (h == 'googlevideo.com' or h.endswith('.googlevideo.com')): return akis
        q = urllib.parse.parse_qs(p.query)
        if 'range' in q: return akis
        clen = (q.get('clen') or [''])[0]
        if not clen.isdigit() or int(clen) <= 0: return akis
        return akis + ('&' if p.query else '?') + 'range=0-%d' % (int(clen) - 1)
    except Exception:
        return akis


def akis_adaylari(info):
    """yt-dlp bilgisinden çalınabilir adaylar: seçilen, m4a sesler, diğer sesler, 18 (birleşik mp4)."""
    out, gor = [], set()
    ust_ua = (info.get('http_headers') or {}).get('User-Agent', '')

    def ek(f):
        u = f.get('url')
        if not u or str(f.get('protocol') or 'https').split('+')[0] not in ('https', 'http'): return
        if u in gor: return
        gor.add(u)
        u = akis_aralik(u)   # 1.5.16b: Range başlıksız istekte kısılma olmasın
        ua = (f.get('http_headers') or {}).get('User-Agent') or ust_ua
        out.append((u, ua, f.get('ext') or '', str(f.get('format_id') or '')))
    if info.get('url'): ek(info)
    fs = [f for f in (info.get('formats') or []) if isinstance(f, dict)]
    ses = [f for f in fs if f.get('vcodec') in ('none', None) and f.get('acodec') not in ('none', None)]
    abr = lambda f: -_sayi(f.get('abr') or f.get('tbr'))
    for f in sorted([f for f in ses if f.get('ext') == 'm4a'], key=abr) + \
            sorted([f for f in ses if f.get('ext') != 'm4a'], key=abr) + \
            [f for f in fs if str(f.get('format_id')) == '18']:
        ek(f)
    return out[:5]


def akis_onbellekte(url):
    with _AKIS_KILIT:
        v = _AKIS_ONBELLEK.get(url)
    return bool(v and v[1] > time.time())


def akis_secenekleri(url):
    """Çözülmüş adaylar [(akis, ua, ext, fid)]; yoksa []."""
    with _AKIS_KILIT:
        return list(_AKIS_ADAY.get(url) or [])


def akis_ua(url, akis):
    for a in akis_secenekleri(url):
        if a[0] == akis: return a[1]
    return ''


def _coz(url, yedek=False):
    if not yedek:
        for ist in list(_HIZLI_SIRA):
            try:
                info = _ydl_akis(ist).extract_info(url, download=False, process=True)
                if _HIZLI_SIRA[0] != ist:   # yapışkan: bu oturumda çalışan istemci önce denensin
                    _HIZLI_SIRA.remove(ist); _HIZLI_SIRA.insert(0, ist)
                return info
            except Exception as e:
                gunluk('akis hızlı istemci hata', ist, str(e)[:80])
    o = dict(AKIS_OPTS)
    o['extractor_args'] = {'youtube': {'player_client': list(AKIS_YEDEK_ISTEMCI),
                                       'skip': ['dash', 'hls', 'translated_subs']}}
    try:
        with _ydl(o) as y:
            return y.extract_info(url, download=False)
    except Exception as e:
        gunluk('akis yedek istemci hata, varsayılan:', e)
        o.pop('extractor_args', None)
        with _ydl(o) as y:
            return y.extract_info(url, download=False)


def akis_url(url, cozucu=None, yedek=False):
    """Çalınabilir bestaudio URL'si; süresine göre önbelleklenir, eşzamanlı istekler birleştirilir.
    yedek=True: hızlı istemcileri atla (önceki adres çalınamadı)."""
    if os.path.exists(url): return url
    while True:
        with _AKIS_KILIT:
            v = _AKIS_ONBELLEK.get(url)
            if v and AKIS_BOZUK_ISTEMCI.search(v[0]):   # 1.5.16: eski android_vr adresi (403) yeniden kullanılmaz
                _AKIS_ONBELLEK.pop(url, None); _AKIS_ADAY.pop(url, None); _AKIS_DISKTEN.discard(url); v = None
            if v and v[1] > time.time() and not yedek: return v[0]
            ev = _AKIS_SURUYOR.get(url)
            if ev is None:
                ev = threading.Event(); _AKIS_SURUYOR[url] = ev; sahip = True
            else:
                sahip = False
        if not sahip:
            ev.wait(AKIS_BEKLE)
            with _AKIS_KILIT:
                v = _AKIS_ONBELLEK.get(url)
            if v and v[1] > time.time() and not yedek: return v[0]   # yedek isteyen kendi çözümünü yapar
            if url in _AKIS_SURUYOR: raise RuntimeError('akış çözümü zaman aşımı')
            continue
        t0 = time.time()
        try:
            if cozucu:
                akis = cozucu(url); adaylar = [(akis, '', '', '')] if akis else []
            else:
                info = _coz(url, yedek)
                adaylar = akis_adaylari(info)
                akis = adaylar[0][0] if adaylar else (
                    info.get('url') or ((info.get('requested_formats') or [{}])[0].get('url')))
            akis = akis_aralik(akis)
            if not akis: raise RuntimeError('akış adresi yok')
            with _AKIS_KILIT:
                _AKIS_ONBELLEK[url] = (akis, min(_expire(akis), time.time() + AKIS_DISK_TTL))
                _AKIS_ADAY[url] = adaylar or [(akis, '', '', '')]
                _AKIS_DISKTEN.discard(url)
                if len(_AKIS_ONBELLEK) > 80:
                    for k in sorted(_AKIS_ONBELLEK, key=lambda k: _AKIS_ONBELLEK[k][1])[:20]:
                        _AKIS_ONBELLEK.pop(k, None); _AKIS_ADAY.pop(k, None)
            gunluk('akis %.2f sn' % (time.time() - t0), url[-11:], len(adaylar), 'aday')
            akis_disk_yaz()
            return akis
        finally:
            with _AKIS_KILIT:
                _AKIS_SURUYOR.pop(url, None)
            ev.set()


def akis_unut(url):
    with _AKIS_KILIT:
        _AKIS_ONBELLEK.pop(url, None); _AKIS_ADAY.pop(url, None); _AKIS_DISKTEN.discard(url)
    akis_disk_yaz()


# ---------- 1.4.0: akış adresi disk önbelleği (expire parametresi / en çok 4 sa) ----------
AKIS_DISK_TTL = 4 * 3600
_AKIS_DISK = {'yol': None}
_AKIS_DISKTEN = set()     # önceki oturumdan diskten gelen adresler


def akis_disk_ayarla(klasor):
    """Disk önbelleğini bağla; geçerli kayıtları belleğe yükle. Yüklenen sayı döner."""
    yol = os.path.join(klasor, 'akis_onbellek.json'); _AKIS_DISK['yol'] = yol
    try:
        with open(yol, encoding='utf-8') as f: ham = json.load(f)
    except Exception: ham = {}
    simdi = time.time(); n = 0
    with _AKIS_KILIT:
        for url, v in (ham if isinstance(ham, dict) else {}).items():
            try:
                akis, bitis, adaylar = v[0], float(v[1]), [tuple(a) for a in (v[2] or [])]
                # 1.5.16b: önceki oturumdan kalan (range'siz) googlevideo adresleri de düzeltilir
                akis = akis_aralik(akis)
                adaylar = [(akis_aralik(a[0]),) + tuple(a[1:]) if a else a for a in adaylar]
            except Exception: continue
            if AKIS_BOZUK_ISTEMCI.search(akis or ''): continue   # 1.5.16: eski android_vr adresleri (403) yüklenmez
            bitis = min(bitis, _expire(akis) if 'expire=' in akis else bitis)   # 5 dk pay
            if bitis > simdi and url not in _AKIS_ONBELLEK:
                _AKIS_ONBELLEK[url] = (akis, bitis); _AKIS_ADAY[url] = adaylar or [(akis, '', '', '')]
                _AKIS_DISKTEN.add(url); n += 1
    return n


def akis_disk_yaz():
    yol = _AKIS_DISK.get('yol')
    if not yol: return
    simdi = time.time()
    with _AKIS_KILIT:
        veri = {u: [v[0], v[1], [list(a) for a in _AKIS_ADAY.get(u) or []]]
                for u, v in _AKIS_ONBELLEK.items() if v[1] > simdi}
    try:
        tmp = yol + '.tmp.%d' % threading.get_ident()
        with open(tmp, 'w', encoding='utf-8') as f: json.dump(veri, f)
        os.replace(tmp, yol)
    except Exception as e: gunluk('akis disk hata', e)


def akis_diskten(url):
    with _AKIS_KILIT: return url in _AKIS_DISKTEN


class OnCozHavuzu:
    """Düşük öncelikli arka plan çözümü: 2 işçi, öncelik (0 = sıradaki şarkı, 1 = arama sonucu),
    yeni aramada eski aramanın bekleyen işleri iptal, istek başlangıçları arası >= ARALIK sn."""
    ISCI, ARALIK = 2, 0.6

    def __init__(self, cozucu=None):
        import heapq
        self._hq = heapq; self._q = []; self._kosul = threading.Condition()
        self._sira = 0; self.arama_nesli = 0; self._son = 0.0
        self.cozucu = cozucu; self._isciler = []

    def _baslat(self):
        while len(self._isciler) < self.ISCI:
            t = threading.Thread(target=self._dongu, daemon=True, name='onCoz%d' % len(self._isciler))
            self._isciler.append(t); t.start()

    def ekle(self, url, oncelik=1, nesil=None):
        if not url or os.path.exists(url) or akis_onbellekte(url): return False
        with self._kosul:
            self._sira += 1
            self._hq.heappush(self._q, (oncelik, self._sira, url, nesil))
            self._kosul.notify()
        self._baslat(); return True

    def ekle_is(self, anahtar, is_, oncelik=1, nesil=None):
        """URL yerine iş: (anahtar ile tekil) — Senin için satırlarının eşleme + akış ön çözümü."""
        with self._kosul:
            if any(x[2] == anahtar for x in self._q): return False
            self._isler = getattr(self, '_isler', {}); self._isler[anahtar] = is_
            self._sira += 1
            self._hq.heappush(self._q, (oncelik, self._sira, anahtar, nesil))
            self._kosul.notify()
        self._baslat(); return True

    def arama(self, urller, adet=4):
        """Yeni arama: önceki aramanın bekleyen işleri iptal; ilk `adet` sonuç sıraya."""
        with self._kosul:
            self.arama_nesli += 1; n = self.arama_nesli
            self._q = [x for x in self._q if x[3] is None]; self._hq.heapify(self._q)
        out = []
        for u in list(urller)[:adet]:
            if str(u).startswith('dz:'):
                with _DZ_KILIT: sat = _DZ_SATIR.get(u)
                if sat and self.ekle_is(u, lambda sat=sat: dz_on_coz(sat), 1, n): out.append(u)
            elif self.ekle(u, 1, n): out.append(u)
        return out

    def bekleyen(self):
        with self._kosul: return [x[2] for x in sorted(self._q)]

    def _dongu(self):
        while True:
            with self._kosul:
                while not self._q: self._kosul.wait()
                onc, _, url, nesil = self._hq.heappop(self._q)
                if nesil is not None and nesil != self.arama_nesli: continue
                bekle = self._son + self.ARALIK - time.time()
                self._son = max(time.time(), self._son + self.ARALIK)
            if bekle > 0: time.sleep(bekle)
            is_ = getattr(self, '_isler', {}).pop(url, None)
            if is_ is None and akis_onbellekte(url): continue
            try: is_() if is_ else (self.cozucu or akis_url)(url)
            except Exception as e: gunluk('on_coz hata', e)


ON_COZ = OnCozHavuzu()


def on_coz(url):
    """Arka planda (sıradaki şarkı için) akış adresini önceden çöz."""
    ON_COZ.ekle(url, 0)   # sıradaki şarkı: arama ön çözümünden önce


def ilgili_sarki(sarki, haric=(), gizli=None):
    """Radyo modu: benzer bir şarkı bul. Önce sanatçı+parça 'mix', sonra yalnızca sanatçı denenir."""
    sanatci, parca = baslik_ayir(sarki.get('baslik', ''), sarki.get('kanal', ''))
    haric = set(haric)
    for sorgu in (f"{sanatci} {parca} mix", f"{sanatci} şarkıları", f"{parca} benzeri"):
        sorgu = sorgu.strip()
        if len(sorgu) < 3: continue
        try: sonuc = ara(sorgu, 15)
        except Exception: continue
        aday = [s for s in sonuc if s['url'] not in haric and s['url'] != sarki.get('url')
                and (not s.get('sure') or 60 <= s['sure'] <= 900) and not (gizli and gizli(s))]
        if aday:
            return random.choice(aday[:5])
    return None


SON_ARAMA_SINIR = 6     # saklanan/gösterilen son arama
SON_SARKI_SINIR = 5     # arama panelinde gösterilen son çalınan şarkı


def arama_anahtar(x):
    """Türkçe uyumlu, büyük/küçük harf ve boşluk duyarsız anahtar ('Gülşen' == 'gülşen', 'İzmir' == 'izmir')."""
    x = ' '.join((x or '').split()).replace('İ', 'i').replace('I', 'ı')
    return x.lower()


def arama_tekil(lst):
    out, gor = [], set()
    for x in lst or ():
        if not isinstance(x, str): continue
        x = ' '.join(x.split()); k = arama_anahtar(x)
        if k and k not in gor:
            gor.add(k); out.append(x)
    return out


def oneri_birlestir(q, yerel, uzak, n=8):
    """Yerel adlar (sanatçı/geçmiş) + uzak öneriler: önekle eşleşen yereller önce, sonra içerenler,
    sonra uzak öneriler; büyük/küçük harf duyarsız tekilleştirilir."""
    ql = (q or '').strip().lower()
    if not ql: return []
    on, ic, out, gor = [], [], [], set()
    for a in yerel or ():
        al = (a or '').lower()
        if not al: continue
        if al.startswith(ql) or any(p.startswith(ql) for p in al.split()): on.append(a)
        elif ql in al: ic.append(a)
    for a in on + ic + list(uzak or ()):
        k = (a or '').strip().lower()
        if k and k not in gor:
            gor.add(k); out.append(a.strip())
    return out[:n]


def oneri_ayristir(metin):
    """Google suggest yanıtı -> öneri listesi. client=youtube (JSONP: window.google.ac.h([...]))
    ve client=firefox (düz JSON) biçimlerini okur. Varlık adı (ör. 'Eminem') varsa onu da öne alır."""
    metin = (metin or '').strip()
    if not metin: return []
    i, j = metin.find('('), metin.rfind(')')
    if not metin.startswith('[') and i >= 0 and j > i:
        metin = metin[i + 1:j]
    try: v = json.loads(metin)
    except Exception: return []
    if not (isinstance(v, list) and len(v) > 1 and isinstance(v[1], list)): return []
    out, gor = [], set()

    def ekle(x):
        x = (x or '').strip()
        if x and x.lower() not in gor:
            gor.add(x.lower()); out.append(x)
    for x in v[1]:
        if isinstance(x, str): ekle(x)
        elif isinstance(x, list) and x and isinstance(x[0], str):
            ad = x[3].get('zao') if len(x) > 3 and isinstance(x[3], dict) else None
            if isinstance(ad, str) and ad.lower() == x[0].lower(): ekle(ad)   # düzgün yazım: 'Eminem'
            else: ekle(x[0])
    return out[:8]


def oneriler(sorgu, zaman_asimi=4):
    """YouTube otomatik tamamlama önerileri (suggestqueries, client=youtube, ds=yt). Ağ yoksa []."""
    sorgu = (sorgu or '').strip()
    if not sorgu: return []
    for istemci in ('youtube', 'firefox'):
        try:
            u = 'https://suggestqueries.google.com/complete/search?' + urllib.parse.urlencode(
                {'client': istemci, 'ds': 'yt', 'hl': 'tr', 'ie': 'utf-8', 'oe': 'utf-8', 'q': sorgu})
            ham = ac(u, zaman_asimi)
            try: metin = ham.decode('utf-8')
            except UnicodeDecodeError: metin = ham.decode('iso-8859-9', 'replace')
            r = oneri_ayristir(metin)
            if r: return r
        except Exception:
            continue
    return []


def indir(url, klasor, ffmpeg_var=False, ilerleme=None):
    os.makedirs(klasor, exist_ok=True)
    opts = {'outtmpl': os.path.join(klasor, '%(title)s.%(ext)s'), 'restrictfilenames': False}
    if ffmpeg_var:
        opts.update({'format': 'bestaudio/best', 'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}]})
    else:
        opts['format'] = 'bestaudio[ext=m4a]/bestaudio'
    if ilerleme:
        opts['progress_hooks'] = [ilerleme]
    with _ydl(opts) as y:
        info = y.extract_info(url, download=True)
        yol = y.prepare_filename(info)
    if ffmpeg_var: yol = os.path.splitext(yol)[0] + '.mp3'
    return yol


ATLA_KLASOR = {'android', '.thumbnails', 'cache', '.cache', 'thumbnails'}


def yerel_dosyalar(klasorler, derinlik=6, sinir=3000):
    """Klasörleri alt klasörleriyle birlikte tara (gizli/Android klasörleri atlanır)."""
    out, gorulen = [], set()
    for kok in klasorler:
        try: kok = os.path.realpath(kok)
        except Exception: continue
        if not os.path.isdir(kok): continue
        taban = kok.rstrip(os.sep).count(os.sep)
        for yol, dirs, files in os.walk(kok):
            dirs[:] = sorted([d for d in dirs if not d.startswith('.') and d.lower() not in ATLA_KLASOR],
                             key=str.lower) if yol.count(os.sep) - taban < derinlik else []
            for ad in sorted(files, key=str.lower):
                if ad.startswith('.') or not ad.lower().endswith(AUDIO_EXT): continue
                tam = os.path.join(yol, ad)
                if tam in gorulen: continue
                gorulen.add(tam)
                ust = os.path.basename(yol)
                out.append({'baslik': os.path.splitext(ad)[0], 'url': tam, 'kanal': ust, 'sure': 0, 'yerel': True})
                if len(out) >= sinir: return out
    return out


# ---------- Şarkı sözü ----------
_LRC = re.compile(r'\[(\d+):(\d+(?:[.:]\d+)?)\]')


_OFFSET = re.compile(r'\[offset:\s*([+-]?\d+)\s*\]', re.I)


def lrc_ayristir(metin):
    """LRC -> [(saniye, satir)] sıralı. [offset:±ms] uygulanır (pozitif = sözler erken)."""
    out = []
    ofs = 0.0
    m = _OFFSET.search(metin or '')
    if m:
        try: ofs = int(m.group(1)) / 1000.0
        except Exception: ofs = 0.0
    for satir in (metin or '').splitlines():
        zamanlar = _LRC.findall(satir)
        if not zamanlar: continue
        yazi = soz_temizle(_LRC.sub('', satir))
        for dk, sn in zamanlar:
            out.append((max(0.0, int(dk) * 60 + float(sn.replace(':', '.')) - ofs), yazi))
    out.sort(key=lambda x: x[0])
    return out


# 1.5.4: 15 söz yazı tipinin + Roboto ORTAK glifleri (fontTools ile çıkarıldı)
_SOZ_GLIF = frozenset(' !"#$%&\'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~\xa0¡¢£¤¥¦§¨©ª«¬\xad®¯°±²³´¶·¸¹º»¼½¾¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿĀāĂăĄąĆćĈĉĊċČčĎďĐđĒēĖėĘęĚěĜĝĞğĠġĢģĤĥĦħĨĩĪīĮįİıĴĵĶķĹĺĻļĽľŁłŃńŅņŇňŌōŐőŒœŔŕŖŗŘřŚśŜŝŞşŠšŢţŤťŦŧŨũŪūŬŭŮůŰűŲųŴŵŶŷŸŹźŻżŽžȘș‘’‚“”„–—…•€')


def soz_temizle(t):
    """Söz satırını gömülü yazı tiplerinin (Latin + Türkçe) çizebileceği karakterlere indirger.
    ♪/emoji/semboller/özel alan karakterleri atılır; yalnızca boşluk kalırsa '' döner (boş ara satır)."""
    import unicodedata
    out = []
    for ch in unicodedata.normalize('NFC', t or ''):
        o = ord(ch)
        if ch in '\t\u00a0\u3000': out.append(' '); continue
        if o < 0x20 or 0x7f <= o < 0xa0: continue
        if ch in _SOZ_GLIF:
            out.append(ch); continue
        if 0x300 <= o <= 0x36f: continue          # birleşmemiş aksan
        cat = unicodedata.category(ch)
        if cat.startswith('L'):
            b = unicodedata.normalize('NFKD', ch).encode('ascii', 'ignore').decode()
            if b: out.append(b)
            continue
        if cat in ('Zs',): out.append(' ')
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


SOZ_ONDE = 0.05   # sn (GERÇEK zaman): 10 Hz yoklamanın ortalama gecikmesini dengeler; arayüz hızla çarpar (medya = gerçek × hız)
SOZ_SURE_TOL = 2.0   # sn: senkron söz yalnızca LRCLIB süresi gerçek süreye bu kadar yakınsa kullanılır


def aktif_satir(satirlar, zaman):
    """Zamanı <= konum olan SON satır (LRC zamanları medya zamanıdır; hızla çarpılmaz)."""
    import bisect
    if not satirlar or zaman != zaman: return -1
    return bisect.bisect_right([t for t, _ in satirlar], zaman) - 1


_GURULTU = (r'official\s+(music\s+)?video|official\s+audio|official|music\s+video|lyric\s+video|'
            r'lyrics?|video\s*clip|videoclip|klip|audio|hd|hq|4k|remastered|visualizer|şarkı\s+sözleri')


def temiz_baslik(b):
    """Başlıktaki parantezli/köşeli ekleri ve tam kelime gürültüleri temizler (kelime içlerine dokunmaz)."""
    b = b or ''
    b = re.sub(r'\([^)]*\)|\[[^\]]*\]', '', b)   # (Official Video), [HD], (feat. X) ...
    b = re.sub(r'\|.*$', '', b)
    b = re.sub(r'(?<!\w)(' + _GURULTU + r')(?!\w)', '', b, flags=re.I)
    b = re.sub(r'\s+', ' ', b).strip(' -–—_.,')
    return b


def _kanal_temiz(k):
    k = re.sub(r'\s*-\s*Topic$', '', k or '', flags=re.I)
    k = re.sub(r'(VEVO|Official|Resmi)$', '', k.strip(), flags=re.I).strip()
    k2 = re.sub(r'\s*(Music|Müzik|Muzik|TV)$', '', k, flags=re.I).strip()   # 1.5.14: 'EminemMusic' -> 'Eminem'
    return k2 if len(k2) >= 3 else k


def baslik_ayir(baslik, kanal=''):
    """'Sanatçı - Parça' biçimini ayır; yoksa sanatçı = temizlenmiş kanal adı."""
    t = temiz_baslik(baslik)
    for ayrac in (' - ', ' – ', ' — ', ' | '):
        if ayrac in t:
            sol, sag = t.split(ayrac, 1)
            if sol.strip() and sag.strip():
                return sol.strip(), sag.strip()
    return _kanal_temiz(kanal), t


def _benzer(a, b):
    import difflib
    a = re.sub(r'[^\w ]', '', (a or '').lower()); b = re.sub(r'[^\w ]', '', (b or '').lower())
    if not a or not b: return 0.0
    if a in b or b in a: return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _sayi(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else 0.0
    except Exception:
        return 0.0


def _ham_parca(baslik):
    return re.sub(r'[^\w]', '', _ham_parca_metin(baslik).lower())


def _ham_parca_metin(baslik):
    """Başlığın parça kısmı, parantezli asıl ad korunarak ('(All Night)' kalır, '(Official Video)' gider)."""
    t = re.split(r'\s[-–—|]\s', baslik or '', maxsplit=1)[-1]
    t = re.sub(r'[\(\[][^\)\]]*(official|video|audio|lyric|hd|4k|remaster|klip|visuali[sz]er|music)[^\)\]]*[\)\]]', '', t, flags=re.I)
    t = re.sub(r'\s+(feat\.?|ft\.?)\s+.*$', '', t, flags=re.I)
    return re.sub(r'\s+', ' ', t).strip()


def soz_sec(adaylar, sanatci, parca, sure, duz_kabul=True, tam_baslik=None):
    """LRCLIB sonuçlarından en uygununu seç. Senkron öncelikli; duz_kabul ise düz metin de olur.
    Sanatçı biliniyor ve benzerliği < 0,5 ise aday elenir (yanlış sanatçı)."""
    en, en_puan = None, 0.0
    for e in adaylar or []:
        if not isinstance(e, dict): continue
        sync, duz = e.get('syncedLyrics'), e.get('plainLyrics')
        if not sync and not (duz_kabul and duz): continue
        pb = _benzer(parca, e.get('trackName'))
        if pb < 0.55: continue
        p = pb * 2
        if tam_baslik and _ham_parca(tam_baslik) == re.sub(r'[^\w]', '', (e.get('trackName') or '').lower()):
            p += 0.3     # 1.4.8: aynı süreli adaylar arasında başlığı birebir tutan (Lionel Richie '(All Night)')
        if sanatci:
            sb = max(_benzer(sanatci, e.get('artistName')),
                     _benzer(sanatci, (e.get('artistName') or '') + ' ' + (e.get('trackName') or '')) * 0.8)
            if sb < 0.5: continue
            p += sb
        else:
            p += 0.5
        d = _sayi(e.get('duration')); su = _sayi(sure)
        if su and d:
            fark = abs(d - su)
            if fark > 15: continue
            p += 1.0 - fark / 15
            if fark > SOZ_SURE_TOL: sync = None    # başka sürüm: zamanlama yanlış olur -> yalnız düz metin
        elif su:
            sync = None    # LRC süresi bilinmiyor: zamanlama doğrulanamaz -> normal (düz) söz
        if sync and su and not lrc_sureye_sigar(sync, su): sync = None   # 1.4.8: zamanlama süreyi aşıyor
        if not sync and not (duz_kabul and (duz or e.get('syncedLyrics'))): continue
        if sync: p += 0.6
        if p > en_puan:
            en, en_puan = (sync or duz or lrc_duz(e.get('syncedLyrics'))), p
            if sync and d: LRC_SURE[sync] = d
    if not en or en_puan < 1.6: return None
    return en


ENSTRUMANTAL = '[enstrumantal]'   # 1.4.8: LRCLIB 'instrumental' işaretli parça (söz yok, 'Söz bulunamadı' değil)


LRC_SURE = {}   # 1.4.8: senkron söz metni -> LRCLIB'deki kayıt süresi (hizalama referansı seçmek için)

# ---- 1.4.8: söz hizalama (video girişi/skeç yüzünden sözlerin erken akması) ----
HIZA_ADIM = 0.02          # sn; SesZarf.ADIM ile aynı
HIZA_PENCERELER, HIZA_REF_UZ, HIZA_ARA = (20.0, 35.0, 50.0), 30.0, 140.0
HIZA_REF_SN = 85.0   # referanstan çözülen süre
HIZA_YUKSELT = 0.5   # düz->senkron geri yükseltmede kabul edilen en büyük kaydırma (sn)
HIZA_MIN_GUVEN = 0.4
HIZA_BELIRGIN = 0.97
HIZA_UYUM = 0.3   # sn; iki pencerenin kaydırma farkı sınırı
ZARF_BANT = 3          # SesZarf: her 20 ms adımda alçak/orta/yüksek bant log-RMS (iç içe)
ZARF_CIKAR = None         # platform: f(akis_url, ua, max_sn) -> [log-RMS], 20 ms adım (Android: SesZarf.java)


def _artis(z):
    return [max(0.0, z[i + 1] - z[i]) for i in range(len(z) - 1)]


def _kor(a, b, k, adim=1):
    """a[k:k+len(b)] ile b'nin normalize çapraz ilintisi (adim: seyreltme)."""
    n = len(b)
    xs = a[k:k + n:adim]; ys = b[::adim]
    m = min(len(xs), len(ys))
    if m < 10: return -1.0
    xs = xs[:m]; ys = ys[:m]
    mx = sum(xs) / m; my = sum(ys) / m
    sxy = sxx = syy = 0.0
    for x, y in zip(xs, ys):
        x -= mx; y -= my; sxy += x * y; sxx += x * x; syy += y * y
    return sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else -1.0


def _pencere_hizala(p, r, i0, n):
    """r[i0:i0+n] parçasını p içinde ara -> (kaydırma_örnek, ilinti, 0,5 sn'den uzak ikinci tepenin ilintisi).
    Kaba arama 5'li blok toplamlarıyla, sonra ±10 örnek ince arama. (İç içe bantlı zarfta da çalışır.)"""
    q = r[i0:i0 + n]
    if len(q) < 250 or len(p) < len(q): return None, -1.0, -1.0
    kaba = 5
    blok = lambda z: [sum(z[i:i + kaba]) for i in range(0, len(z) - kaba + 1, kaba)]
    pc, qc = blok(p), blok(q)
    cs = [(_kor(pc, qc, k), k * kaba) for k in range(0, len(pc) - len(qc) + 1)]
    if not cs: return None, -1.0, -1.0
    en_c, en_k = max(cs)
    ikinci = max([cc for cc, k in cs if abs(k - en_k) > n // 60] or [-1.0])   # pencerenin 1/60'ı = 0,5 sn
    k0, en_c = en_k, -2.0
    for k in range(max(0, k0 - 2 * kaba), min(len(p) - len(q), k0 + 2 * kaba) + 1):
        cc = _kor(p, q, k)
        if cc > en_c: en_k, en_c = k, cc
    return en_k - i0, en_c, ikinci


def _bant_artis(z, b):
    """İç içe b bantlı zarfın her bandında pozitif fark (yine iç içe)."""
    return [max(0.0, z[i + b] - z[i]) for i in range(len(z) - b)]


def zarf_hizala(oynanan, ref, adim=HIZA_ADIM, bant=1):
    """Enerji zarflarından kaydırma: oynanan_zaman = ref_zaman + ofs. -> (ofs_sn, güven) ya da (None, güven).
    Ref'in HIZA_PENCERELER başlangıçlı üç penceresi ayrı ayrı aranır; en az ikisi güvenli (≥HIZA_MIN_GUVEN),
    tepesi belirgin (ikinci tepe < HIZA_BELIRGIN×tepe; ritim döngüsü belirsizliği) ve aynı kaydırmada
    (±HIZA_UYUM) buluşmalı. bant: SesZarf'ın iç içe verdiği bant sayısı (3: alçak/orta/yüksek)."""
    p = _bant_artis(oynanan, bant); r = _bant_artis(ref, bant); n = int(HIZA_REF_UZ / adim) * bant
    iyi = []
    for bas in HIZA_PENCERELER:
        k, cc, c2 = _pencere_hizala(p, r, int(bas / adim) * bant, n)
        if k is not None and cc >= HIZA_MIN_GUVEN and c2 < HIZA_BELIRGIN * cc: iyi.append((round(k / bant) * adim, cc))
    for o, cc in sorted(iyi, key=lambda t: -t[1]):
        es = [x for x in iyi if abs(x[0] - o) <= HIZA_UYUM]
        if len(es) >= 2: return round(o, 2), min(x[1] for x in es)
    return None, max([x[1] for x in iyi] or [0.0])


def hiza_ref_sec(s, lrc_sure, adaylar):
    """Söz zamanlamasının ait olduğu stüdyo kaydını (süre ≈ LRCLIB süresi, klip değil) arama sonuçlarından seç."""
    lrc_sure = _sayi(lrc_sure)
    if not lrc_sure: return None
    iyi = []
    for x in adaylar or []:
        xs = _sayi(x.get('sure'))
        if not xs or abs(xs - lrc_sure) > SOZ_SURE_TOL or x.get('url') == s.get('url'): continue
        b = x.get('baslik') or ''; k = x.get('kanal') or ''
        if _KLIP.search(b) or kotu_surum(b, k, ''): continue
        puan = abs(xs - lrc_sure) - (2 if re.search(r'-\s*Topic$', k, re.I) else 0) - (1 if re.search(r'audio', b, re.I) else 0)
        iyi.append((puan, x))
    return min(iyi, key=lambda t: t[0])[1] if iyi else None


def lrc_kaydir(satirlar, ofs):
    return [(max(0.0, t + ofs), y) for t, y in satirlar]


def lrc_sureye_sigar(metin, sure):
    """1.4.8: Senkron sözün son dolu satırı çalınan sürenin içinde mi? LRCLIB 'duration' alanı bazen yanlış
    (Get Lucky: 248 sn işaretli ama albüm 6:09 zamanlaması, son satır 4:56). Taşıyorsa başka sürümdür."""
    su = _sayi(sure)
    if not su or not metin: return True
    son = [t for t, y in lrc_ayristir(metin) if y]
    return not son or son[-1] <= su + SOZ_SURE_TOL


def lrc_duz(metin):
    """Zaman damgalarını atar (senkron söz yanlış sürüme aitse düz gösterim için)."""
    out = [soz_temizle(_LRC.sub('', x)).strip() for x in (metin or '').splitlines() if _LRC.search(x)]
    return '\n'.join(x for x in out if x)


def soz_coz(metin):
    """-> (satirlar, zamanli). Zaman damgalı LRC: [(sn, satır)] sıralı; düz metin: [(0, satır)], zamanli=False
    (sahte zamanlama yok: yanlış vurgulamaktansa düz gösterilir)."""
    if not metin or metin == ENSTRUMANTAL: return [], False
    if _LRC.search(metin):
        return soz_tekille(lrc_ayristir(metin)), True
    return [(0.0, x.strip()) for x in metin.splitlines() if x.strip()], False


def duz_metin_lrc(metin, sure=0):
    """Senkronsuz sözleri, şarkı süresine yayılmış sahte zaman damgalı LRC'ye çevir (kayan gösterim)."""
    satirlar = [x.strip() for x in (metin or '').splitlines()]
    satirlar = [x for x in satirlar if x]
    if not satirlar: return ''
    su = _sayi(sure) or 30.0 + 4.0 * len(satirlar)
    bas, son = min(10.0, su * 0.08), su * 0.95
    adim = max(1.0, (son - bas) / len(satirlar))
    out = []
    for i, t in enumerate(satirlar):
        z = bas + i * adim
        out.append('[%02d:%05.2f]%s' % (int(z // 60), z % 60, t))
    return '\n'.join(out)


def _lrclib(yol, params, zaman_asimi):
    u = 'https://lrclib.net/api/' + yol + '?' + urllib.parse.urlencode(params)
    for n in range(2):
        try:
            ham = ac(u, zaman_asimi, {'User-Agent': 'Muzik/1.2 (https://github.com/muzik-app)'})
            break
        except urllib.error.HTTPError as e:
            if e.code < 500 or n: raise
            time.sleep(0.6)
    return json.loads(ham.decode('utf-8'))


_KANAL_SANATCI = {}


def kanal_sanatci(a, okuyucu=None):
    """1.4.8: tek kelimelik/bitişik kanal adı ('lionelrichie', 'EdSheeran') -> Deezer'deki sanatçı adı
    ('Lionel Richie'). Yalnız boşluksuz adda ve harfler birebir aynıysa; aksi hâlde a aynen döner. Önbellekli."""
    a = (a or '').strip()
    if not a or ' ' in a or len(a) < 4: return a
    if a in _KANAL_SANATCI: return _KANAL_SANATCI[a]
    try: d = deezer_sanatci(a, okuyucu)
    except Exception: return a      # ağ hatası: önbelleğe yazma
    ad = (d or {}).get('name') or ''
    v = ad if ad and ' ' in ad and re.sub(r'\W', '', ad.lower()) == re.sub(r'\W', '', a.lower()) else a
    _KANAL_SANATCI[a] = v
    return v


def _soz_adaylari(baslik, kanal):
    """(sanatçı, parça) adayları: 'A - B', ters 'B - A', 'feat.' temizliği, yalnızca parça."""
    sanatci, parca = baslik_ayir(baslik, kanal)
    if sanatci and ' ' not in sanatci and not re.search(r'\s[-–—|]\s', temiz_baslik(baslik)):
        sanatci = kanal_sanatci(sanatci)     # 1.4.8: 'lionelrichie' -> 'Lionel Richie'
    t = temiz_baslik(baslik)
    out = []

    def ekle(a, p):
        a = re.sub(r'\s+(feat\.?|ft\.?|featuring|&|x|ve)\s+.*$', '', (a or '').strip(), flags=re.I).strip()
        p = re.sub(r'\s+(feat\.?|ft\.?)\s+.*$', '', (p or '').strip(), flags=re.I).strip(' "\'')
        if p and (a, p) not in out: out.append((a, p))
    ekle(sanatci, parca)
    if ' - ' in t:
        sol, sag = t.split(' - ', 1)
        ekle(sag, sol)
    ekle(_kanal_temiz(kanal), parca)
    return out


SOZ_DURUM = threading.local()   # 1.4.5: son soz_bul çağrısı ağ hatasıyla mı bitti (bu iş parçacığında)


def soz_bul(baslik, kanal='', sure=0, zaman_asimi=4, ayrinti=None, toplam=None):
    """LRC metni (senkron ya da düz) veya None. Hata vermez; nedenini günlüğe yazar.
    Tüm LRCLIB sorguları PARALEL atılır; öncelik sırası korunur:
    /api/get -> /api/search track+artist -> q=sanatçı parça -> q=parça.
    Senkron sonuç, kendinden öncelikli sorgular bitince hemen döner; genel üst sınır `toplam` sn."""
    adaylar = _soz_adaylari(baslik, kanal)
    if not adaylar: return None
    sure = _sayi(sure)
    toplam = toplam or zaman_asimi * 2 + 0.5

    def get(a, p):
        e = _lrclib('get', {'artist_name': a, 'track_name': p, 'duration': int(sure)}, zaman_asimi)
        if isinstance(e, dict) and e.get('instrumental') and not (e.get('syncedLyrics') or e.get('plainLyrics')):
            return ENSTRUMANTAL
        if isinstance(e, dict) and (e.get('syncedLyrics') or e.get('plainLyrics')):
            d = _sayi(e.get('duration'))
            if e.get('syncedLyrics') and d and abs(d - sure) <= SOZ_SURE_TOL \
                    and lrc_sureye_sigar(e['syncedLyrics'], sure):
                LRC_SURE[e['syncedLyrics']] = d
                return e['syncedLyrics']
            return e.get('plainLyrics') or lrc_duz(e.get('syncedLyrics'))
        return None

    def ara_(params, a, p, duz=True):
        return soz_sec(_lrclib('search', params, zaman_asimi), a, p, sure, duz_kabul=duz, tam_baslik=baslik)

    isler = []
    a0, p0 = adaylar[0]
    ph = _ham_parca_metin(baslik)
    if a0 and sure and '(' in ph and _norm_ad(ph) != _norm_ad(p0):   # 1.4.8: parantezli tam ad önce ('All Night Long (All Night)')
        isler.append(('get+', lambda: get(a0, ph)))
    if a0 and sure: isler.append(('get', lambda: get(a0, p0)))
    for a, p in adaylar:
        if a: isler.append(('search %s|%s' % (a, p), (lambda a=a, p=p: ara_({'track_name': p, 'artist_name': a}, a, p))))
    for a, p in adaylar:
        isler.append(('q %s %s' % (a, p), (lambda a=a, p=p: ara_({'q': (a + ' ' + p).strip()}, a, p))))
    isler.append(('q %s' % p0, lambda: ara_({'track_name': p0}, a0, p0)))
    sonuc = [None] * len(isler); bitti = [False] * len(isler); hatali = [False] * len(isler)
    kosul = threading.Condition()

    def calis(i, etiket, f):
        try:
            v = f()
            if ayrinti is not None: ayrinti.append(etiket + (' +' if v else ' -'))
        except Exception as e:
            gunluk('soz', etiket, type(e).__name__, e)
            if ayrinti is not None: ayrinti.append(etiket + ' ! ' + type(e).__name__)
            v = None
            with kosul: hatali[i] = True
        with kosul:
            sonuc[i] = v; bitti[i] = True; kosul.notify_all()

    for i, (et, f) in enumerate(isler):
        threading.Thread(target=calis, args=(i, et, f), daemon=True, name='soz%d' % i).start()

    def karar(son=False):
        ilk_duz = None
        for i in range(len(isler)):
            if not bitti[i]:
                return None if not son else ilk_duz
            v = sonuc[i]
            if not v: continue
            if _LRC.search(v): return v
            if ilk_duz is None: ilk_duz = v
        return ilk_duz if all(bitti) or son else None

    bitis = time.time() + toplam
    with kosul:
        while True:
            v = karar()
            if v or all(bitti): break
            kalan = bitis - time.time()
            if kalan <= 0:
                v = karar(son=True); break
            kosul.wait(min(kalan, 0.5))
    if not v: gunluk('soz bulunamadı:', baslik, '|', kanal, '|', sure)
    with kosul:   # hiçbir sorgu hatasız bitmediyse (503/zaman aşımı) 'yok' kesin değil
        SOZ_DURUM.ag_hatasi = not v and not any(b and not h for b, h in zip(bitti, hatali))
    return v


def sure_kisa(sn):
    """'1 sa 24 dk' / '14 dk' — istatistik kartları için."""
    sn = int(max(0, sn or 0)); s, d = divmod(sn // 60, 60)
    return f'{s} sa {d} dk' if s else f'{d} dk'


GUN_KISA = ('Pt', 'Sa', 'Ça', 'Pe', 'Cu', 'Ct', 'Pz')


def saat_araligi(h):
    """21 -> '21:00–22:00'; -1 -> '—'."""
    return '—' if h is None or h < 0 else f'{h:02d}:00–{(h + 1) % 24:02d}:00'


# ---------------- Uyku zamanlayıcısı (saf mantık; Android'de aynısı MuzikMotor.java'da) ----------------
UYKU_SECENEK = (15, 30, 45, 60)   # dk; 0 = şarkı bitince
UYKU_SOLMA = 30.0                  # son ~30 sn'de ses yavaşça kısılır


class Uyku:
    def __init__(self):
        self.bitis = None; self.sarki_sonu = False

    @property
    def aktif(self):
        return self.sarki_sonu or self.bitis is not None

    def kur(self, dk, simdi):
        dk = int(dk or 0)
        if dk < 0: raise ValueError(dk)
        self.sarki_sonu = dk == 0
        self.bitis = None if dk == 0 else simdi + dk * 60.0

    def iptal(self):
        self.bitis = None; self.sarki_sonu = False

    def kalan(self, simdi, konum=0.0, sure=0.0):
        """Kalan saniye; etkin değilse None. Şarkı sonu modunda şarkının kalanı."""
        if self.sarki_sonu:
            return max(0.0, (sure or 0) - (konum or 0)) if sure else None
        if self.bitis is None: return None
        return max(0.0, self.bitis - simdi)

    @staticmethod
    def carpan(kalan, solma=UYKU_SOLMA):
        """Ses çarpanı 0..1 (son `solma` sn'de doğrusal iner)."""
        if kalan is None: return 1.0
        return max(0.0, min(1.0, kalan / solma))


def uyku_yazi(kalan):
    """Kalan süreyi karoda kısa göster: 44:12 / 0:30."""
    if kalan is None: return 'Kapalı'
    k = int(math.ceil(kalan)); return f"{k // 60}:{k % 60:02d}"


# ---------- 'Senin için': aynı sanatçı > benzer tür/sanatçı > dinleme geçmişi ----------
ONERI_HEDEF = 24


def _ayni_sanatci(sanatci, x):
    sa = _norm(sanatci)
    if not sa: return False
    xs, xp = baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))
    if _norm(xs) == sa: return True
    k = _norm(_kanal_temiz(x.get('kanal', '')))
    return bool(k) and (k == sa or k.startswith(sa + ' '))


# 1.4.6b: öneri tekilliği -> aynı şarkının remix/sped up/slowed/lyrics/yeniden yükleme sürümleri tek şarkı sayılır
_SURUM_EKI = re.compile(r'\b(official|resmi|music|video|audio|lyrics?|lyric video|s[öo]zleri|letra|paroles|visuali[sz]er|'
                        r'remix|rmx|remake|mix|extended|radio|edit|version|sped ?up|speed ?up|slowed|reverb|nightcore|8d|'
                        r'bass ?boost(ed)?|live|canl[ıi]|cover|karaoke|instrumental|tiktok|compilation|hd|4k|hq|clip|klip)\b', re.I)
_SANATCI_AYRAC = re.compile(r'\s*(?:&|,|\+|/|\\|_|\s[x×]\s|\bvs\.?\s|\bfeat\.?\s|\bft\.?\s|\bfeaturing\s|\band\s|\bve\s)\s*', re.I)


def oneri_baslik(parca):
    """Parça adının sürümden bağımsız çekirdeği: 'Belly Dancer (Robayze Remix) _ The Mask' -> 'bellydancer'."""
    p = re.sub(r'[\(\[\{].*?[\)\]\}]', ' ', parca or '')
    p = re.sub(r'[\(\[\{].*$', ' ', p)                       # kapanmamış parantez
    p = re.split(r'\s+(?:_|\\|\||/|//|•)\s+|\s+-\s+', p)[0]  # 'Parça _ Film sahnesi', 'Parça \ FAST & FURIOUS'
    p = re.split(r'\s(?:feat\.?|ft\.?|featuring|prod\.?)\s', p, flags=re.I)[0]
    return _norm_ad(_SURUM_EKI.sub(' ', p))


def _sanatci_kumesi(a):
    a = (a or '').replace('İ', 'i')
    par = {_norm_ad(x) for x in _SANATCI_AYRAC.split(a)} - {''}
    return par | ({_norm_ad(a)} - {''})


def _sanatci_ortak(k1, k2):
    if k1 & k2: return True
    j1, j2 = ''.join(sorted(k1, key=len)[-1:]), ''.join(sorted(k2, key=len)[-1:])   # en uzun = birleşik ad
    return any(len(x) >= 4 and x in j2 for x in k1) or any(len(x) >= 4 and x in j1 for x in k2)


def oneri_anahtari(x):
    """(sanatçı kümesi, çekirdek başlık). Deezer satırında dz a/p, YouTube sonucunda başlık/kanal kullanılır."""
    d = x.get('dz') or {}
    if d.get('a') and d.get('p'): a, p = d['a'], d['p']
    else: a, p = baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))
    return _sanatci_kumesi(a), oneri_baslik(p) or _norm_ad(p)


def ayni_sarki(x, y):
    """İki kayıt aynı şarkı mı (sürüm farkı önemsiz): çekirdek başlık aynı VE sanatçılar ortak."""
    (ka, ta), (kb, tb) = (x if isinstance(x, tuple) else oneri_anahtari(x)), (y if isinstance(y, tuple) else oneri_anahtari(y))
    return bool(ta) and ta == tb and (not ka or not kb or _sanatci_ortak(ka, kb))


# ---------- 1.5.16: ARDIŞIK AYNI PARÇA: yalnız PARÇA ADINA bakar (sanatçı önemsiz) ----------
# 'Şımarık' / 'Şımarık (Remix)' / 'Tarkan - Şımarık (Official Video)' / 'Şımarık - Tarkan (Canlı 2012)' hep aynı parça.
# Yalnız OTOMATİK öneriler için kullanılır (kullanıcının kuyruğa eklediği / liste şarkıları asla elenmez).
_PARCA_EK = re.compile(r'\b(?:akustik|acoustic|topic|versiyon\w*|version|remaster(?:ed)?|deluxe|explicit)\b', re.I)
_PARCA_YIL = re.compile(r'\b(?:19|20)\d\d\b')
_PARCA_AYRAC = re.compile(r'\s+(?:_|\\|\||/|//|•)\s+|\s+[-–—]\s+')


def parca_cekirdek(p):
    """Parça adının çekirdeği: parantez/köşeli, feat., yıl, sürüm sözcükleri (remix, canlı, sped up, akustik, karaoke...),
    ' - Topic' ve 'Official Video' atılır."""
    ham = p or ''
    p = re.sub(r'[\(\[\{].*?[\)\]\}]', ' ', ham)
    p = re.sub(r'[\(\[\{].*$', ' ', p)
    p = _PARCA_AYRAC.split(p)[0]
    p = re.split(r'\s(?:feat\.?|ft\.?|featuring|prod\.?)\s', p, flags=re.I)[0]
    p = _SURUM_EKI.sub(' ', _PARCA_EK.sub(' ', _PARCA_YIL.sub(' ', p)))
    return _norm_ad(p) or _norm_ad(re.sub(r'[\(\[\{\)\]\}]', ' ', ham))


def _parca_eslesir(a, b):
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 4 and (a in b or b in a)))


def parca_anahtari(x):
    """(parça çekirdeği, öbür yan). 'Sanatçı - Parça' ve 'Parça - Sanatçı' yüklemelerinde iki yan da denenir:
    kanal adı bir yana uyuyorsa o yan sanatçıdır, uymuyorsa solu sanatçı say (en yaygın biçim)."""
    if isinstance(x, tuple): return x
    if not isinstance(x, dict): return ('', '')
    d = x.get('dz') or {}
    if d.get('a') and d.get('p'): return (parca_cekirdek(d['p']), parca_cekirdek(d['a']))
    ham = x.get('baslik', '') or ''
    b = re.sub(r'[\(\[\{].*?[\)\]\}]', ' ', ham)
    b = _SURUM_EKI.sub(' ', _PARCA_EK.sub(' ', _PARCA_YIL.sub(' ', b)))   # 'Şarkı - Remix' / 'Şarkı - Topic' yan sayılmasın
    b = re.sub(r'\s+', ' ', b).strip()
    for ayrac in (' - ', ' – ', ' — ', ' | '):
        if ayrac in b:
            sol, sag = b.split(ayrac, 1)
            if sol.strip() and sag.strip():
                kn = _norm_ad(_kanal_temiz(x.get('kanal', '')))
                if kn and _parca_eslesir(kn, _norm_ad(sag)) and not _parca_eslesir(kn, _norm_ad(sol)):
                    return (parca_cekirdek(sol), parca_cekirdek(sag))     # 'Parça - Sanatçı'
                return (parca_cekirdek(sag), parca_cekirdek(sol))         # 'Sanatçı - Parça'
    return (parca_cekirdek(b) if b else parca_cekirdek(ham), '')


def parca_ayni(x, y):
    """İki kayıt aynı PARÇA mı (sanatçı/sürüm önemsiz)? Tek yan sanatçıya denk geldiğinde bile ('Parça - Sanatçı')
    yalnız parça <-> parça ve parça <-> öbür yan eşleşir; iki 'öbür yan' (aynı sanatçı) eşleşmez."""
    (tx, ax), (ty, ay) = parca_anahtari(x), parca_anahtari(y)
    if len(tx) < 2 or len(ty) < 2: return False
    return tx == ty or bool(ay and tx == ay) or bool(ax and ax == ty)


def parca_eslesen(x, referanslar):
    """x, referanslar (kayıt ya da parca_anahtari) içinden herhangi biriyle aynı parça mı?"""
    k = parca_anahtari(x)
    return any(parca_ayni(k, r) for r in referanslar or ())


def sanatci_grupla(sarkilar, en_az=2):
    """1.5.16: Favoriler/Geçmiş sanatçı kartları, TEK GEÇİŞTE (ağ/disk yok): ([(sanatçı adı, [indeksler])], [tek indeksler]).
    Kartlar: listede en az 'en_az' şarkısı olan sanatçılar, ilk görülme (listedeki) sırasıyla; tekler: kalan şarkıların
    liste indeksleri (özgün sırada). 'Duman TV' gibi ekli ad, çıplak adı listede varsa onunla birleşir."""
    sarkilar = sarkilar or []
    ks = []
    for s in sarkilar:
        if not isinstance(s, dict): ks.append(('', '')); continue
        a = (baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))[0] or s.get('sanatci') or '').strip()
        ks.append((sanatci_norm(a), sanatci_temiz(a)))
    var = {k for k, _ in ks if k}
    ad_k = {}
    for k, ad in ks: ad_k.setdefault(k, ad)
    sira, grup = [], {}
    for i, (k, ad) in enumerate(ks):
        if not k: continue
        k = _AYRIK_EK.sub('', k) if _AYRIK_EK.sub('', k) in var else k
        if k not in grup: grup[k] = []; sira.append(k)
        grup[k].append(i)
    kartlar = [(ad_k.get(k) or k, grup[k]) for k in sira if len(grup[k]) >= en_az]
    kartta = {i for _, g in kartlar for i in g}
    return kartlar, [i for i in range(len(sarkilar)) if i not in kartta]


def oneri_tekille(adaylar, haric=()):
    """Çalan/zaten listedeki şarkıların her sürümünü at, her şarkıdan bir tane bırak. Aynı şarkının
    kötü (remix/canlı) sürümü varken temiz/güvenilir kanal sürümü gelirse onunla değiştirilir."""
    hk = [oneri_anahtari(h) for h in haric or [] if h]
    out, ok_ = [], []
    for x in adaylar or []:
        k = oneri_anahtari(x)
        if any(ayni_sarki(k, h) for h in hk): continue
        i = next((j for j, o in enumerate(ok_) if ayni_sarki(k, o)), None)
        if i is None:
            out.append(x); ok_.append(k); continue
        e = out[i]
        if kotu_surum(e.get('baslik', '')) and not kotu_surum(x.get('baslik', '')): out[i] = x
    return out


def oneri_karistir(gruplar, n, oran):
    """Gruplardan oranlara göre iç içe seç (pürüzsüz ağırlıklı sıra). Biten grubun payı diğerlerine kalır."""
    gr = {g: list(v) for g, v in gruplar.items() if v}
    kredi = {g: (1.0 if g == 'a' else 0.0) for g in gr}; out = []   # liste aynı sanatçıyla başlar
    while gr and len(out) < n:
        top = sum(oran.get(g, .1) for g in gr)
        for g in gr: kredi[g] += oran.get(g, .1) / top
        g = max(gr, key=lambda g: kredi[g]); kredi[g] -= 1
        out.append(gr[g].pop(0))
        if not gr[g]: del gr[g]; del kredi[g]
    return out


ONERI_ORAN = {'a': .40, 'c': .45, 'p': .15}   # aynı sanatçı / benzer tarz (b+c) / popüler


def _ckel(t):
    return _norm((t or '').replace('ı', 'i').replace('İ', 'i')).split()


_CESIT_GENEL = {'official', 'video', 'audio', 'music', 'muzik', 'klip', 'lyrics', 'sozleri', 'full', 'album', 'remix',
                'live', 'canli', 'cover', 'stüdyo', 'studyo', 'version', 'feat', 'with', 'from', 'the', 'and', 'icin', 'ile'}
CESIT_SANATCI = 3      # 1.5.1b: YouTube yedek önerilerinde sanatçı/kanal başına en çok
CESIT_KELIME = 4       # baskın başlık kelimesi (ör. 'galatasaray') içeren en çok satır


def _cesit_kelimeler(x):
    return {w for w in _ckel(x.get('baslik')) if len(w) >= 4 and not w.isdigit() and w not in _CESIT_GENEL}


def oneri_cesitle(calan, adaylar, sanatci_sinir=CESIT_SANATCI, kelime_sinir=CESIT_KELIME, en_az=6):
    """1.5.1b: tek konulu YouTube aramalarının (ör. taraftar marşı) aynı şarkının onlarca yüklemesine dönmesini önler.
    1) çalanın varyantları (çekirdek başlık kelimelerinin tümü geçen) atılır; 2) neredeyse aynı başlıklar
    (kelime Jaccard >= .6) tekillenir; 3) sanatçı/kanal ve baskın kelime başına sınır: aşanlar sona itilir."""
    # çalanın başlığının her yanı ('A - B') ayrı çekirdek: adayda bir yanın tüm kelimeleri geçiyorsa aynı şarkı
    cekirdekler = []
    if calan:
        # yalnız şarkı adı yanı: sanatçı yanı ('Galatasaray') çekirdek olursa sanatçının tüm şarkıları atılırdı
        temiz = re.sub(r'[\(\[\{].*?[\)\]\}]', ' ', calan.get('baslik') or '')
        try: _sa, sarki_adi = baslik_ayir(temiz, calan.get('kanal', ''))
        except Exception: _sa, sarki_adi = '', ''
        for yan in ([sarki_adi] if sarki_adi else re.split(r'\s+[-–—|]\s+', temiz)):
            c = {w for w in _ckel(yan) if (len(w) >= 3 or w.isdigit()) and w not in _CESIT_GENEL}
            if c: cekirdekler.append(c)
    tek, kumeler, tumler = [], [], []
    for x in adaylar or []:
        k = _cesit_kelimeler(x)
        tum = set(_ckel(x.get('baslik')))
        if any(c <= tum for c in cekirdekler): continue          # çalanın başka yüklemesi
        if tum and any(len(tum & o) / len(tum | o) >= .6 for o in tumler): continue        # neredeyse aynı başlık
        tek.append(x); kumeler.append(k); tumler.append(tum)
    sayac_s, sayac_k, ana, artan = {}, {}, [], []
    for x, k in zip(tek, kumeler):
        sa = _sanatci_anahtari(x)
        if (sa and sayac_s.get(sa, 0) >= sanatci_sinir) or any(sayac_k.get(w, 0) >= kelime_sinir for w in k):
            artan.append(x); continue
        ana.append(x); sayac_s[sa] = sayac_s.get(sa, 0) + 1
        for w in k: sayac_k[w] = sayac_k.get(w, 0) + 1
    return ana + artan   # sınırı aşanlar atılmaz, sona itilir (liste boş kalmaz)


def oneri_sirala(calan, adaylar, n=ONERI_HEDEF, gizli=None):
    """Tekilleştir (sürümden bağımsız), çalan şarkının her sürümünü at; aynı sanatçı ~%40, benzer/diğer
    iç içe. Satırlar zaten karıştırılmışsa (oneri_grup) sıra korunur."""
    haric = sarki_anahtarlari(calan) if calan else set()
    sanatci = baslik_ayir(calan.get('baslik', ''), calan.get('kanal', ''))[0] if calan else ''
    temiz = [x for x in tekillestir(adaylar) if not (sarki_anahtarlari(x) & haric)
             and (not x.get('sure') or 60 <= x['sure'] <= 900) and not (gizli and gizli(x))]
    temiz = oneri_tekille(temiz, [calan] if calan else ())
    if any(x.get('oneri_grup') for x in temiz): return temiz[:n]
    temiz = [x for x in temiz if not kotu_surum(x.get('baslik', ''))] or temiz   # stüdyo sürümü tercih
    sk = _sanatci_kumesi(sanatci)
    def ayni_mi(x):
        return _ayni_sanatci(sanatci, x) or bool(sk and _sanatci_ortak(sk, oneri_anahtari(x)[0]))
    ayni = [x for x in temiz if ayni_mi(x)]
    diger = [x for x in temiz if not ayni_mi(x)]
    return oneri_cesitle(calan, oneri_karistir({'a': ayni, 'c': diger}, len(temiz), {'a': .40, 'c': .60}))[:n]


def benzer_sarkilar(sarki, arayici=None, adet=15):
    """Çevrimiçi aday listeleri: (aynı sanatçı, benzer sanatçı/tür). Ağ hatasında boş liste."""
    arayici = arayici or ara
    sanatci, parca = baslik_ayir(sarki.get('baslik', ''), sarki.get('kanal', ''))
    def dene(q):
        q = q.strip()
        if len(q) < 3: return []
        try: return arayici(q, adet) or []
        except Exception: return []
    from concurrent.futures import ThreadPoolExecutor   # 1.4.6b: üç arama paralel (sırayla ~3x yavaştı)
    with ThreadPoolExecutor(3) as ex:
        fa = ex.submit(dene, f"{sanatci} songs") if sanatci else None
        fb = ex.submit(dene, f"{sanatci} {parca} mix")
        fc = ex.submit(dene, f"artists like {sanatci}") if sanatci else None
        ayni = fa.result() if fa else []
        benzer = fb.result() + (fc.result() if fc else [])
    return ayni, benzer


# ---------- akıllı karışık + 'Bunu önerme' (saf mantık) ----------
ONERME_SINIR = 300


def liste_anahtari(lst):
    import hashlib
    return hashlib.sha1('\n'.join(sorted({str(x.get('url')) for x in lst})).encode()).hexdigest()[:16]


def _sanatci_anahtari(x):
    sn = baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))[0]
    return _norm(sn or _kanal_temiz(x.get('kanal', '')))


def _dagit(grup, rng, son=None):
    """Aynı sanatçı art arda gelmesin (mümkünse): en kalabalık sanatçıdan, sonuncudan farklı olanı seç."""
    kova = {}
    for x in grup: kova.setdefault(_sanatci_anahtari(x), []).append(x)
    for v in kova.values(): rng.shuffle(v)
    out = []
    while kova:
        adaylar = [k for k in kova if k != son or not k] or list(kova)
        en = max(len(kova[k]) for k in adaylar)
        k = rng.choice([k for k in adaylar if len(kova[k]) == en])
        out.append(kova[k].pop())
        if not kova[k]: del kova[k]
        son = k
    return out


def akilli_karistir(lst, calinan=(), rng=None):
    """Tekrarsız karışık: önce çalınmamışlar, sonra çalınmışlar; her grupta sanatçılar dağıtılır."""
    rng = rng or random.Random()
    tek, gor = [], set()
    for x in lst:
        if x.get('url') in gor: continue
        gor.add(x.get('url')); tek.append(dict(x))
    calinan = set(calinan)
    yeni = _dagit([x for x in tek if x.get('url') not in calinan], rng)
    son = _sanatci_anahtari(yeni[-1]) if yeni else None
    return yeni + _dagit([x for x in tek if x.get('url') in calinan], rng, son)


def onerilmez(sarki, sarkilar, sanatcilar):
    if not sarki: return False
    if sarki.get('url') in {x.get('url') for x in sarkilar}: return True
    ks = sarki_anahtarlari(sarki)
    if any(ks & sarki_anahtarlari(x) for x in sarkilar): return True
    return any(_ayni_sanatci(s, sarki) for s in sanatcilar)


# ---------- ses dengeleme (normalizasyon) parametreleri ----------
NORMALIZE = {'esik_db': -24.0, 'oran': 3.0, 'atak_ms': 10.0, 'birakma_ms': 250.0,
             'telafi_db': 6.0, 'sinir_db': -1.0, 'yukseltici_mb': 300}


def normalize_kazanc(olculen_db, hedef_db=-14.0, en_fazla=9.0):
    """Ölçülen ortalama yüksekliğe (LUFS/dBFS) göre şarkı kazancı; aşırı yükseltme sınırlı."""
    try: v = float(olculen_db)
    except Exception: return 0.0
    if not math.isfinite(v): return 0.0
    return max(-en_fazla, min(en_fazla, hedef_db - v))


DOLDUR_ADET = 6


def akilli_doldur(calan, adaylar, haric=(), gizli=None, n=DOLDUR_ADET, rng=None):
    """Kuyruk bitince: aynı sanatçı + benzerlerden n şarkı; çalınanlar/gizlenenler atılır, sanatçılar dağıtılır."""
    haric = set(haric)
    sec = [x for x in oneri_sirala(calan, adaylar, n=max(n * 3, 12), gizli=gizli) if x.get('url') not in haric][:n]
    return akilli_karistir(sec, (), rng or random.Random())


# ---------- 1.3.9: söz tekilleştirme, sanatçı tespiti, akıştan indirme ----------
def soz_tekille(satirlar):
    """Art arda AYNI metinli satırları tek satıra indirger (ilk zaman korunur): tekrar eden dize
    ekranda iki kez görünmez, aynı satır yerinde vurgulu kalır."""
    out = []
    for t, y in satirlar or []:
        if out and y and _norm(y) == _norm(out[-1][1]): continue
        out.append((t, y))
    return out


def _norm_ad(s):
    s = (s or '').replace('İ', 'i').replace('I', 'ı').lower()
    for a, b in (('ı', 'i'), ('İ', 'i'), ('ş', 's'), ('ğ', 'g'), ('ü', 'u'), ('ö', 'o'), ('ç', 'c'), ('â', 'a'), ('î', 'i')):
        s = s.replace(a, b)
    return re.sub(r'[^a-z0-9]+', '', s)


def bildirim_basligi(s):
    """1.4.2: bildirim/MediaSession başlığı = yalnız parça adı ('TARKAN - Dudu' değil 'Dudu')."""
    _, p = baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
    return p or temiz_baslik(s.get('baslik', '')) or s.get('baslik', '')


def sarki_anahtari(s):
    """1.4.2: büyük/küçük harf ve Türkçe ı/i/İ farkından bağımsız sanatçı+parça anahtarı."""
    a, p = baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
    return _norm_ad(a), _norm_ad(p)


def arama_tekillestir(sonuclar):
    """1.4.2/1.4.3: aramadaki yinelenen sonuçları at (TARKAN/Tarkan); ilk görülen kalır.
    1.4.3: YALNIZ aynı kayıt atılır: sanatçı+parça aynı VE süre farkı <= SOZ_SURE_TOL. Süre farklıysa
    (klip girişi/farklı kurgu vs. resmi ses) ikisi de kalır; yoksa doğru (sözlerle senkron) sürüm kaybolur.
    Ad bilinçli olarak 'tekillestir' DEĞİL: 1.4.2'de aynı ad, geçmiş/öneri tekilleştirmesini gölgeliyordu."""
    gor, out = {}, []
    for s in sonuclar or []:
        k = sarki_anahtari(s); su = _sayi(s.get('sure'))
        if k[1] and su and any(abs(su - d) <= SOZ_SURE_TOL for d in gor.get(k, ())): continue
        gor.setdefault(k, []).append(su); out.append(s)
    return out


def sarki_sanatcisi(s):
    return baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))[0]


def sanatci_tespit(sorgu, sonuclar):
    """Sorgu bir sanatçı adıysa (sonuçların en az ikisinde sanatçı = sorgu) düzgün yazılmış adı döner."""
    q = _norm_ad(sorgu)
    if len(q) < 2: return None
    say, bicim = {}, {}
    for s in sonuclar or []:
        for ad in (sarki_sanatcisi(s), _kanal_temiz(s.get('kanal', ''))):
            n = _norm_ad(ad)
            if not n: continue
            if n == q or (len(q) >= 4 and n.startswith(q) and len(n) - len(q) <= 3):
                say[n] = say.get(n, 0) + 1
                bicim.setdefault(n, {}); bicim[n][ad.strip()] = bicim[n].get(ad.strip(), 0) + 1
                break
    if not say: return None
    en = max(say, key=say.get)
    if say[en] < 2: return None
    # 'TARKAN' (kanal) yerine 'Tarkan' (başlık) gibi düzgün yazım tercih edilir
    return max(bicim[en], key=lambda b: (not b.isupper(), bicim[en][b]))


def sanatci_mi(s, ad):
    n = _norm_ad(ad)
    return bool(n) and (_norm_ad(sarki_sanatcisi(s)) == n or _norm_ad(_kanal_temiz(s.get('kanal', ''))) == n)


def sanatci_once(sonuclar, ad):
    """Sanatçının şarkıları öne, diğerleri arkaya (sıra korunur)."""
    if not ad: return list(sonuclar or [])
    a = [s for s in sonuclar if sanatci_mi(s, ad)]
    return a + [s for s in sonuclar if not sanatci_mi(s, ad)]


def guvenli_ad(ad, sinir=120):
    ad = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', ad or 'parca')
    ad = re.sub(r'\s+', ' ', ad).strip(' .') or 'parca'
    return ad[:sinir]


INDIR_PARCA = 1 << 20   # 1 MB: googlevideo tek parça büyük istekleri yavaşlatır/keser -> Range ile parça parça


def indir_akis(akis, hedef, ua='', ilerleme=None, iptal=None, acici=None, parca=INDIR_PARCA, deneme=3):
    """Akış adresini parça parça (HTTP Range) indirir -> hedef dosya. ilerleme(indirilen, toplam).
    Uygulama klasörüne yazılır (izin gerekmez); paylaşılan klasöre kopyalama ayrı adımdır."""
    basliklar = {'User-Agent': ua or 'Mozilla/5.0', 'Accept': '*/*', 'Accept-Encoding': 'identity'}

    def ac_(bas, son):
        h = dict(basliklar); h['Range'] = 'bytes=%d-%d' % (bas, son)
        if acici: return acici(akis, h)
        req = urllib.request.Request(akis, headers=h)
        r = urllib.request.urlopen(req, timeout=15, context=ssl_baglam())
        try:
            toplam = None
            cr = r.headers.get('Content-Range') or ''
            m = re.search(r'/(\d+)', cr)
            if m: toplam = int(m.group(1))
            elif r.headers.get('Content-Length') and getattr(r, 'status', 206) == 200:
                toplam = int(r.headers['Content-Length'])
            return r.read(), toplam
        finally:
            r.close()
    os.makedirs(os.path.dirname(hedef) or '.', exist_ok=True)
    gecici = hedef + '.kismi'
    toplam, yazilan = None, 0
    m = re.search(r'[?&]clen=(\d+)', akis or '')
    if m: toplam = int(m.group(1))
    with open(gecici, 'wb') as f:
        while toplam is None or yazilan < toplam:
            if iptal and iptal(): raise RuntimeError('iptal edildi')
            son = yazilan + parca - 1
            if toplam: son = min(son, toplam - 1)
            for n in range(deneme):
                try:
                    veri, t = ac_(yazilan, son); break
                except urllib.error.HTTPError as e:
                    if e.code in (403, 410) or n == deneme - 1: raise
                except Exception:
                    if n == deneme - 1: raise
                time.sleep(0.5 * (n + 1))
            if t and not toplam: toplam = t
            if not veri: break
            f.write(veri); yazilan += len(veri)
            if ilerleme: ilerleme(yazilan, toplam)
            if toplam is None and len(veri) < parca: break
    if yazilan == 0:
        try: os.remove(gecici)
        except Exception: pass
        raise RuntimeError('boş yanıt')
    os.replace(gecici, hedef)
    return hedef


def indir_hata_metni(e):
    """İndirme hatası -> kullanıcıya anlaşılır neden."""
    t = '%s %s' % (type(e).__name__, e)
    kod = getattr(e, 'code', None)
    if kod in (403, 410): return 'İndirme başarısız: bağlantı süresi doldu, tekrar deneyin'
    if 'iptal' in t: return 'İndirme iptal edildi'
    if isinstance(e, (PermissionError,)) or 'Permission' in t or 'EACCES' in t or 'EPERM' in t:
        return 'İndirme başarısız: depolama izni yok'
    if 'No space' in t or 'ENOSPC' in t: return 'İndirme başarısız: yer yok'
    if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)) or 'timed out' in t or 'Errno 7' in t:
        return 'İndirme başarısız: bağlantı hatası'
    if 'Sign in' in t or 'bot' in t: return 'İndirme başarısız: YouTube erişimi engelledi'
    return 'İndirme başarısız: ' + (str(e)[:60] or type(e).__name__)


# ---------- 1.3.9: 'Senin için' — Deezer benzerlik grafiği + YouTube eşleme ----------
SENIN_ICIN_ADET = 18
DEEZER = 'https://api.deezer.com'
_SURUM_RE = re.compile(r'\b(live|canl[ıi]|remix|instrumental|karaoke|sped ?up|slowed|nightcore|acoustic|'
                       r'akustik|version|versiyon|edit|demo|cover|8d|reverb)\b', re.I)


def _dz(yol, zaman_asimi=5, okuyucu=None):
    try:
        ham = (okuyucu or ac)(DEEZER + yol, zaman_asimi)
        d = json.loads(ham.decode() if isinstance(ham, bytes) else ham)
        return d if isinstance(d, dict) and 'error' not in d else {}
    except Exception:
        return {}


def deezer_sanatci(ad, okuyucu=None):
    """Adı tam eşleşen (normalize) en çok hayranlı sanatçı; yoksa None."""
    from urllib.parse import quote
    n = _norm_ad(ad)
    if not n: return None
    ad_lar = _dz('/search/artist?limit=10&q=' + quote(ad), okuyucu=okuyucu).get('data') or []
    tam = [a for a in ad_lar if _norm_ad(a.get('name')) == n]
    return max(tam, key=lambda a: a.get('nb_fan') or 0) if tam else None


def benzerlik_grafigi(sanatci, parca='', okuyucu=None, ayni_adet=10, benzer_sanatci=8, tur_sanatci=4, her=2):
    """Çevrimiçi benzerlik (Deezer, anahtarsız): (a) aynı sanatçının en popülerleri, (b) aynı türün
    (benzerlerin benzerleri) sanatçıları, (c) benzer sanatçıların en popülerleri. [(grup, sanatçı, parça)]."""
    a = deezer_sanatci(sanatci, okuyucu)
    if not a: return []
    aid = a['id']; out = []
    pn = _norm_ad(parca)
    top = _dz(f'/artist/{aid}/top?limit={ayni_adet + 6}', okuyucu=okuyucu).get('data') or []
    gor = set()
    for t in top:
        b = t.get('title_short') or t.get('title') or ''
        k = _norm_ad(b)
        if not k or k in gor or (pn and (k == pn or k.startswith(pn) or pn.startswith(k))) or _SURUM_RE.search(t.get('title') or ''):
            continue
        gor.add(k); out.append(('a', a['name'], b))
    out = out[:ayni_adet]
    iliskili = [r for r in (_dz(f'/artist/{aid}/related?limit={benzer_sanatci}', okuyucu=okuyucu).get('data') or [])][:benzer_sanatci]
    # (b) aynı tarz: benzer sanatçıların benzerleri (2. derece). Deezer tür listeleri genel liste
    # (pop) ağırlıklı olduğundan tarzı bu komşuluk daha iyi yansıtır.
    gor_s = {_norm_ad(r.get('name')) for r in iliskili} | {_norm_ad(a['name'])}
    tur = []
    from concurrent.futures import ThreadPoolExecutor as _H
    with _H(3) as ex:
        ikinci = list(ex.map(lambda r: _dz(f"/artist/{r['id']}/related?limit=6", okuyucu=okuyucu).get('data') or [], iliskili[:3]))
    for gl in ikinci:
        for g in gl:
            if _norm_ad(g.get('name')) not in gor_s and len(tur) < tur_sanatci:
                gor_s.add(_norm_ad(g.get('name'))); tur.append(g)
    from concurrent.futures import ThreadPoolExecutor
    hepsi = [('c', r) for r in iliskili] + [('b', r) for r in tur]
    with ThreadPoolExecutor(8) as ex:   # 1.3.9: sanatçı başına istekler paralel (sıralı ~6 sn idi)
        tops = list(ex.map(lambda gr: _dz(f"/artist/{gr[1]['id']}/top?limit={her + 2}", okuyucu=okuyucu).get('data') or [], hepsi))
    for (grup, r), tl in zip(hepsi, tops):
        k = 0
        for t in tl:
            if _SURUM_RE.search(t.get('title') or ''): continue
            out.append((grup, r.get('name', ''), t.get('title_short') or t.get('title') or '')); k += 1
            if k >= her: break
    return out


def _yt_esle(sanatci, parca, arayici):
    """'Sanatçı - Parça' için YouTube sonucu: sanatçı tutmalı, başlık benzemeli; yoksa None."""
    try: sonuc = arayici(f'{sanatci} - {parca}', 4) or []
    except Exception: return None
    for x in sonuc:
        xs, xp = baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))
        if (_ayni_sanatci(sanatci, x) or _benzer(sanatci, xs) >= .6) and \
                max(_benzer(parca, xp), _benzer(parca, x.get('baslik', ''))) >= .55 and \
                not _SURUM_RE.search(x.get('baslik', '')) or (_SURUM_RE.search(parca) and _ayni_sanatci(sanatci, x)):
            return dict(x)
    return None


def senin_icin(sarki, arayici=None, okuyucu=None, haric=(), gizli=None, n=18, isci=12, ilerleme=None):
    """Senin için: aynı sanatçı önce, sonra benzer sanatçılar ve aynı tür (karışık, sanatçılar dağıtılmış).
    Kaynak: Deezer ilgili sanatçılar + tür grafiği; her aday YouTube'da eşlenir. Ağ yoksa []. """
    arayici = arayici or ara
    sanatci, parca = baslik_ayir(sarki.get('baslik', ''), sarki.get('kanal', ''))
    if not sanatci: return []
    graf = benzerlik_grafigi(sanatci, parca, okuyucu=okuyucu)
    if not graf: return []
    # yalnız gereken kadar aday YouTube'da eşlenir (~%40 yedek): 34 arama yerine ~25
    ga = [g for g in graf if g[0] == 'a'][:n // 2 + 1]; gd = [g for g in graf if g[0] != 'a']
    graf = ga + gd[:max(0, int(n * 1.4) - len(ga))]
    haric_k = set()
    for h in [sarki] + list(haric or []):
        if h: haric_k |= sarki_anahtarlari(h)

    def derle(eslesen):
        gor, ayni, diger = set(), [], []
        for (grup, sn, pc), x in zip(graf, eslesen):
            if not x: continue
            x = dict(x)
            k = sarki_anahtarlari(x) | {'p|' + _norm_ad(pc)} | {'p|' + _norm_ad(re.sub(r'[\(\[].*', '', baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))[1]))}
            if k & (haric_k | gor) or (gizli and gizli(x)): continue
            if x.get('sure') and not 60 <= x['sure'] <= 900: continue
            gor |= k; x['oneri_grup'] = grup
            (ayni if grup == 'a' else diger).append(x)
        diger = _dagit(diger, random.Random(len(diger)))
        return (ayni[:max(n // 2, n - len(diger))] + diger)[:n]
    from concurrent.futures import ThreadPoolExecutor, as_completed
    eslesen = [None] * len(graf)
    with ThreadPoolExecutor(isci) as ex:
        isler = {ex.submit(_yt_esle, g[1], g[2], arayici): i for i, g in enumerate(graf)}
        for f in as_completed(isler):
            try: eslesen[isler[f]] = f.result()
            except Exception: pass
            if ilerleme and eslesen[isler[f]]:   # 1.4.0: satırlar geldikçe akıt
                try: ilerleme(derle(eslesen))
                except Exception: pass
    return derle(eslesen)


# ---------- 1.4.0: 'Senin için' hızlı + doğru: Deezer satırları anında, YouTube eşlemesi tembel ----------
_KOTU_SURUM = re.compile(r'\b(live|canl[ıi]|konser|cover|karaoke|8d|sped ?up|speed ?up|slowed|nightcore|reaction|'
                         r'tepki|remix|instrumental|enstr[üu]mantal|reverb|bass ?boost(ed)?|1 ?hour|loop|mashup|'
                         r'parody|tutorial|piano version|acoustic|akustik)\b', re.I)
# 1.4.4b: senkron sözü bozan sürümler (fan kurgusu, ters, perde kaydırılmış, arşiv/TV kaydı, mp3 yeniden yükleme)
_SUPHELI = re.compile(r'(\b(4k\s*upgrade|upgraded?|tersten|reversed?|\d{3}\s*hz|mp3|fan\s*edit|performance|perf|graduation|stage|sahne|tv\s*show|daha\s*h[ıi]zl[ıi]|bass\s*boosted|extended|radio\s*edit)\b|\[\s*mp3\s*\])', re.I)
_SUPHELI_KANAL = re.compile(r'\b(trt\s*ar[sş]iv|ar[sş]iv|archive|konser|live)\b', re.I)
_GUVENILIR_KANAL = re.compile(r'(-\s*topic$|vevo)', re.I)


def kotu_surum(baslik, kanal='', parca=''):
    """Çalınan YouTube sürümü senkron söze uymayan bir sürüm mü (remix/canlı/cover/ters/432Hz/arşiv...)."""
    b = baslik or ''
    if _KOTU_SURUM.search(b) and not _KOTU_SURUM.search(parca or ''): return True
    if _SUPHELI.search(b) and not _SUPHELI.search(parca or ''): return True
    return bool(_SUPHELI_KANAL.search(kanal or ''))


def guvenilir_kanal(kanal, sanatci):
    k = (kanal or '').strip()
    if _GUVENILIR_KANAL.search(k): return True
    sa, nk = _norm_ad(sanatci), _norm_ad(_kanal_temiz(k))
    return bool(sa) and (nk == sa or (len(sa) >= 4 and nk.startswith(sa)) or _ad_benzer(sanatci, _kanal_temiz(k)) >= .9)


_ZAYIF_SURUM = re.compile(r'\b(lyrics?|lyric video|s[öo]zleri|letra|paroles|visualizer|fan ?made|edit)\b', re.I)
_RESMI = re.compile(r'\b(official audio|official music video|official video|resmi|audio)\b', re.I)
DZ_SURE_TOLERANS = 10
_DZ_ESLE = {}            # 'dz:...' -> eşlenmiş YouTube sonucu (dict) ya da False
_DZ_SATIR = {}           # 'dz:...' -> satır (ön çözüm için)
_DZ_KILIT = threading.Lock()


def _ad_benzer(a, b):
    import difflib
    a, b = _norm_ad(a), _norm_ad(b)
    if not a or not b: return 0.0
    if a == b: return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _parca_cekirdek(p):
    """Parça adı çekirdeği: parantez/köşeli ek ve 'feat.' sonrası atılır."""
    p = re.sub(r'[\(\[].*?[\)\]]', ' ', p or '')
    p = re.split(r'\s(?:feat\.?|ft\.?|featuring)\s', p, flags=re.I)[0]
    return p.strip()


def yt_dogrula(sanatci, parca, sure, x):
    """Bir YouTube sonucunun Deezer parçasıyla eşleşmesi. (geçti, puan, neden)."""
    b = x.get('baslik', '') or ''; k = _kanal_temiz(x.get('kanal', '') or '')
    xs, xp = baslik_ayir(b, x.get('kanal', ''))
    sa = _norm_ad(sanatci)
    sanatci_ok = (_ad_benzer(sanatci, xs) >= .85 or _ad_benzer(sanatci, k) >= .85 or
                  (sa and sa in _norm_ad(k)) or (sa and _norm_ad(b).startswith(sa)) or
                  # 1.4.8: çok sanatçılı başlık ("Busta Rhymes, Mariah Carey - ...", "A & B", "A x B", "ft.")
                  any(_ad_benzer(sanatci, t) >= .85 for t in re.split(r'\s*(?:,|&|\bx\b|\band\b|\bve\b|\bfeat\.?|\bft\.?|\bwith\b)\s*', xs or '', flags=re.I) if t))
    if not sanatci_ok: return False, 0, 'sanatçı'
    pc = _parca_cekirdek(parca)
    xc = _parca_cekirdek(xp or b)
    np_, nx = _norm_ad(pc), _norm_ad(xc)
    baslik_ok = bool(np_) and (np_ == nx or _ad_benzer(pc, xc) >= .8 or (len(np_) >= 4 and np_ in _norm_ad(b)))
    if not baslik_ok: return False, 0, 'başlık'
    ys = int(x.get('sure') or 0)
    if sure and ys and abs(ys - int(sure)) > DZ_SURE_TOLERANS: return False, 0, 'süre'
    if kotu_surum(b, x.get('kanal', ''), parca): return False, 0, 'sürüm'
    puan = 1.0
    if str(x.get('kanal', '')).endswith('- Topic'): puan += 1.0       # YouTube Music resmi ses
    elif guvenilir_kanal(x.get('kanal', ''), sanatci): puan += .7      # 1.4.4b: VEVO / sanatçının kanalı > yeniden yükleme
    if _KLIP.search(b) and not _KLIP.search(parca): puan -= .5          # 1.4.4b: ses sürümü varken klip değil
    if _RESMI.search(b): puan += .6
    if _ZAYIF_SURUM.search(b) and not _ZAYIF_SURUM.search(parca): puan -= .8   # yalnız lyric-video: son çare
    if sure and ys: puan += .5 - abs(ys - int(sure)) / 20.0
    return True, puan, ''


def dz_esle(satir, arayici=None):
    """'dz:' satırını doğrulanmış YouTube sonucuna çevir (önbellekli). Bulunamazsa None."""
    u = satir.get('url', '')
    with _DZ_KILIT:
        v = _DZ_ESLE.get(u)
    if v is not None: return dict(v) if v else None
    d = satir.get('dz') or {}
    a, p, sure = d.get('a', ''), d.get('p', ''), d.get('sure', 0)
    try: sonuc = (arayici or ara)(f'{a} - {p}', 6) or []
    except Exception: return None     # ağ hatası: önbelleğe yazma
    aday = []
    for x in sonuc:
        ok, puan, _ = yt_dogrula(a, p, sure, x)
        if ok: aday.append((puan, x))
    m = None
    dogrulanmamis = False
    if not aday:   # 1.4.8: doğrulanmış yoksa atlamak yerine başlığı tutan en iyi sonuç çalınır (sözler düz gösterilir)
        for x in sonuc:
            b = x.get('baslik', '') or ''
            np_ = _norm_ad(_parca_cekirdek(p))
            if len(np_) >= 3 and np_ in _norm_ad(b) and not kotu_surum(b, x.get('kanal', ''), p):
                ys = int(x.get('sure') or 0)
                aday.append((-(abs(ys - int(sure)) if sure and ys else 999), x))
        dogrulanmamis = bool(aday)
    if aday:
        m = dict(max(aday, key=lambda t: t[0])[1]); m0b = m.get('baslik', '')
        m['baslik'] = f'{a} - {p}' if not baslik_ayir(m.get('baslik', ''), m.get('kanal', ''))[0] else m['baslik']
        if sure: m['studyo'] = int(sure)   # 1.4.4: Deezer stüdyo süresi (sürüm/söz denetimi)
        m['surum_baslik'] = m0b; m['surum_kanal'] = m.get('kanal', '')
        if dogrulanmamis: m['dogrulanmamis'] = True; m.pop('studyo', None)
    with _DZ_KILIT:
        _DZ_ESLE[u] = m or False
    return dict(m) if m else None


def dz_esle_onbellek(satir):
    with _DZ_KILIT:
        v = _DZ_ESLE.get(satir.get('url', ''))
    return dict(v) if v else None


def dz_on_coz(satir):
    """Ön çözüm: eşle + akış adresini çöz (havuz işçisinde)."""
    m = dz_esle(satir)
    if m and m.get('url'): akis_url(m['url'])


# ---------- 1.4.4: stüdyo sürümü (klip girişi sözleri kaydırıyordu) ----------
# LRCLIB sözleri neredeyse her zaman STÜDYO kaydına göre zamanlanır (süre etiketi güvenilmez). Klip
# (Official Video) girişli/kurgulu olabilir -> sözler sabit sn kayar. Çalmadan önce: Deezer stüdyo süresi;
# çalınan sürüm ±STUDYO_TOL dışındaysa aynı parçanın stüdyo süreli YouTube sürümü seçilir. Yoksa klip
# kalır ve sözler düz gösterilir (senkron_guvenilir).
STUDYO_TOL = 2
_KLIP = re.compile(r'\b(official\s+((hd|4k|hq|uhd)\s+)?(music\s+)?video|music\s+video|m/?v|video\s*klip|klip|official\s+clip|clip\s+officiel|videoclip)\b', re.I)
_ALBUM_DIS = re.compile(r'\b(live|canl[ıi]|konser|concert|akustik|acoustic|unplugged|senfoni|symphon\w*|reworks?|remix(es)?|mix)\b', re.I)
_STUDYO_COK = {}     # 1.4.4b: (sanatçı, parça) -> (en kısa, en uzun) eşleşen Deezer süresi
_STUDYO_OB = {}      # (sanatçı, parça) normalize -> Deezer süresi (0 = bulunamadı)
_SURUM_OB = {}       # url -> güncelleme dict (boş = değişiklik yok)
_SURUM_KILIT = threading.Lock()
_SURUM_SURUYOR = {}


def studyo_sure(sanatci, parca, okuyucu=None):
    """Deezer'daki stüdyo kaydının süresi (sn) ya da 0. Önbellekli; ağ hatası önbelleğe yazılmaz."""
    from urllib.parse import quote
    k = (_norm_ad(sanatci), _norm_ad(_parca_cekirdek(parca)))
    if not k[0] or not k[1]: return 0
    with _SURUM_KILIT:
        if k in _STUDYO_OB: return _STUDYO_OB[k]
    pc = _parca_cekirdek(parca)
    sure, ag = 0, False
    # önce gelişmiş sorgu (daha isabetli), boşsa düz sorgu (gelişmiş sorgu Deezer'da sık sık boş dönüyor)
    for q in ('artist:"%s" track:"%s"' % (sanatci, pc), '%s %s' % (sanatci, pc)):
        d = _dz('/search?limit=10&q=' + quote(q), okuyucu=okuyucu)
        if not d: continue
        ag = True
        hep = []
        for t in d.get('data') or []:
            ad = t.get('title') or ''
            if _SURUM_RE.search(ad) and not _SURUM_RE.search(parca): continue
            if _ad_benzer((t.get('artist') or {}).get('name'), sanatci) < .85: continue
            if _ad_benzer(_parca_cekirdek(t.get('title_short') or ad), pc) < .8: continue
            if not int(t.get('duration') or 0): continue
            if not sure: sure = int(t['duration'])
            # belirsizlik: yalnız aynı adlı stüdyo kayıtları (mix/canlı/konser albümleri sayılmaz)
            if _norm_ad(ad) == _norm_ad(t.get('title_short') or ad) and not _ALBUM_DIS.search((t.get('album') or {}).get('title') or ''):
                hep.append(int(t['duration']))
        if sure:
            with _SURUM_KILIT: _STUDYO_COK[k] = (min(hep), max(hep)) if hep else (sure, sure)
            break
    if not ag: return 0
    with _SURUM_KILIT: _STUDYO_OB[k] = sure
    return sure


def studyo_belirsiz(sanatci, parca):
    """Deezer'da aynı parçanın süreleri >3 sn farklı birden çok sürümü var mı (studyo_sure sonrası)."""
    k = (_norm_ad(sanatci), _norm_ad(_parca_cekirdek(parca)))
    with _SURUM_KILIT: v = _STUDYO_COK.get(k)
    return bool(v) and v[1] - v[0] > STUDYO_TOL + 1


def _yt_mi(u):
    u = str(u or '')
    return ('youtube.com/watch' in u or 'youtu.be/' in u) and not os.path.exists(u)


def surum_duzelt(s, arayici=None, okuyucu=None):
    """Şarkı dict'ini (yerinde) stüdyo sürümüne çevirir; s['studyo'] = stüdyo süresi (0 bilinmiyor).
    Tekrar çağrı anında (önbellek). Yerel/dz:/YouTube dışı: dokunulmaz."""
    if s.get('surum_ok') or s.get('yerel') or not _yt_mi(s.get('url')): return s
    u = s['url']
    while True:
        with _SURUM_KILIT:
            v = _SURUM_OB.get(u)
            if v is not None: break
            ev = _SURUM_SURUYOR.get(u)
            if ev is None: ev = _SURUM_SURUYOR[u] = threading.Event(); sahip = True
            else: sahip = False
        if not sahip:
            ev.wait(10)
            with _SURUM_KILIT: v = _SURUM_OB.get(u)
            if v is None: v = {}
            break
        try: v = _surum_bul(s, arayici, okuyucu)
        except Exception as e:
            gunluk('surum hata', e); v = None
        finally:
            with _SURUM_KILIT:
                if v is not None: _SURUM_OB[u] = v
                _SURUM_SURUYOR.pop(u, None)
            ev.set()
        v = v or {}
        break
    if s.get('surum_gec'):   # 1.5.1b: çalma beklemeden başladı: çalınan adres/süre değişmez
        v = {k: x for k, x in v.items() if k in ('studyo', 'belirsiz', 'kotu')}
    s.update(v); s['surum_ok'] = True
    return s


def _surum_bul(s, arayici=None, okuyucu=None):
    b = s.get('baslik', '') or ''
    a, p = baslik_ayir(b, s.get('kanal', ''))
    if a and ' ' not in a and not re.search(r'\s[-–—|]\s', temiz_baslik(b)): a = kanal_sanatci(a, okuyucu)
    if not a or not p or kotu_surum(b, s.get('kanal', ''), ''): return {'studyo': 0, 'kotu': True}
    st0 = int(s.get('studyo') or 0)
    st = st0 or studyo_sure(a, p, okuyucu)
    su = int(s.get('sure') or 0)
    if not st: return {'studyo': 0}
    if st0: studyo_sure(a, p, okuyucu)          # belirsizlik bilgisi için (önbellekli)
    if studyo_belirsiz(a, p): return {'studyo': st, 'belirsiz': True}   # 1.4.4b: birden çok sürüm: değiştirme, düz söz
    if su and abs(su - st) <= STUDYO_TOL: return {'studyo': st}
    try: sonuc = (arayici or ara)(f'{a} - {p}', 8) or []
    except Exception: return None      # ağ hatası: önbelleğe yazma
    aday = []
    for x in sonuc:
        xs = int(x.get('sure') or 0)
        if not xs or abs(xs - st) > STUDYO_TOL or x.get('url') == s.get('url'): continue
        ok, puan, _ = yt_dogrula(a, p, st, x)
        if not ok: continue
        aday.append((puan, x))
    if not aday: return {'studyo': st}
    m = max(aday, key=lambda t: t[0])[1]
    gunluk('surum: stüdyo', s.get('url', '')[-11:], su, '->', m.get('url', '')[-11:], m.get('sure'), 'dz', st)
    v = {'url': m['url'], 'sure': int(m.get('sure') or 0), 'studyo': st, 'klip_url': s.get('url'),
         'surum_baslik': m.get('baslik', ''), 'surum_kanal': m.get('kanal', '')}
    if m.get('id'): v['id'] = m['id']
    return v


def senkron_guvenilir(s, sure=None, lrc=None):
    """Senkron söz gösterilebilir mi? Stüdyo süresi biliniyor ve çalınan sürüm ±STUDYO_TOL içinde; ya da
    stüdyo süresi bilinmiyor ve sürüm klip değil (eski davranış).
    1.5.14: LRCLIB kaydının süresi çalınan süreyle ±SOZ_SURE_TOL tutuyorsa (doğrudan kanıt) Deezer'daki
    çoklu sürüm ('belirsiz') / klip / doğrulanmamış şüphesi senkronu düşürmez (Madonna, Eminem)."""
    if s.get('yerel') or not _yt_mi(s.get('url')): return True
    if s.get('kotu'): return False
    if kotu_surum(s.get('surum_baslik') or s.get('baslik') or '', s.get('surum_kanal') or s.get('kanal') or ''): return False
    su = _sayi(s.get('sure') if sure is None else sure); st = _sayi(s.get('studyo'))
    ld = _sayi(LRC_SURE.get(lrc)) if lrc else 0
    if ld and su and abs(ld - su) <= SOZ_SURE_TOL and lrc_sureye_sigar(lrc, su): return True
    if s.get('belirsiz') or s.get('dogrulanmamis'): return False
    if st and su: return abs(su - st) <= STUDYO_TOL + 1
    return not _KLIP.search(s.get('baslik') or '')


def _dz_satir(grup, a, p, sure, pop=0):
    u = 'dz:' + _norm_ad(a) + '|' + _norm_ad(p)
    x = {'baslik': f'{a} - {p}', 'kanal': a, 'sure': int(sure or 0), 'url': u, 'oneri_grup': grup,
         'dz': {'a': a, 'p': p, 'sure': int(sure or 0)}, 'pop': pop}
    with _DZ_KILIT: _DZ_SATIR[u] = x
    return x


def dz_grafigi(sanatci, parca='', okuyucu=None, ayni_adet=12, benzer_sanatci=8, tur_sanatci=4, her=3, ilerleme=None,
               populer_adet=6):
    """benzerlik_grafigi'nin satır döndüren, süreli ve aşamalı hâli. ilerleme(satırlar) aynı sanatçı gelince."""
    from concurrent.futures import ThreadPoolExecutor
    a = deezer_sanatci_ortak(sanatci, okuyucu)
    if not a: return []
    aid = a['id']; pn = _norm_ad(_parca_cekirdek(parca)); pc = oneri_baslik(parca)
    with ThreadPoolExecutor(3) as ex:   # top + related + popüler liste aynı anda
        f_top = ex.submit(_dz, f'/artist/{aid}/top?limit={ayni_adet + 8}', 5, okuyucu)
        f_rel = ex.submit(_dz, f'/artist/{aid}/related?limit={benzer_sanatci}', 5, okuyucu)
        f_pop = ex.submit(_dz, f'/chart/0/tracks?limit={populer_adet + 10}', 5, okuyucu) if populer_adet else None
        top = f_top.result().get('data') or []
        out = []
        for i, t in enumerate(top):
            b = t.get('title_short') or t.get('title') or ''
            k = _norm_ad(_parca_cekirdek(b))
            if not k or (pn and (k == pn or k.startswith(pn) or pn.startswith(k))) or _KOTU_SURUM.search(t.get('title') or '') \
                    or (pc and oneri_baslik(b) == pc):
                continue
            out.append(_dz_satir('a', a['name'], b, t.get('duration'), len(top) - i))
        out = out[:ayni_adet]
        if ilerleme and out:   # ilk satırlar: aynı sanatçı gelir gelmez
            try: ilerleme(list(out))
            except Exception: pass
        iliskili = (f_rel.result().get('data') or [])[:benzer_sanatci]
    gor_s = {_norm_ad(r.get('name')) for r in iliskili} | {_norm_ad(a['name'])}
    with ThreadPoolExecutor(12) as ex:   # 2. derece benzerler + benzerlerin popülerleri tek dalgada
        f2 = [ex.submit(_dz, f"/artist/{r['id']}/related?limit=6", 5, okuyucu) for r in iliskili[:3]]
        ft = [ex.submit(_dz, f"/artist/{r['id']}/top?limit={her + 3}", 5, okuyucu) for r in iliskili]
        ikinci = [f.result().get('data') or [] for f in f2]
        tur = []
        for gl in ikinci:
            for g in gl:
                if _norm_ad(g.get('name')) not in gor_s and len(tur) < tur_sanatci:
                    gor_s.add(_norm_ad(g.get('name'))); tur.append(g)
        fb = [ex.submit(_dz, f"/artist/{r['id']}/top?limit={her + 3}", 5, okuyucu) for r in tur]   # tops_c ile örtüşür
        tops_c = [f.result().get('data') or [] for f in ft]
        tops_b = [f.result().get('data') or [] for f in fb]
    for grup, rs, tl_ in (('c', iliskili, tops_c), ('b', tur, tops_b)):
        for r, tl in zip(rs, tl_):
            k = 0
            for j, t in enumerate(tl):
                if _KOTU_SURUM.search(t.get('title') or ''): continue
                out.append(_dz_satir(grup, r.get('name', ''), t.get('title_short') or t.get('title') or '',
                                     t.get('duration'), len(tl) - j)); k += 1
                if k >= her: break
    if f_pop is not None:   # 1.4.6b: birkaç güncel popüler şarkı (grup 'p')
        try: pl = f_pop.result().get('data') or []
        except Exception: pl = []
        k = 0
        for j, t in enumerate(pl):
            b = t.get('title_short') or t.get('title') or ''
            ad = (t.get('artist') or {}).get('name', '')
            if not b or not ad or _KOTU_SURUM.search(t.get('title') or '') or _norm_ad(ad) in gor_s: continue
            out.append(_dz_satir('p', ad, b, t.get('duration'), len(pl) - j)); k += 1
            if k >= populer_adet: break
    return out


def deezer_sanatci_ortak(ad, okuyucu=None):
    """1.4.6b: 'Imanbek & BYOR', 'A x B', 'A, B' gibi ortak adlarda tam ad yoksa sıradaki tek sanatçı denenir."""
    a = deezer_sanatci(ad, okuyucu)
    par = [x.strip() for x in _SANATCI_AYRAC.split(ad or '') if x.strip()]
    # 1.4.8b: Deezer'de 'Shakira, Burna Boy' gibi boş ortak kayıtlar var (az hayran, top/related yok):
    # ortak ad ancak gerçek bir grupsa (çok hayran) kullanılır, yoksa tek sanatçılara geçilir
    if a and (len(par) < 2 or (a.get('nb_fan') or 0) >= 20000): return a
    # 1.5.0: tek sanatçılarda da az hayranlı adaş kayıt (ör. 'ROSÉ' -> 80 hayranlı 'Rosé') atlanır;
    # ilk büyük (>=20000 hayran) sanatçı, yoksa ilk bulunan
    yedek = None
    for x in par if len(par) > 1 else []:
        b = deezer_sanatci(x, okuyucu)
        if b and (b.get('nb_fan') or 0) >= 20000: return b
        yedek = yedek or b
    if yedek: return yedek
    if a: return a
    # kanal adı ekleri: 'EminemMusic', 'TARKAN Official', 'DumanTV', 'X Records' -> asıl sanatçı
    yalin = re.sub(r'(?i)\s*(official|music|müzik|muzik|tv|vevo|records|channel|kanal[ıi]?|resmi)$', '', (ad or '').strip())
    if yalin and yalin != (ad or '').strip() and len(_norm_ad(yalin)) >= 3:
        return deezer_sanatci_ortak(yalin, okuyucu)
    return None


def kisisel_profil(dinlemeler, atla_sn=30):
    """Dinleme kayıtlarından: sanatçı ağırlığı (bitirilen/uzun dinlenen), atlanan parçalar (<30 sn)."""
    sanatci, atlanan, bitti = {}, {}, {}
    for d in dinlemeler or []:
        a = _norm_ad(d.get('a')); b = _norm_ad(_parca_cekirdek(d.get('b')))
        if not a: continue
        if d.get('sn', 0) < atla_sn:
            atlanan[(a, b)] = atlanan.get((a, b), 0) + 1
            sanatci[a] = sanatci.get(a, 0) - .3
        else:
            sanatci[a] = sanatci.get(a, 0) + 1
            bitti[(a, b)] = bitti.get((a, b), 0) + 1
    return {'sanatci': sanatci, 'atlanan': atlanan, 'bitti': bitti}


def _yakin_baslik(a, b):
    a, b = _norm_ad(_parca_cekirdek(a)), _norm_ad(_parca_cekirdek(b))
    if not a or not b: return False
    if a == b or (min(len(a), len(b)) >= 5 and (a in b or b in a)): return True
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() >= .88


def senin_icin_sirala(satirlar, profil=None, haric=(), gizli=None, n=18, en_cok_ardisik=3, ilk_blok=None):
    """Kişiselleştir + çeşitlendir. 1.4.6b: aynı sanatçı/benzer tarz/popüler ~40/45/15 iç içe; çalan şarkının ve
    listedekilerin her sürümü (remix, sped up...) atılır. Benzer tarz içinde: ağırlıklı, aynı sanatçı
    art arda en çok `en_cok_ardisik`, yakın-kopya başlık yok, <30 sn atlananlar geriye."""
    import math as _m
    profil = profil or {'sanatci': {}, 'atlanan': {}, 'bitti': {}}
    haric_k = set()
    for h in haric or []:
        if h: haric_k |= sarki_anahtarlari(h)
    gor_b, temiz, gor_o = [], [], []
    haric_o = [oneri_anahtari(h) for h in haric or [] if h]
    for x in satirlar:
        d = x.get('dz') or {}
        a, p = d.get('a') or baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))[0], d.get('p') or x.get('baslik', '')
        if sarki_anahtarlari(x) & haric_k or (gizli and gizli(x)): continue
        if x.get('sure') and not 60 <= x['sure'] <= 900: continue
        if any(_yakin_baslik(p, q) for q in gor_b): continue
        k_ = oneri_anahtari(x)
        if any(ayni_sarki(k_, h) for h in haric_o) or any(ayni_sarki(k_, o) for o in gor_o): continue
        gor_b.append(p); gor_o.append(k_)
        an, pn = _norm_ad(a), _norm_ad(_parca_cekirdek(p))
        puan = _m.log1p(max(0, x.get('pop', 0))) * .4
        puan += _m.log1p(max(0.0, profil['sanatci'].get(an, 0))) * .8 - (.6 if profil['sanatci'].get(an, 0) < 0 else 0)
        puan += .5 * min(2, profil['bitti'].get((an, pn), 0))
        puan -= 2.0 * profil['atlanan'].get((an, pn), 0)
        temiz.append((puan, x, an))
    # 1.4.6b: aynı sanatçı ~%40, benzer tarz (c+b) ~%45, popüler ~%15, iç içe; ilk_blok verilirse önce o kadar aynı sanatçı
    ayni = [t for t in sorted(temiz, key=lambda t: -t[0]) if t[1].get('oneri_grup') == 'a']
    pop = [t for t in sorted(temiz, key=lambda t: -t[0]) if t[1].get('oneri_grup') == 'p']
    diger = sorted([t for t in temiz if t[1].get('oneri_grup') not in ('a', 'p')], key=lambda t: -t[0])
    out = [t[1] for t in ayni[:ilk_blok or 0]]; ayni = ayni[ilk_blok or 0:]
    # benzer tarz: aynı sanatçı art arda en çok en_cok_ardisik, yakın puanlıysa farklı sanatçı öne
    kalan, benz, son, seri = list(diger), [], None, 0
    while kalan:
        i = 0
        if kalan[0][2] == son:
            for j, t in enumerate(kalan):
                if t[2] != son and (seri >= en_cok_ardisik or t[0] >= kalan[0][0] - .5):
                    i = j; break
        t = kalan.pop(i)
        seri = seri + 1 if t[2] == son else 1; son = t[2]
        benz.append(t)
    gr = {'a': [t[1] for t in ayni], 'c': [t[1] for t in benz], 'p': [t[1] for t in pop]}
    return (out + oneri_karistir(gr, n - len(out), ONERI_ORAN))[:n]


def senin_icin_hizli(sarki, okuyucu=None, haric=(), gizli=None, n=18, profil=None, ilerleme=None):
    """1.4.0: yalnız Deezer -> 'dz:' satırları (YouTube eşlemesi dokununca / ön çözümde). Ağ yoksa []."""
    sanatci, parca = baslik_ayir(sarki.get('baslik', ''), sarki.get('kanal', ''))
    if not sanatci: return []
    haric = [sarki] + list(haric or [])
    ara_ = (lambda s: ilerleme(senin_icin_sirala(s, profil, haric, gizli, n))) if ilerleme else None
    sat = dz_grafigi(sanatci, parca, okuyucu=okuyucu, ilerleme=ara_)
    return senin_icin_sirala(sat, profil, haric, gizli, n) if sat else []


# ---------- 1.4.0: sanatçı fotoğrafları (Deezer, disk LRU ~20 MB) ----------
AVATAR = {'klasor': None}
AVATAR_SINIR = 20 * 1024 * 1024
_AVATAR_KILIT = threading.Lock()
_AVATAR_YOK = {}   # norm ad -> zaman (bulunamadı; 1 gün tekrar sorulmaz)


def avatar_ayarla(klasor):
    os.makedirs(klasor, exist_ok=True); AVATAR['klasor'] = klasor
    try:
        with open(os.path.join(klasor, 'yok.json'), encoding='utf-8') as f: _AVATAR_YOK.update(json.load(f))
    except Exception: pass


def _avatar_yol(ad):
    import hashlib
    return os.path.join(AVATAR['klasor'], hashlib.sha1(_norm_ad(ad).encode()).hexdigest()[:20] + '.jpg')


def avatar_onbellekte(ad):
    k = AVATAR['klasor']
    if not k or not _norm_ad(ad): return None
    y = _avatar_yol(ad)
    return y if os.path.exists(y) else None


def _avatar_buda():
    k = AVATAR['klasor']
    try:
        d = [(os.path.getmtime(p), os.path.getsize(p), p) for p in
             (os.path.join(k, f) for f in os.listdir(k) if f.endswith('.jpg'))]
    except Exception: return
    toplam = sum(x[1] for x in d)
    for _, b, p in sorted(d):   # en uzun süredir kullanılmayan önce
        if toplam <= AVATAR_SINIR: break
        try: os.remove(p); toplam -= b
        except Exception: pass


_YT_ID = re.compile(r'(?:youtu\.be/|[?&]v=|/shorts/|/embed/)([A-Za-z0-9_-]{11})')


def kapak_kaynagi(s, sanatci=''):
    """Medya kartı kapağı: YouTube küçük resmi -> Deezer kapağı/sanatçı fotosu -> önbellekteki sanatçı fotosu -> ''.
    Ağ YOK (yalnız adres/yerel yol üretir); indirme + 512 px + disk önbelleği Java'da arka planda."""
    if not isinstance(s, dict): return ''
    m = _YT_ID.search(str(s.get('url', '')))
    if m: return 'https://i.ytimg.com/vi/%s/hqdefault.jpg' % m.group(1)
    for k in ('kapak', 'resim', 'cover', 'foto'):
        v = s.get(k)
        if isinstance(v, str) and (v.startswith('http') or os.path.isfile(v)): return v
    try:
        if sanatci and AVATAR.get('klasor'):
            y = _avatar_yol(sanatci)
            if os.path.exists(y): return y
    except Exception: pass
    return ''


def sanatci_foto(ad, okuyucu=None, indirici=None):
    """Yerel dosya yolu ya da None. Önbellek -> Deezer picture_medium/big. Arayüz iş parçacığında ÇAĞRILMAZ."""
    k = AVATAR['klasor']; n = _norm_ad(ad)
    if not k or not n: return None
    y = _avatar_yol(ad)
    if os.path.exists(y):
        try: os.utime(y)   # LRU: kullanım zamanı
        except Exception: pass
        return y
    if time.time() - _AVATAR_YOK.get(n, 0) < 86400: return None
    a = deezer_sanatci(ad, okuyucu)
    resim = a and (a.get('picture_medium') or a.get('picture_big'))
    if not resim or '/artist//' in resim:   # Deezer'in boş yer tutucusu
        _AVATAR_YOK[n] = time.time()
        with _AVATAR_KILIT:
            try:
                with open(os.path.join(k, 'yok.json'), 'w', encoding='utf-8') as f: json.dump(_AVATAR_YOK, f)
            except Exception: pass
        return None
    try:
        veri = (indirici or ac)(resim, 6)
        if not veri or len(veri) < 200: return None
        tmp = y + '.%d.tmp' % threading.get_ident()
        with open(tmp, 'wb') as f: f.write(veri)
        os.replace(tmp, y)
    except Exception as e:
        gunluk('avatar hata', ad, e); return None
    with _AVATAR_KILIT: _avatar_buda()
    return y if os.path.exists(y) else None


def arama_sanatcilari(sonuclar, tespit=None, adet=8):
    """Arama sonuçlarından SANATÇILAR satırı: tespit edilen önce, sonra sonuçlardaki ayrı sanatçılar."""
    out, gor = [], set()
    for ad in ([tespit] if tespit else []) + [baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))[0] for x in sonuclar or []]:
        ad = re.sub(r'\s*-\s*Topic$|VEVO$|\s*Official$', '', (ad or '').strip(), flags=re.I).strip()
        n = _norm_ad(ad)
        if not n or n in gor or len(ad) > 40: continue
        gor.add(n); out.append(ad)
        if len(out) >= adet: break
    return out
