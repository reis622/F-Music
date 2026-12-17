# -*- coding: utf-8 -*-
"""Oynatma denetçisi: kuyruk, otomatik geçiş, radyo, hata/takılma kurtarma, kalıcılık.

Kivy'den bağımsızdır. Oynatıcı olayları (bitti, hata, takildi, sonraki, onceki, yeniden_yukle,
hazir, durum) Java ana iş parçacığından gelir; burada tek bir işçi iş parçacığına aktarılır.
Böylece ekran kilitliyken / uygulama arka plandayken (Kivy Clock uyurken) de kuyruk ilerler."""
import queue, threading, time, traceback

import core


class Denetci:
    def __init__(self, depo, oynatici_fab, bildir, ayar):
        """oynatici_fab(olay_cb) -> Oynatici; bildir(ad, **veri) arayüze haber verir (her iş parçacığından);
        ayar() -> güncel ayarlar sözlüğü (radyo, eq ...)."""
        self.depo = depo
        self.bildir = bildir
        self.ayar = ayar
        self.kilit = threading.RLock()
        self._olaylar = queue.Queue()
        k = depo.kuyruk_oku()
        self.kuyruk = core.Kuyruk(k['sarkilar'], k['indeks'])
        self.son_konum = k['konum']        # yeniden açılışta kaldığı yer
        self.calan = k.get('calan') or self.kuyruk.mevcut    # şu an yüklü/çalan şarkı (kuyruktan silinse de)
        if self.calan is not None and not self.calan.get('sure') and k.get('sure'):
            self.calan = dict(self.calan, sure=int(k['sure']))   # süre saklanır: açılışta 0:00 görünmez
        self.nesil = 0
        self._aday = {}
        self._deneme = {}
        self.radyo_araniyor = False
        # 1.4.0: çalma kaynağı: {'sarkilar': [...], 'karisik': bool} = liste modu (sonda başa sarar, öneri eklenmez);
        # None = tek şarkı/arama (kuyruk önerilerle kendiliğinden dolar, asla kurumaz)
        try: self.kaynak = depo.oku('kuyruk_kaynak', None) or None
        except Exception: self.kaynak = None
        self.oneri_fab = None          # app atar: (calan, haric_urller) -> [şarkı]; yoksa akilli_doldur
        self._dolduruluyor = False; self._bekleyen = False
        self._gecmis = []              # bu oturumda çalınanlar (Önceki için)
        # 1.5.0: 'Çalındı' günlüğü: bu kuyruk oturumunda KULLANICININ kuyruğa eklediği ('kk') ve çalınıp geçilen
        # şarkılar (öneriler/oto asla); kuyruk durumuyla saklanır, kuyruk temizlenince ya da kullanıcı kuyruğu bitince sıfırlanır
        try: self.calindi = [x for x in (depo.oku('kuyruk_calindi', []) or []) if isinstance(x, dict) and isinstance(x.get('url'), str)][-self.CALINDI_SINIR:]
        except Exception: self.calindi = []
        self._geri_gidiyor = False
        self.oynatici = oynatici_fab(self.olay)
        self._isci = threading.Thread(target=self._dongu, name='denetci', daemon=True)
        self._isci.start()

    # ---------------------------------------------------------------- olay hattı
    def olay(self, ad, deger=0):
        """Java/oynatıcıdan gelen olay. Bloklamaz."""
        self._olaylar.put((ad, deger))

    def _dongu(self):
        while True:
            ad, deger = self._olaylar.get()
            try:
                self._isle(ad, deger)
            except Exception:
                traceback.print_exc()

    def bekle(self, sure=2.0):
        """Test yardımcısı: olay kuyruğu boşalana kadar bekle."""
        t = time.time() + sure
        while time.time() < t and not self._olaylar.empty():
            time.sleep(0.01)
        time.sleep(0.05)

    def _isle(self, ad, deger):
        if ad == 'bitti':
            if self.ayar().get('tekrar') and self.calan:     # 1.4.0: tek şarkı tekrar
                self.cal(self.calan); return
            self.sonraki(otomatik=True)
        elif ad == 'uyku_bitti':
            self.kaydet(); self.bildir('uyku')
        elif ad in ('hata', 'takildi', 'zaman_asimi'):
            self._kurtar(deger / 1000.0, ad)
        elif ad == 'sonraki':
            self.sonraki()
        elif ad == 'onceki':
            self.onceki(zorla=True)
        elif ad == 'yeniden_yukle':
            s = self.calan or self.kuyruk.mevcut
            if s: self.cal(s, bas=deger / 1000.0 or self.son_konum)
        elif ad == 'hazir':
            try: self.oynatici.eq_uygula(self.ayar().get('eq', 'Normal'), deger or None)
            except Exception: pass
            try: self.oynatici.normalize_uygula(bool(self.ayar().get('normalize', True)), deger or None)
            except Exception: pass
            a = self.ayar(); self.oynatici.ses_ayarla(a.get('ses', 100), a.get('sessiz', False))
            self.bildir('hazir'); self.kaydet()   # süre öğrenildi: sakla
        elif ad == 'durum':
            self.bildir('durum', caliyor=bool(deger))
            if not deger: self.kaydet()

    # ---------------------------------------------------------------- çalma
    COZUM_SINIR = 15.0      # sn: akış çözümü bundan uzun sürerse açık hata + kurtarma
    SOZ_ONBELLEK_SURUM = 4   # 1.4.4: stüdyo sürümü seçimi -> eski (klip) kayıtları bir kez atılır
    SURUM_DUZELT = True      # 1.4.4: çalmadan önce stüdyo sürümüne geç (core.surum_duzelt)
    SOZ_ONBELLEK_SINIR = 5 * 1024 * 1024   # 1.4.0: bayt (LRU); bulunan sözler süresiz

    def cal(self, s, bas=0.0):
        if not s: return
        if str(s.get('url', '')).startswith('dz:'):   # 1.4.0: Senin için satırı: YouTube eşlemesi tembel
            m = core.dz_esle_onbellek(s)
            if m:
                s.update(m); s.pop('dz', None)
            else:
                return self._dz_esle_cal(s, bas)
        sanatci, parca = core.baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
        onceki_c = self.calan
        self._calindi_isle(onceki_c, s)
        if onceki_c is not None and onceki_c is not s and not self._geri_gidiyor and onceki_c.get('url') != s.get('url'):
            self._gecmis = (self._gecmis + [onceki_c])[-50:]
        self._geri_gidiyor = False
        with self.kilit:
            # nesil artışı + "çözüm başladı" bildirimi KİLİT ALTINDA: eski şarkının _yukle'si
            # (kontrol + yukle de kilit altında) bunların arasına giremez -> eski şarkı geri gelmez.
            self.nesil += 1; nesil = self.nesil
            self.calan = s
            self._deneme[nesil] = 0
            self._aday = {}
            self.son_konum = 0.0
            kb = core.bildirim_basligi(s)   # 1.4.2: yalnız parça adı; sanatçı alt satırda
            self.oynatici.cozum_basladi(kb, sanatci)
            # kapak: aynı kilit/sıra -> Java'da cozumBasladi'den hemen sonra; eski şarkının resmi asla görünmez
            try: self.oynatici.kapak(core.kapak_kaynagi(s, sanatci), kb, sanatci)
            except Exception: pass
        # Sözler HEMEN (önbellekten anında) ve akış çözümüyle paralel; çalmayı asla bekletmez.
        # 'sarki' olayı ÖNCE kuyruğa girer (arayüz sözleri sıfırlar); anında gelen önbellekli söz onu ezmesin.
        self.bildir('sarki', sarki=s)
        self.bildir('yukleniyor', deger=True)
        threading.Thread(target=self._soz, args=(s, nesil), daemon=True, name='soz').start()
        threading.Thread(target=self._yukle, args=(s, nesil, bas, False), daemon=True, name='akis').start()
        try: self.depo.gecmise_ekle(s)
        except Exception: pass
        try:
            k = self.depo.oku('karisik_aktif', {}).get('k')
            if k: self.depo.karisik_calindi(k, s.get('url'))
        except Exception: pass
        self.kaydet(canli=False)   # eski şarkının konum/süresi yeni şarkıya yazılmasın
        self.doldur_kontrol()
        self._liste_on_getir()

    def _dz_esle_cal(self, s, bas):
        """Eşleme arka planda; bu arada başka şarkı seçilirse sonuç atılır."""
        with self.kilit:
            self.nesil += 1; nesil = self.nesil; self.calan = s
            self.oynatici.cozum_basladi(core.bildirim_basligi(s), core.sarki_sanatcisi(s))
        self.bildir('sarki', sarki=s); self.bildir('yukleniyor', deger=True)

        def is_():
            m = core.dz_esle(s)
            if nesil != self.nesil: return
            if m:
                s.update(m); s.pop('dz', None); self.cal(s, bas)
            else:
                # 1.4.8: dz_esle artık başlığı tutan her sonucu döndürür; buraya yalnız arama hiç sonuç
                # vermezse (ya da ağ hatasında) gelinir; doğrulanamadı diye şarkı atlanmaz.
                self.bildir('yukleniyor', deger=False)
                self.bildir('hata', mesaj='Bu şarkı bulunamadı (arama sonuç vermedi), sonraki')
                self.oynatici.cozum_hata(); self._atla_sonra(nesil)
        threading.Thread(target=is_, daemon=True, name='dzEsle').start()

    # ---------- söz önbelleği (bellek + depo) ----------
    def _soz_onbellek(self):
        if getattr(self, '_soz_ob', None) is None:
            try:
                # 1.4.3: önbellek sürümü; 1.4.2'de oluşan kayıtlar bir kez atılır (sözler yeniden alınır)
                if self.depo.oku('soz_onbellek_surum', 0) != self.SOZ_ONBELLEK_SURUM:
                    self.depo.yaz('soz_onbellek', {}); self.depo.yaz('soz_onbellek_surum', self.SOZ_ONBELLEK_SURUM)
                self._soz_ob = dict(self.depo.oku('soz_onbellek', {}) or {})
            except Exception: self._soz_ob = {}
        return self._soz_ob

    def soz_onbellekte(self, url):
        return url in self._soz_onbellek()

    @staticmethod
    def _soz_boyut(k, v):
        return len(k) + len((v[0] or '').encode('utf-8')) + 24

    def _soz_sakla(self, url, lrc):
        ob = self._soz_onbellek()
        ob[url] = [lrc or '', int(time.time())]
        if lrc and core.LRC_SURE.get(lrc): ob[url].append(core.LRC_SURE[lrc])   # 1.4.8: hizalama referansı için (eski kayıtlar 2 öğeli kalır)
        toplam = sum(self._soz_boyut(k, v) for k, v in ob.items())
        if toplam > self.SOZ_ONBELLEK_SINIR:   # en uzun süredir kullanılmayanlar atılır
            for k in sorted(ob, key=lambda k: ob[k][1]):
                if toplam <= self.SOZ_ONBELLEK_SINIR or k == url: continue
                toplam -= self._soz_boyut(k, ob.pop(k))
        try: self.depo.yaz('soz_onbellek', ob)
        except Exception: pass

    def soz_getir(self, s, sure=None):
        """Önbellek -> LRCLIB (paralel). Bulunamadı da önbelleğe yazılır (1 gün) ki tekrar beklenmesin."""
        url = s.get('url')
        v = self._soz_onbellek().get(url)
        if v is not None and (v[0] or time.time() - v[1] < 3600):   # 1.4.5: 'bulunamadı' 1 sa (eski: 1 gün)
            if v[0] and time.time() - v[1] > 3600:   # LRU: kullanım zamanını tazele (en çok saatte bir yazılır)
                v[1] = int(time.time())
                try: self.depo.yaz('soz_onbellek', self._soz_onbellek())
                except Exception: pass
            if v[0] and len(v) > 2 and v[2]: core.LRC_SURE[v[0]] = v[2]
            return self._soz_denetle(s, v[0] or None, sure)
        sure = s.get('sure') or 0 if sure is None else sure
        core.SOZ_DURUM.ag_hatasi = False
        lrc = core.soz_bul(s.get('baslik', ''), '' if s.get('yerel') else s.get('kanal', ''), sure)
        if url and not getattr(core.SOZ_DURUM, 'ag_hatasi', False): self._soz_sakla(url, lrc)   # ağ hatası 'yok' diye saklanmaz
        return self._soz_denetle(s, lrc, sure)

    def _soz_denetle(self, s, lrc, sure=None):
        """1.4.4 (B): çalınan sürüm stüdyo süresinden farklıysa / doğrulanamayan klipse senkron -> düz söz."""
        if lrc and core._LRC.search(lrc) and not core.senkron_guvenilir(s, sure or None, lrc):
            if s.get('url'): self.__dict__.setdefault('_ham_soz', {})[s['url']] = lrc   # 1.4.8: ses doğrulamasıyla geri yükseltme için
            return core.lrc_duz(lrc) or None
        return lrc

    @staticmethod
    def _sessiz(f, *a):
        try: f(*a)
        except Exception as e: core.gunluk('akis0 hata', e)

    def _surum(self, s):
        if self.SURUM_DUZELT:
            try: core.surum_duzelt(s)
            except Exception as e: core.gunluk('surum hata', e)

    def _soz(self, s, nesil):
        self._surum(s)
        if nesil != self.nesil: return
        sure = s.get('sure') or 0
        if s.get('yerel') and not sure and not self.soz_onbellekte(s.get('url')):
            for _ in range(20):
                time.sleep(0.3)
                if nesil != self.nesil: return
                sure = int(self.oynatici.sure() or 0)
                if sure: break
        ag = False
        try:
            lrc = self.soz_getir(s, sure); ag = not lrc and bool(getattr(core.SOZ_DURUM, 'ag_hatasi', False))
        except Exception as e:
            core.gunluk('soz hata', e); lrc = None; ag = True
        if nesil == self.nesil:
            satirlar, zamanli = core.soz_coz(lrc)   # tb145: ağ hatası ayrı bildirilir ('Sözler yüklenemedi'); önbelleğe yazılmaz -> sonraki çalışta yeniden denenir
            self.bildir('soz', satirlar=satirlar, zamanli=zamanli, url=s.get('url'), ag_hatasi=ag,
                       enstrumantal=lrc == core.ENSTRUMANTAL)
            if zamanli and satirlar and core.ZARF_CIKAR:
                threading.Thread(target=self._sessiz, args=(self._soz_hizala, s, nesil, lrc, satirlar),
                                 daemon=True, name='hiza').start()
            elif lrc and not zamanli and core.ZARF_CIKAR:
                ham = getattr(self, '_ham_soz', {}).get(s.get('url'))
                if ham and self._yukseltilebilir(s, ham, sure):
                    threading.Thread(target=self._sessiz, args=(self._soz_hizala, s, nesil, ham, core.soz_coz(ham)[0], True),
                                     daemon=True, name='hiza+').start()

    @staticmethod
    def _yukseltilebilir(s, ham, sure):
        """1.4.8: güvenilmez sayılıp düze çevrilen senkron söz, ses kanıtıyla geri alınabilir mi?
        Yalnız LRCLIB süresi çalınanla ±2 sn tutuyorsa ve sürüm canlı/remix (kotu) değilse."""
        ls = core.LRC_SURE.get(ham); su = core._sayi(sure or s.get('sure'))
        return bool(ls and su and abs(ls - su) <= 2 and not s.get('kotu') and not s.get('yerel'))

    def _soz_hizala(self, s, nesil, lrc, satirlar, yukselt=False):
        """1.4.8: Çalınan akışı, sözlerin ait olduğu stüdyo kaydıyla (LRCLIB süresi ≈) enerji zarfı üzerinden
        hizalar; video girişi/skeç/kısaltma kaydırmasını ölçüp söz zamanlarına ekler."""
        lrc_sure = core.LRC_SURE.get(lrc) or (None if yukselt else s.get('studyo'))   # önbellekten gelen sözde LRCLIB süresi yok
        if not lrc_sure or s.get('yerel') or not core._yt_mi(s.get('url')): return
        a, p = core.baslik_ayir(s.get('surum_baslik') or s.get('baslik', ''), s.get('kanal', ''))
        ref = core.hiza_ref_sec(s, lrc_sure, core.ara('%s - %s' % (a, p), 8))
        if not ref or nesil != self.nesil: return
        akis = core.akis_url(s['url']); ua = core.akis_ua(s['url'], akis)
        rakis = core.akis_url(ref['url']); rua = core.akis_ua(ref['url'], rakis)
        if nesil != self.nesil: return
        oz = core.ZARF_CIKAR(akis, ua, core.HIZA_ARA)
        rz = core.ZARF_CIKAR(rakis, rua, core.HIZA_REF_SN)
        ofs, guven = core.zarf_hizala(list(oz or []), list(rz or []), bant=core.ZARF_BANT)
        core.gunluk('hiza', s.get('url', '')[-11:], 'ref', ref.get('url', '')[-11:], ofs, '%.2f' % guven)
        if yukselt:
            # 1.4.8: düz söze düşen parça; çalınan ses, LRC süresindeki bağımsız kayıtla aynı zamanlamadaysa
            # (|kaydırma| ≤ HIZA_YUKSELT) senkron geri gelir. Büyük kaydırma = başka kurgu: düz kalır.
            if ofs is None or abs(ofs) > core.HIZA_YUKSELT or nesil != self.nesil: return
            yeni = core.lrc_kaydir(satirlar, ofs) if abs(ofs) >= 0.3 else list(satirlar)
            self.bildir('soz', satirlar=yeni, zamanli=True, url=s.get('url'), ag_hatasi=False); return
        if ofs is None or abs(ofs) < 0.3 or nesil != self.nesil: return
        yeni = core.lrc_kaydir(satirlar, ofs)
        if yeni[-1][0] > (s.get('sure') or 1e9) + core.SOZ_SURE_TOL: return   # kesilmiş sürüm: kaydırma yetmez
        self.bildir('soz', satirlar=yeni, zamanli=True, url=s.get('url'), ag_hatasi=False)

    SURUM_BEKLE = 1.5   # 1.5.1b: sn; sürüm denetimi çalmayı en fazla bu kadar bekletir

    ON_COZ_ILERI = 2     # 1.4.2: sıradaki 2 şarkı + bir önceki önceden çözülür

    def _on_coz_hedefler(self):
        with self.kilit:
            k = self.kuyruk; i = k.indeks
            ileri = [k.sarkilar[j] for j in range(i + 1, min(i + 1 + self.ON_COZ_ILERI, len(k.sarkilar))) if j >= 0]
            geri = k.sarkilar[i - 1] if i >= 1 else (self._gecmis[-1] if self._gecmis else None)
        return ileri, geri

    def _on_coz_bir(self, s, soz=False):
        u = str(s.get('url', '') or '')
        if not u: return
        if u.startswith('dz:'):
            core.ON_COZ.ekle_is(u, lambda s=s: core.dz_on_coz(s), 0); return
        core.on_coz(u)
        if self.SURUM_DUZELT and not s.get('surum_ok') and core._yt_mi(u):
            # 1.4.4: stüdyo sürümü denetimi de önceden; sürüm değişirse yeni adres de çözülür
            def surum_is(s=s, u=u):
                core.surum_duzelt(s)
                if s.get('url') != u: core.on_coz(s['url'])
            core.ON_COZ.ekle_is('surum:' + u, surum_is, 0)
        if soz and not self.soz_onbellekte(u) and not s.get('yerel'):
            def is_():
                try: self._surum(s); self.soz_getir(s)
                except Exception as e: core.gunluk('soz on_al hata', e)
            threading.Thread(target=is_, daemon=True, name='sozOnAl').start()

    def _on_coz_sonraki(self):
        ileri, geri = self._on_coz_hedefler()
        for n, s in enumerate(ileri):
            self._on_coz_bir(s, soz=(n == 0))
        if geri is not None and geri is not self.calan:
            self._on_coz_bir(geri)

    def _coz_sinirli(self, url, yedek=False):
        """core.akis_url, COZUM_SINIR sn üst sınırlı (aşılırsa TimeoutError)."""
        sonuc = {}

        def is_():
            try: sonuc['v'] = (core.akis_url(url, yedek=True) if yedek else core.akis_url(url))
            except Exception as e: sonuc['e'] = e
        t = threading.Thread(target=is_, daemon=True, name='coz'); t.start(); t.join(self.COZUM_SINIR)
        if 'v' in sonuc: return sonuc['v']
        if 'e' in sonuc: raise sonuc['e']
        raise TimeoutError('akış çözümü %d sn içinde bitmedi' % self.COZUM_SINIR)

    def _yukle(self, s, nesil, bas, soz, yedek=False, aday=None):
        """aday: (akis, ua) verilmişse çözmeden doğrudan o adres denenir (yedek akış)."""
        try:
            if aday:
                kaynak, ua = aday
            else:
                if not yedek and self.SURUM_DUZELT and not s.get('surum_ok') and core._yt_mi(s.get('url')):
                    # Deezer denetimi sürerken mevcut adres paralel çözülür: sürüm değişmezse ek gecikme yok
                    u0 = s['url']
                    threading.Thread(target=lambda: self._sessiz(core.akis_url, u0), daemon=True, name='akis0').start()
                    # 1.5.1b: sürüm denetimi (Deezer + YouTube araması) çalmayı en fazla SURUM_BEKLE sn bekletir.
                    # Deezer'da bulunmayan / sözü olmayan parçalarda iki sorgu + zaman aşımı çalmayı saniyelerce geciktiriyordu.
                    # Süre aşılırsa mevcut adres çalar; geç gelen sonuç adresi/süreyi DEĞİŞTİRMEZ (yalnız stüdyo bilgisi).
                    bitti = threading.Event()
                    threading.Thread(target=lambda: (self._surum(s), bitti.set()), daemon=True, name='surum').start()
                    if not bitti.wait(self.SURUM_BEKLE):
                        s['surum_gec'] = True
                        core.gunluk('surum bekleme aşıldı, mevcut adres çalınıyor', u0[-11:])
                if nesil != self.nesil: return
                kaynak = self._coz_sinirli(s['url'], yedek)
                ua = core.akis_ua(s['url'], kaynak)
        except Exception as e:
            core.gunluk('akis hata', s.get('url'), type(e).__name__, e)
            if nesil != self.nesil: return
            if not yedek:
                self.bildir('mesaj', mesaj='Akış alınamadı, yedek deneniyor…')
                return self._yukle(s, nesil, bas, soz, yedek=True)
            zaman = isinstance(e, TimeoutError) or 'zaman aşımı' in str(e)
            self.bildir('yukleniyor', deger=False)
            self.bildir('hata', mesaj='Çalınamadı: akış zaman aşımına uğradı' if zaman
                        else 'Çalınamadı: bağlantı yok ya da video kısıtlı')
            self.oynatici.cozum_hata()
            self._atla_sonra(nesil)
            return
        sanatci, _ = core.baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
        with self.kilit:
            if nesil != self.nesil: return      # bu arada başka şarkı seçildi: eskiyi ASLA yükleme
            self._aday[nesil] = kaynak
            self.oynatici.yukle(kaynak, core.bildirim_basligi(s),
                                sanatci, s.get('sure') or 0, bas, ua)
        self._on_coz_sonraki()

    def _atla_sonra(self, nesil):
        """Çalınamayan şarkıdan sonra (ağ yoksa sonsuz döngüye girmeden) bir kez ilerle."""
        def is_():
            time.sleep(2.5)
            if nesil == self.nesil and (self.kuyruk.kalan() > 0 or not self.liste_modu()):
                self.olay('sonraki')
        threading.Thread(target=is_, daemon=True).start()

    def _kurtar(self, konum, neden):
        """Akış hatası / hazırlık zaman aşımı / takılma. Sıra:
        1) aynı çözümden sıradaki aday akış (m4a -> diğer ses -> birleşik mp4), çözmeden, anında;
        2) önbelleği unutup yedek istemcilerle yeniden çöz; 3) açık hata + sonraki şarkı."""
        with self.kilit:
            nesil = self.nesil; s = self.calan
            n = self._deneme.get(nesil, 0)
            self._deneme[nesil] = n + 1
            simdiki = self._aday.get(nesil)
        if not s: return
        bas = max(0.0, konum - 1)
        if s.get('yerel'):
            self.bildir('yukleniyor', deger=False)
            self.bildir('hata', mesaj='Dosya çalınamadı'); self.sonraki(otomatik=True); return
        if n == 0 and core.akis_diskten(s.get('url')):
            # 1.4.0: önceki oturumdan önbellekli adres bozuk: bir kez sessizce yeniden çöz
            core.gunluk('önbellekli akış bozuk, yeniden çözülüyor', neden)
            core.akis_unut(s.get('url'))
            threading.Thread(target=self._yukle, args=(s, nesil, bas, False), daemon=True).start()
            return
        adaylar = core.akis_secenekleri(s.get('url'))
        urller = [a[0] for a in adaylar]
        if n < 4 and simdiki in urller and urller.index(simdiki) + 1 < len(urller):
            a = adaylar[urller.index(simdiki) + 1]
            core.gunluk('yedek akış', a[3], a[2], neden)
            self.bildir('mesaj', mesaj='Yedek akış deneniyor…' if neden != 'takildi' else 'Takıldı, yeniden bağlanılıyor…')
            threading.Thread(target=self._yukle, args=(s, nesil, bas, False, False, (a[0], a[1])), daemon=True).start()
        elif n < 5 and not getattr(self, '_yeniden_cozuldu', {}).get(nesil):
            self._yeniden_cozuldu = {nesil: True}
            self.bildir('mesaj', mesaj='Bağlantı koptu, yeniden deneniyor…')
            core.akis_unut(s.get('url'))
            threading.Thread(target=self._yukle, args=(s, nesil, bas, False, True), daemon=True).start()
        else:
            self.bildir('yukleniyor', deger=False)
            self.bildir('hata', mesaj='Çalınamadı: akış açılamadı (zaman aşımı), sonraki şarkı'
                        if neden == 'zaman_asimi' else 'Akış sürdürülemedi, sonraki şarkı')
            self.sonraki(otomatik=True)

    # ---------------------------------------------------------------- kuyruk
    def sec_ve_cal(self, sarkilar, i, karisik=False):
        if not karisik:
            try: self.depo.yaz('karisik_aktif', {})
            except Exception: pass
        with self.kilit:
            self.calindi = []; self._calindi_atla = True   # 1.5.0: yeni çalma kaynağı = yeni kuyruk oturumu
            self._liste_sonrasi = []; self._liste_nesil = getattr(self, '_liste_nesil', 0) + 1
            self.kuyruk.degistir(sarkilar, i)
            self.kaynak_ayarla({'sarkilar': [dict(x) for x in sarkilar], 'karisik': bool(karisik)})
        self.cal(self.kuyruk.mevcut)

    def simdi_cal(self, s):
        """Arama sonucu vb.: sıradakine ekle ve hemen çal."""
        with self.kilit:
            if not self.kuyruk.yer_var() and len(self.kuyruk.sarkilar) > self.kuyruk.indeks + 1:
                self.kuyruk.sarkilar.pop()   # dolu: en sondaki bekleyeni çıkar, istenen hemen çalsın
            # tek şarkı: önceki şarkıların otomatik önerileri atılır (kullanıcının kendi sıradakileri kalır)
            k = self.kuyruk; b = k.indeks + 1
            # 1.4.6: listeden tek şarkıya geçiş: listenin kalanı kullanıcı kuyruğu sayılmaz
            k.sarkilar[b:] = [] if self.liste_modu() else [x for x in k.sarkilar[b:] if not x.get('oto')]
            if self.kuyruk.siradakine_ekle(s): self.kuyruk.sonraki()
            else: self.kuyruk.degistir([s], 0)
            self.kaynak_ayarla(None)
        self.bildir('kuyruk')
        self.cal(self.kuyruk.mevcut)

    def kuyruga_ekle(self, s, siradaki=False):
        """True: eklendi; False: zaten kuyrukta; 'dolu': kuyruk sınırda (eklenmedi)."""
        with self.kilit:
            k = self.kuyruk; b = k.indeks + 1
            j = next((j for j in range(b, len(k.sarkilar)) if k.sarkilar[j].get('url') == s.get('url')), None)
            if j is not None:
                if not k.sarkilar[j].get('oto'): return False
                k.sarkilar.pop(j)   # 1.4.6: önerilerde bekliyordu: öneriden çıkıp kullanıcı kuyruğuna geçer
            s = {k: v for k, v in s.items() if k != 'oto'}; s['kk'] = True   # 1.5.0: kullanıcı ekledi ('Çalındı' günlüğü için)
            # 1.4.6b: FIFO: her ekleme (öneri kartına dokunma dahil) kullanıcı kuyruğunun SONUNA, önerilerden önce.
            # 'siradaki' artık çalanın hemen arkasına sokmaz (yeni eklenen öncekilerin önüne geçiyordu).
            if True:
                k = self.kuyruk; b = k.indeks + 1
                ilk_oto = next((j for j in range(b, len(k.sarkilar)) if k.sarkilar[j].get('oto')), None)
                if ilk_oto is None: r = k.ekle(s)
                elif not k.yer_var(): r = False
                else: k.sarkilar.insert(ilk_oto, s); k._kirp(); r = True
            if not r:
                return 'dolu'
        self.kaydet(); self.bildir('kuyruk')
        if siradaki: self._on_coz_sonraki()
        return True

    def kuyruga_ekle_mesaj(self, s, siradaki=False):
        r = self.kuyruga_ekle(s, siradaki)
        if r == 'dolu': return 'Kuyruk dolu (%d şarkı)' % self.kuyruk.sinir
        return 'Kuyruğa eklendi' if r else 'Zaten kuyrukta'

    def kuyruktan_kaldir(self, i):
        with self.kilit:
            self.kuyruk.kaldir(i)
        self.kaydet(); self.bildir('kuyruk')

    def kuyruk_git(self, i):
        with self.kilit:
            k = self.kuyruk
            if not self.liste_modu() and k.indeks < i < len(k.sarkilar) and not k.sarkilar[i].get('oto'):
                # 1.4.6: Kuyruk sekmesinde dokunulan şarkı hemen çalar; önündeki kullanıcı şarkıları kaybolmaz
                b = k.indeks + 1
                k.tasi(i, b); i = b
            s = k.git(i)
        self.cal(s)

    # ---------------------------------------------------------------- 1.5.0: 'Çalındı' günlüğü
    CALINDI_SINIR = 20
    CALINDI_GOSTER = 5

    def _calindi_isle(self, onceki, yeni):
        """cal() başında: biten kullanıcı şarkısı günlüğe; kullanıcı kuyruğu bittiyse (öneriye geçiş) günlük sıfırlanır."""
        with self.kilit:
            atla, self._calindi_atla = getattr(self, '_calindi_atla', False), False
            kul = self.liste_modu() or getattr(self, '_liste_son_kk', False); self._liste_son_kk = False   # 1.5.0: liste şarkıları da kullanıcının
            if not atla and not self._geri_gidiyor and onceki is not None and (onceki.get('kk') or kul) and not onceki.get('oto') and onceki.get('url') != (yeni or {}).get('url'):
                c = {k: v for k, v in onceki.items() if k not in ('kk', 'oto')}
                self.calindi = ([x for x in self.calindi if x.get('url') != c.get('url')] + [c])[-self.CALINDI_SINIR:]
            if yeni is not None and not yeni.get('kk') and not self.liste_modu() and not self.kullanici_sirasi():
                self.calindi = []   # kullanıcı kuyruğu bitti: öneriler çalıyor -> oturum kapandı
        self._calindi_yaz()

    def _calindi_yaz(self):
        try: self.depo.yaz('kuyruk_calindi', list(self.calindi))
        except Exception: pass

    def calindi_goster(self):
        """Kuyruk sekmesinde gösterilecek en son (en çok 5) çalınan; en eskiden yeniye."""
        with self.kilit: return list(self.calindi[-self.CALINDI_GOSTER:])

    def calindi_temizle(self):
        with self.kilit: self.calindi = []
        self._calindi_yaz()

    def calindi_cal(self, j):
        """Gösterilen j. çalınanın kopyası çalanın hemen arkasına eklenip çalar; Sıradaki (FIFO) sırası bozulmaz."""
        g = self.calindi_goster()
        if not 0 <= j < len(g): return False
        s = dict(g[j], kk=True); s.pop('oto', None)
        with self.kilit:
            self.calindi = [x for x in self.calindi if x.get('url') != s.get('url')]
            k = self.kuyruk
            if not k.yer_var():
                son = max((i for i in range(k.indeks + 1, len(k.sarkilar)) if k.sarkilar[i].get('oto')), default=None)
                if son is None: return False
                k.sarkilar.pop(son)
            if not k.siradakine_ekle(s): return False
            k.sonraki()
        self.bildir('kuyruk')
        self.cal(self.kuyruk.mevcut); return True

    # ---------------------------------------------------------------- 1.4.6: kullanıcı kuyruğu / öneriler
    # Tek şarkı modunda kuyruk iki mantıksal listedir: kullanıcının eklediği sıradakiler (Kuyruk sekmesi)
    # ve ayrı öneri listesi ('oto'; sekmede görünmez). Kullanıcı şarkıları her zaman önerilerden önce çalar.
    def kullanici_sirasi(self):
        """[(gerçek_indeks, şarkı)]: Kuyruk sekmesinde gösterilecek sıradakiler (liste modunda tüm sıradakiler)."""
        with self.kilit:
            k = self.kuyruk; b = k.indeks + 1
            return [(j, k.sarkilar[j]) for j in range(max(0, b), len(k.sarkilar))
                    if self.liste_modu() or not k.sarkilar[j].get('oto')]

    def oneriler(self):
        """Ayrı öneri listesi (kullanıcı kuyruğu bitince kaldığı yerden sürer)."""
        with self.kilit:
            k = self.kuyruk
            return [] if self.liste_modu() else [x for x in k.sarkilar[k.indeks + 1:] if x.get('oto')]

    def kullanici_kuyrugunu_temizle(self):
        with self.kilit:
            k = self.kuyruk; b = k.indeks + 1
            if self.liste_modu():
                k.sarkilar[b:] = []
            else:
                k.sarkilar[b:] = [x for x in k.sarkilar[b:] if x.get('oto')]
            self.calindi = []
        self._calindi_yaz()
        self.kaydet(); self.bildir('kuyruk'); self.doldur_kontrol()

    # ---------------------------------------------------------------- 1.4.0: kurumayan kuyruk
    OTO_HEDEF = 5        # tek şarkı modunda en az bu kadar sıradaki tutulur

    def kaynak_ayarla(self, k):
        self.kaynak = k
        try: self.depo.yaz('kuyruk_kaynak', k)
        except Exception: pass

    def liste_modu(self):
        return bool(self.kaynak and self.kaynak.get('sarkilar'))

    def kalan(self):
        k = self.kuyruk; return max(0, len(k.sarkilar) - k.indeks - 1)

    def _haric(self):
        h = {x.get('url') for x in self.kuyruk.sarkilar} | {x.get('url') for x in self._gecmis[-40:]}
        try: h |= {x.get('url') for x in self.depo.oku('gecmis', [])[:30]}
        except Exception: pass
        if self.calan: h.add(self.calan.get('url'))
        return h

    @staticmethod
    def _anahtar(x):
        a, p = core.baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))
        return (core._norm_ad(a), core._norm_ad(p or x.get('baslik', '')))

    def _oneri_al(self, mevcut, haric):
        if self.oneri_fab:
            try:
                r = self.oneri_fab(mevcut, haric)
                if r: return r
            except Exception as e: core.gunluk('oto öneri', e)
        try: return self.akilli_doldur(mevcut, haric)
        except Exception: return []

    def _parca_ref(self, mevcut=None, ek=()):
        """1.5.16: ardışık aynı parçayı önlemek için karşılaştırma anahtarları: çalan + son çalınanlar (+ ek)."""
        out = []
        for x in [mevcut] + list(self._gecmis[-5:]) + list(ek or ()):
            if isinstance(x, dict): out.append(core.parca_anahtari(x))
        return out

    def _oto_ayniyi_atla(self, mevcut):
        """1.5.16: sıradaki OTOMATİK öneri çalan parçayla aynıysa (remix/farklı sanatçı/canlı...) kuyruktan çıkar.
        Kullanıcının eklediği/liste şarkılarına dokunmaz. Sıradaki tüm adaylar aynıysa (ya da en çok 10 bakıldı)
        hiçbirini atmaz: sessizlik yerine ilki çalar."""
        k = self.kuyruk
        if not mevcut or self.liste_modu(): return
        ref = [core.parca_anahtari(mevcut)]
        i = k.indeks + 1; sinir = min(len(k.sarkilar), i + 10); j = i
        while j < sinir:
            x = k.sarkilar[j]
            if not x.get('oto') or not core.parca_eslesen(x, ref): break
            j += 1
        if j == i or j >= sinir: return
        for _ in range(j - i): k.kaldir(i)
        self.kaydet(); self.bildir('kuyruk')

    def _yerel_yedek(self, haric):
        """Çevrimdışı: favoriler/indirilenler/geçmişten yakında çalınmamış olanlar."""
        out = []
        for ad in ('favoriler', 'yerel', 'gecmis'):
            try: out += [x for x in self.depo.oku(ad, []) if x.get('url') and x.get('url') not in haric]
            except Exception: pass
        return out

    def doldur_kontrol(self, es=False):
        """Tek şarkı modunda sıradaki < OTO_HEDEF ise arka planda önerilerle doldur (liste modunda ASLA)."""
        if self.liste_modu() or self._dolduruluyor: return
        if self.kalan() >= self.OTO_HEDEF: return
        mevcut = self.calan or self.kuyruk.mevcut
        if not mevcut: return
        self._dolduruluyor = True; nesil = self.nesil

        def is_():
            eklenen = 0
            try:
                haric = self._haric()
                aday = list(self._oneri_al(mevcut, haric) or [])
                sa = self._anahtar(mevcut)[0]
                aday.sort(key=lambda x: 0 if self._anahtar(x)[0] == sa else 1)   # önce aynı sanatçı (kararlı)
                if not aday and self.kalan() == 0: aday = self._yerel_yedek(haric)
                with self.kilit:
                    if self.liste_modu(): return
                    gor = {self._anahtar(x) for x in self.kuyruk.sarkilar} | {self._anahtar(mevcut)} \
                        | {self._anahtar(x) for x in self._gecmis[-40:]}
                    # 1.5.16: parça adı (sanatçıdan bağımsız): çalan + son çalınanlar + sıradakiler ile aynı parça eklenmez
                    ref = self._parca_ref(mevcut, self.kuyruk.sarkilar[self.kuyruk.indeks + 1:]); ertelenen = []
                    for x in aday:
                        if self.kalan() >= self.OTO_HEDEF + 3: break
                        u = x.get('url'); an = self._anahtar(x)
                        if not u or u in haric or an in gor: continue
                        pk = core.parca_anahtari(x)
                        if any(core.parca_ayni(pk, r) for r in ref): ertelenen.append(x); continue
                        if not self.kuyruk.ekle(dict(x, oto=True)): break
                        haric.add(u); gor.add(an); ref.append(pk); eklenen += 1
                    if not eklenen and self.kalan() == 0 and ertelenen:
                        # hepsi aynı parça çıktı: sessizlik yerine ilkini ekle (sonsuz atlama/boş kuyruk olmaz)
                        if self.kuyruk.ekle(dict(ertelenen[0], oto=True)): eklenen += 1
            except Exception: traceback.print_exc()
            try:
                if eklenen:
                    self.kaydet(); self.bildir('kuyruk'); self._on_coz_sonraki()
            finally:
                self._dolduruluyor = False
            if self._bekleyen:
                self._bekleyen = False
                if self.kalan() > 0: self.sonraki(otomatik=self._bekleyen_oto)
                else:
                    if self._bekleyen_oto: self.bildir('durum', caliyor=False)
                    self.bildir('mesaj', mesaj='Çevrimdışı: çalınacak öneri bulunamadı')
        if es: is_()
        else: threading.Thread(target=is_, daemon=True, name='otoDoldur').start()

    def sonraki(self, otomatik=False):
        with self.kilit:
            mevcut = self.calan
            try: self._oto_ayniyi_atla(mevcut)
            except Exception: traceback.print_exc()
            s = self.kuyruk.sonraki()
            if not s and self.liste_modu():
                # 1.5.0: liste sonu: başa SARMAZ (tümünü tekrar modu yok); liste modundan çıkıp son çalınana göre
                # önerilerle sürer. Önceden getirilen öneriler varsa boşluksuz geçilir.
                self._liste_son_kk = True; self.kaynak_ayarla(None)
                buf, self._liste_sonrasi = getattr(self, '_liste_sonrasi', []) or [], []
                self._liste_nesil = getattr(self, '_liste_nesil', 0) + 1
                haric = self._haric(); gor = {self._anahtar(x) for x in self.kuyruk.sarkilar}
                ref = self._parca_ref(mevcut)   # 1.5.16: liste sonu önerileri de çalanla aynı parça olmasın
                for x in buf:
                    if x.get('url') in haric or self._anahtar(x) in gor: continue
                    pk = core.parca_anahtari(x)
                    if any(core.parca_ayni(pk, r) for r in ref): continue
                    if not self.kuyruk.ekle(dict(x, oto=True)): break
                    haric.add(x.get('url')); gor.add(self._anahtar(x)); ref.append(pk)
                s = self.kuyruk.sonraki()
                self.bildir('kuyruk')
        if s:
            self.cal(s); return
        if not mevcut and not self.kuyruk.sarkilar:
            self.bildir('mesaj', mesaj='Çalınacak şarkı seç'); return
        # tek şarkı modu: öneri hazırlanıyorsa ilk hazır olan çalar
        self._bekleyen = True; self._bekleyen_oto = otomatik
        if not self._dolduruluyor:
            self.doldur_kontrol()
        if self._bekleyen and not self._dolduruluyor:   # doldurma başlamadı (ör. çalan yok)
            self._bekleyen = False
            self.bildir('mesaj', mesaj='Çevrimdışı: çalınacak öneri bulunamadı')

    LISTE_ON_GETIR = 2   # 1.5.0: listenin son bu kadar şarkısında öneriler arka planda hazırlanır (Kuyruk'ta görünmez)

    def _liste_on_getir(self):
        if not self.liste_modu() or self.kalan() > self.LISTE_ON_GETIR or getattr(self, '_liste_sonrasi', None) \
                or getattr(self, '_liste_getiriliyor', False) or not self.kuyruk.sarkilar: return
        tohum = dict(self.kuyruk.sarkilar[-1]); nesil = getattr(self, '_liste_nesil', 0)
        self._liste_getiriliyor = True

        def is_():
            try:
                r = [dict(x) for x in (self._oneri_al(tohum, self._haric()) or []) if x.get('url')]
                with self.kilit:
                    if nesil == getattr(self, '_liste_nesil', 0) and self.liste_modu(): self._liste_sonrasi = r[:self.OTO_HEDEF + 3]
            except Exception: traceback.print_exc()
            finally: self._liste_getiriliyor = False
        threading.Thread(target=is_, daemon=True, name='listeOnGetir').start()

    def akilli_doldur(self, mevcut, haric, arayici=None):
        """Aynı sanatçı/benzer (çevrimiçi) + favori/geçmiş; 'Bunu önerme' ve tekrarsızlık uygulanır."""
        gizli = lambda x, a=self.depo.ayarlar(): self.depo.onerilmez_mi(x, a)
        ayni, benzer = core.benzer_sarkilar(mevcut, arayici=arayici)
        yerel = self.depo.oku('favoriler', [])[:40]
        sec = core.akilli_doldur(mevcut, ayni + benzer + yerel, haric, gizli)
        if not sec:
            y = core.ilgili_sarki(mevcut, haric, gizli)
            sec = [y] if y and not core.ayni_sarki(y, mevcut) else []   # 1.4.6b: çalanın başka sürümü değil
        return sec

    def kuyruk_tasi(self, i, j):
        with self.kilit: ok = self.kuyruk.tasi(i, j)
        if ok: self.bildir('kuyruk'); self.kaydet()
        return ok

    def siradakileri_karistir(self, rng=None):
        with self.kilit:
            k = self.kuyruk; b = k.indeks + 1
            if self.liste_modu():
                if len(k.sarkilar) - b < 2: return False
                k.sarkilar[b:] = core.akilli_karistir(k.sarkilar[b:], (), rng)
            else:   # 1.4.6: yalnız kullanıcı kuyruğu karışır; öneriler arkada kalır
                ku = [x for x in k.sarkilar[b:] if not x.get('oto')]
                if len(ku) < 2: return False
                k.sarkilar[b:] = core.akilli_karistir(ku, (), rng) + [x for x in k.sarkilar[b:] if x.get('oto')]
        self.bildir('kuyruk'); self.kaydet(); return True

    def kuyruk_siradaki(self, i):
        with self.kilit: ok = self.kuyruk.siradakine_tasi(i)
        if ok: self.bildir('kuyruk'); self.kaydet()
        return ok

    def karisik_cal(self, lst, rng=None):
        sira, k = self.depo.karisik_sirala(lst, rng)
        self.depo.yaz('karisik_aktif', {'k': k})
        if sira: self.sec_ve_cal(sira, 0, karisik=True)
        return sira

    ONCEKI_ESIK = 3.0   # sn: bundan sonra Önceki şarkıyı başa sarar (standart)

    def _basa_sar(self):
        if self.oynatici.hazir: self.oynatici.git(0)
        elif self.calan: self.cal(self.calan)

    def onceki(self, zorla=False):
        try: k = self.oynatici.konum() if self.oynatici.hazir else 0
        except Exception: k = 0
        if k > self.ONCEKI_ESIK:
            self._basa_sar(); return
        with self.kilit:
            q = self.kuyruk; s = None
            if q.calan_silindi or q.indeks > 0:
                s = q.onceki()
            elif self._gecmis:   # kuyruk başı: oturum geçmişinden geri git
                s = self._gecmis.pop()
                q.sarkilar.insert(0, s); q.indeks = 0; q._kirp()
                self._geri_gidiyor = True
        if s is not None and s is not self.calan:
            self._geri_gidiyor = True; self.bildir('kuyruk'); self.cal(s); return
        self._basa_sar()   # geçmiş yok: şarkı baştan

    def oynat_duraklat(self):
        if self.oynatici.hazir or self.oynatici.yukleniyor() or self.oynatici.cozuluyor:
            self.oynatici.oynat_duraklat(); return
        s = self.calan or self.kuyruk.mevcut
        if s is None and self.kuyruk.sarkilar:
            with self.kilit:
                self.kuyruk.indeks = 0
            s = self.kuyruk.mevcut
        if s: self.cal(s, bas=self.son_konum)

    # ---------------------------------------------------------------- kalıcılık
    def kaydet(self, canli=True):
        try:
            canli = canli and self.oynatici.hazir
            k = self.oynatici.konum() if canli else self.son_konum
            su = (self.oynatici.sure() if canli else 0) or 0
            c = self.calan
            if c is not None and su > 0 and abs((c.get('sure') or 0) - su) >= 1:
                c['sure'] = int(su)        # yerel dosyalar: süre ilk çalışta öğrenilip saklanır
            with self.kilit:
                self.depo.kuyruk_yaz(self.kuyruk, k, su or (c or {}).get('sure', 0), c)
        except Exception:
            traceback.print_exc()
