# -*- coding: utf-8 -*-
"""pyjnius ile Android API'leri: MediaPlayer, Equalizer, RecognizerIntent, bildirim."""
import os
from kivy.utils import platform

ANDROID = platform == 'android'
from dil import t as _t, cihaz_dili as _cihaz_dili


def cihaz_dili():
    """1.4.8: 'tr' ya da 'en' — Android'de Locale.getDefault(), masaüstünde ortam/locale."""
    return _cihaz_dili()

if ANDROID:
    from jnius import autoclass, cast, PythonJavaClass, java_method
    from android.runnable import run_on_ui_thread
    PythonActivity = autoclass('org.kivy.android.PythonActivity')
    MediaPlayer = autoclass('android.media.MediaPlayer')
    AudioAttributesBuilder = autoclass('android.media.AudioAttributes$Builder')
    AudioAttributes = autoclass('android.media.AudioAttributes')
    Equalizer = autoclass('android.media.audiofx.Equalizer')
    BassBoost = autoclass('android.media.audiofx.BassBoost')
    Intent = autoclass('android.content.Intent')
    RecognizerIntent = autoclass('android.speech.RecognizerIntent')
    Context = autoclass('android.content.Context')
    PowerManager = autoclass('android.os.PowerManager')
else:
    def run_on_ui_thread(f): return f


def aktivite():
    return PythonActivity.mActivity


def izin_iste(cb=None):
    """Açılışta yalnızca medya okuma + bildirim izni. Mikrofon istenmez:
    RecognizerIntent tanımayı başka uygulamada yapar, izin gerektirmez."""
    if not ANDROID: return
    from android.permissions import request_permissions
    sdk = autoclass('android.os.Build$VERSION').SDK_INT
    if sdk >= 33:
        izinler = ['android.permission.READ_MEDIA_AUDIO', 'android.permission.POST_NOTIFICATIONS']
    else:
        izinler = ['android.permission.READ_EXTERNAL_STORAGE', 'android.permission.WRITE_EXTERNAL_STORAGE']
    try: request_permissions(izinler, cb)
    except Exception as e: print('izin', e)


if ANDROID:
    class _MotorDinleyici(PythonJavaClass):
        __javainterfaces__ = ['org/muzik/oynatici/Dinleyici']
        __javacontext__ = 'app'

        def __init__(self, fn):
            super().__init__(); self.fn = fn

        @java_method('(Ljava/lang/String;J)V')
        def olay(self, ad, deger):
            # Android ana iş parçacığında çağrılır: hızlıca kuyruğa at, asla bloklama.
            try: self.fn(str(ad), int(deger))
            except Exception as e: print('olay', e)


def _sonlu(v):
    import math
    try:
        v = float(v or 0)
        return v if math.isfinite(v) and v > 0 else 0.0
    except Exception:
        return 0.0


def arka_plana_al():
    """Geri tuşu: uygulamayı kapatmadan arka plana al (müzik servisi sürer)."""
    if not ANDROID: return False
    try:
        aktivite().moveTaskToBack(True); return True
    except Exception as e:
        print('moveTaskToBack', e); return False


class Oynatici:
    """Oynatma arka ucu. Android'de Java MuzikMotor (MediaPlayer + MediaSession + bildirim +
    ön plan servisi + ses odağı); olaylar Kivy Clock'tan bağımsız gelir.
    Masaüstünde zamanla ilerleyen sessiz sahte oynatıcı (testler için)."""

    def __init__(self, olay_cb):
        self.olay_cb = olay_cb
        self.eq = None; self.bass = None; self._eq_sid = 0
        self.dp = None; self.le = None; self._norm_sid = 0; self.norm_acik = None
        if ANDROID:
            self.M = autoclass('org.muzik.oynatici.MuzikMotor')
            self._d = _MotorDinleyici(olay_cb)   # referans tutulmalı (GC)
            self.M.baslat(aktivite(), self._d)
            try:   # 1.4.8: söz hizalama için akış enerji zarfı (SesZarf.java)
                import core
                _SZ = autoclass('org.muzik.oynatici.SesZarf')
                core.ZARF_CIKAR = lambda u, ua, sn: list(_SZ.zarf(u, ua or '', float(sn)) or [])
            except Exception as e:
                print('SesZarf yok', e)
        else:
            import time
            self._t = time.time
            self._hazir = False; self._caliyor = False; self._konum = 0.0; self._sure = 0.0
            self._t0 = None; self.son_yukle = None

    # --- sahte saat (masaüstü)
    def _sahte_konum(self):
        k = self._konum + ((self._t() - self._t0) * self.hiz if (self._caliyor and self._t0) else 0)
        return min(k, self._sure) if self._sure else k
    hiz = 1.0

    cozuluyor = False

    def cozum_basladi(self, baslik, sanatci):
        self.cozuluyor = True
        if ANDROID: self.M.cozumBasladi(baslik or '', sanatci or '')
        else: self._hazir = False; self._caliyor = False

    def cozum_hata(self):
        self.cozuluyor = False
        if ANDROID: self.M.cozumHata()

    def kapak(self, kaynak, baslik, sanatci):
        """Medya kartı kapağı (http/yerel yol; '' = obsidyen+altın nota yedeği). Java arka planda indirir;
        aynı şarkı anahtarıyla (başlık+sanatçı) eşleşmeyen geç resim atılır."""
        if ANDROID: self.M.kapakAyarla(kaynak or '', baslik or '', sanatci or ''); return
        self.kapaklar = getattr(self, 'kapaklar', []) + [(kaynak or '', baslik or '', sanatci or '')]

    def yukle(self, url, baslik, sanatci, sure_sn=0, bas_sn=0, ua=''):
        """ua: yt-dlp'nin bu akış için verdiği User-Agent (googlevideo istemciyle eşleşmezse 403/takılma)."""
        self.cozuluyor = False
        sure_sn, bas_sn = _sonlu(sure_sn), _sonlu(bas_sn)
        if ANDROID:
            self.M.yukleUa(url, baslik or '', sanatci or '', int(sure_sn * 1000), int(bas_sn * 1000), ua or '')
            return
        self.son_yukle = (url, baslik, sanatci)
        self.yuklemeler = getattr(self, 'yuklemeler', []) + [url]
        self.son_ua = ua
        if url in getattr(self, 'sahte_bozuk', ()):      # test: bu akış hazırlanamıyor
            self._hazir = False; self._caliyor = False
            self.olay_cb(self.sahte_bozuk[url], int(_sonlu(bas_sn) * 1000)); return
        self._hazir = True; self._konum = float(bas_sn or 0); self._sure = float(sure_sn or 200)
        self._caliyor = True; self._t0 = self._t()
        self.olay_cb('hazir', 0); self.olay_cb('durum', 1)

    def sahte_bitir(self):
        """Test: şarkı sonu olayını Java'daki gibi tetikle."""
        self._caliyor = False; self._konum = self._sure
        if self._uyku.sarki_sonu:
            self._uyku.iptal(); self.uyku_carpan = 1.0; self.olay_cb('uyku_bitti', 0); return
        self.olay_cb('bitti', 0)

    # --- uyku zamanlayıcısı (Android: MuzikMotor Handler'ı, arka planda da; masaüstü: uyku_tik)
    uyku_carpan = 1.0

    @property
    def _uyku(self):
        if not hasattr(self, '_uy'):
            from core import Uyku
            self._uy = Uyku()
        return self._uy

    def uyku_kur(self, dk):
        if ANDROID: self.M.uykuKur(int(dk)); return
        import time
        self._uyku.kur(dk, time.time()); self.uyku_tik()

    def uyku_iptal(self):
        if ANDROID: self.M.uykuIptal(); return
        self._uyku.iptal(); self.uyku_carpan = 1.0

    def uyku_kalan(self):
        """Kalan saniye; kapalıysa None."""
        if ANDROID:
            k = self.M.uykuKalan(); return None if k < 0 else k / 1000.0
        import time
        return self._uyku.kalan(time.time(), self.konum(), self._sure)

    def uyku_sarki_sonu(self):
        if ANDROID: return bool(self.M.uykuSarkiSonu)
        return self._uyku.sarki_sonu

    def uyku_aktif(self):
        if ANDROID: return self.M.uykuKalan() >= 0
        return self._uyku.aktif

    def uyku_tik(self):
        """Masaüstü: solma + süre dolunca duraklat (Android'de Java yapar)."""
        if ANDROID or not self._uyku.aktif: return
        from core import Uyku
        k = self.uyku_kalan(); self.uyku_carpan = Uyku.carpan(k)
        if not self._uyku.sarki_sonu and k is not None and k <= 0:
            self._uyku.iptal(); self.uyku_carpan = 1.0
            if self._caliyor: self.duraklat()
            self.olay_cb('uyku_bitti', 0)

    def oynat(self):
        if ANDROID: self.M.oynat(); return
        if not self._hazir: self.olay_cb('yeniden_yukle', int(self._konum * 1000)); return
        self._caliyor = True; self._t0 = self._t(); self.olay_cb('durum', 1)

    def duraklat(self):
        if ANDROID: self.M.duraklat(); return
        self._konum = self._sahte_konum(); self._caliyor = False; self.olay_cb('durum', 0)

    def oynat_duraklat(self):
        if ANDROID: self.M.oynatDuraklat(); return
        self.duraklat() if self._caliyor else self.oynat()

    def git(self, sn):
        sn = _sonlu(sn)
        if ANDROID: self.M.git(int(max(0, sn) * 1000)); return
        self.git_sayisi = getattr(self, 'git_sayisi', 0) + 1
        self._konum = max(0.0, min(float(sn), self._sure or sn)); self._t0 = self._t()

    def atla(self, sn):
        self.git(self.konum() + sn)

    def hiz_ayarla(self, h):
        try: h = float(h)
        except Exception: h = 1.0
        h = max(0.25, min(3.0, h))
        if ANDROID: self.M.hizAyarla(h); return
        if self._caliyor and self._t0: self._konum = self._sahte_konum(); self._t0 = self._t()
        self.hiz = h

    def ses_ayarla(self, yuzde, sessiz=False):
        v = 0.0 if sessiz else max(0, min(100, yuzde)) / 100.0
        if ANDROID: self.M.sesAyarla(float(v))

    def durdur(self):
        if ANDROID: self.M.durdur(); return
        self._hazir = False; self._caliyor = False

    def bilgi(self, baslik=None, sanatci=None):
        if ANDROID: self.M.bilgi(baslik, sanatci)

    def kapat(self):
        if ANDROID:
            try: self.M.kapat()
            except Exception: pass

    def konum(self):
        if ANDROID: return self.M.konum() / 1000.0
        if getattr(self, 'sahte_takili', False): return self._konum   # test: arama sonrası takılma
        return self._sahte_konum() if self._hazir else self._konum

    def tamponda(self):
        """Arabelleğe alıyor / arama sürüyor (arayüz ince yükleme göstergesi için)."""
        if ANDROID:
            try: return bool(self.M.tampondaMi())
            except Exception: return False
        return bool(getattr(self, 'sahte_takili', False))

    def sure(self):
        if ANDROID: return self.M.sure() / 1000.0
        return self._sure

    def caliyor(self):
        if ANDROID: return bool(self.M.caliyor())
        return self._hazir and self._caliyor

    @property
    def hazir(self):
        if ANDROID: return bool(self.M.hazirMi())
        return self._hazir

    def yukleniyor(self):
        return bool(self.M.yukleniyor()) if ANDROID else False

    def normalize_uygula(self, acik, sid=None):
        """Ses dengeleme: API 28+ DynamicsProcessing (sıkıştırıcı + telafi + sınırlayıcı), yoksa LoudnessEnhancer.
        Her yeni ses oturumunda yeniden bağlanır; kapalıysa efektler devre dışı."""
        from core import NORMALIZE as N
        self.norm_acik = bool(acik)
        if not ANDROID: return True
        try:
            from jnius import autoclass
            sid = sid or self.M.oturumId()
            if not sid: return False
            if sid != self._norm_sid:
                for o in (self.dp, self.le):
                    try: o.release()
                    except Exception: pass
                self.dp = self.le = None
                # 1.5.16: kapalıyken oturum numarası KAYDEDİLMEZ; yoksa şarkı ortasında açınca efekt hiç kurulmuyordu
                self._norm_sid = sid if acik else 0
                if not acik: return True
                api = autoclass('android.os.Build$VERSION').SDK_INT
                if api >= 28:
                    try:
                        DP = autoclass('android.media.audiofx.DynamicsProcessing')
                        B = autoclass('android.media.audiofx.DynamicsProcessing$Config$Builder')
                        cfg = B(0, 2, False, 0, True, 1, False, 0, True).build()
                        dp = DP(0, sid, cfg)
                        for ch in range(2):
                            m = dp.getMbcBandByChannelIndex(ch, 0)
                            m.setEnabled(True); m.setThreshold(N['esik_db']); m.setRatio(N['oran'])
                            m.setAttackTime(N['atak_ms']); m.setReleaseTime(N['birakma_ms']); m.setPostGain(N['telafi_db'])
                            dp.setMbcBandByChannelIndex(ch, 0, m)
                            l = dp.getLimiterByChannelIndex(ch)
                            l.setEnabled(True); l.setThreshold(N['sinir_db'])
                            dp.setLimiterByChannelIndex(ch, l)
                        self.dp = dp
                    except Exception as e:
                        print('NORM dp', e); self.dp = None
                if self.dp is None:
                    LE = autoclass('android.media.audiofx.LoudnessEnhancer')
                    self.le = LE(sid); self.le.setTargetGain(int(N['yukseltici_mb']))
            for o in (self.dp, self.le):
                if o is not None: o.setEnabled(bool(acik))
            return True
        except Exception as e:
            print('NORM', e)
            self._norm_sid = 0   # kurulum yarım kaldıysa bir sonraki çağrıda yeniden denensin
            return False

    def eq_uygula(self, preset, sid=None):
        """Equalizer + BassBoost'u ses oturumuna bağla (her yeni MediaPlayer'da yeniden)."""
        from core import eq_band_seviyeleri, BASS_BOOST
        if not ANDROID: return True
        try:
            sid = sid or self.M.oturumId()
            if not sid: return False
            if sid != self._eq_sid:
                for o in (self.eq, self.bass):
                    try: o.release()
                    except Exception: pass
                self.eq = Equalizer(0, sid); self._eq_sid = sid
                try: self.bass = BassBoost(0, sid)
                except Exception: self.bass = None
            n = self.eq.getNumberOfBands()
            rng = self.eq.getBandLevelRange()
            merkez = [self.eq.getCenterFreq(i) / 1000.0 for i in range(n)]
            for i, s in enumerate(eq_band_seviyeleri(preset, merkez, rng[0], rng[1])):
                self.eq.setBandLevel(i, s)
            self.eq.setEnabled(preset != 'Normal')
            guc = BASS_BOOST.get(preset, 0)
            if self.bass is not None:
                if self.bass.getStrengthSupported() and guc:
                    self.bass.setStrength(guc); self.bass.setEnabled(True)
                else:
                    self.bass.setEnabled(False)
            return True
        except Exception as e:
            print('EQ', e)
            return False


# ---------------- Sesli arama ----------------
SES_ISTEK = 4711


# 1.4.8: Sesli arama dili. Birincil = cihaz dili; API 34+ tr-TR/en-US arasında otomatik geçiş.
# Sabitler developer.android.com/reference/android/speech/RecognizerIntent (API 34) ile birebir.
SES_DIL_GECIS = 'android.speech.extra.ENABLE_LANGUAGE_SWITCH'            # String, API 34
SES_DIL_IZINLI = 'android.speech.extra.LANGUAGE_SWITCH_ALLOWED_LANGUAGES'  # ArrayList<String>, API 34
SES_DIL_GECIS_DENGELI = 'balanced'                                       # LANGUAGE_SWITCH_BALANCED
SES_DILLER = ('tr-TR', 'en-US')


def ses_dil_ayarlari(sdk, dil=None):
    """Saf yardımcı (test edilebilir): {'dil', 'gecis', 'izinli'}. gecis/izinli API<34'te None."""
    d = dil or cihaz_dili()
    ana = 'tr-TR' if d == 'tr' else 'en-US'
    if sdk is not None and int(sdk) >= 34:
        return {'dil': ana, 'gecis': SES_DIL_GECIS_DENGELI, 'izinli': list(SES_DILLER)}
    return {'dil': ana, 'gecis': None, 'izinli': None}


def _sdk():
    try: return autoclass('android.os.Build$VERSION').SDK_INT
    except Exception: return 0


def ses_dil_uygula(i, sdk=None, dil=None, liste_yap=None):
    """Intent'e dil extra'larını koyar. liste_yap: Python list -> java ArrayList (test için enjekte)."""
    a = ses_dil_ayarlari(_sdk() if sdk is None else sdk, dil)
    i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, a['dil'])
    i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, a['dil'])
    if a['gecis']:
        try:
            if liste_yap is None:
                AL = autoclass('java.util.ArrayList')
                def liste_yap(xs):
                    l = AL()
                    for x in xs: l.add(x)
                    return l
            i.putStringArrayListExtra(SES_DIL_IZINLI, liste_yap(a['izinli']))
            i.putExtra(SES_DIL_GECIS, a['gecis'])
        except Exception as e:
            print('ses dil gecis', e)
    return a


def sesli_arama_baslat(cb):
    """cb(metin_ya_da_None). RecognizerIntent; cihaz dili, API 34+ tr/en otomatik geçiş."""
    if not ANDROID:
        cb(None); return
    from android import activity

    def sonuc(istek, kod, veri):
        if istek != SES_ISTEK: return
        activity.unbind(on_activity_result=sonuc)
        metin = None
        try:
            if kod == -1 and veri is not None:
                lst = veri.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
                if lst is not None and lst.size() > 0:
                    metin = lst.get(0)
        except Exception:
            metin = None
        cb(metin)

    activity.bind(on_activity_result=sonuc)
    i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
    i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
    ses_dil_uygula(i)
    i.putExtra(RecognizerIntent.EXTRA_PROMPT, _t('Şarkı adını söyleyin'))
    i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
    try:
        aktivite().startActivityForResult(i, SES_ISTEK)
    except Exception:
        activity.unbind(on_activity_result=sonuc)
        cb(None)


class CanliSes:
    """1.4.3: Diyalogsuz sesli arama (SpeechRecognizer + RecognitionListener, tr-TR; aynı tanıma motoru).
    olay(tur, deger): 'rms' (0..1), 'kismi' (metin), 'son' (metin ya da None), 'yedek' (diyaloğa düş).
    Çağrılar Android UI iş parçacığından gelir; çağıran Kivy Clock'a aktarmalı."""

    def __init__(self, olay):
        self.olay = olay; self.sr = None; self.dinleyici = None; self.bitti = False

    def baslat(self):
        if not ANDROID: self.olay('yedek', None); return
        try:
            from android.permissions import check_permission, request_permissions
            izin = 'android.permission.RECORD_AUDIO'
            if check_permission(izin): self._ui_baslat(); return

            def cvp(izinler, sonuclar):
                if sonuclar and all(sonuclar): self._ui_baslat()
                else: self._yedek()
            request_permissions([izin], cvp)
        except Exception as e:
            print('ses izin', e); self._yedek()

    def _yedek(self):
        if self.bitti: return
        self.bitti = True; self._ui_temizle(); self.olay('yedek', None)

    def _bitir(self, metin):
        if self.bitti: return
        self.bitti = True; self._ui_temizle(); self.olay('son', metin)

    def _ui_baslat(self):
        from android.runnable import run_on_ui_thread
        run_on_ui_thread(self._kur)()

    def _kur(self):
        if self.bitti: return
        try:
            SR = autoclass('android.speech.SpeechRecognizer')
            if not SR.isRecognitionAvailable(aktivite()): self._yedek(); return
            self.sr = SR.createSpeechRecognizer(aktivite())
            self.dinleyici = _SesDinleyici(self)
            self.sr.setRecognitionListener(self.dinleyici)
            i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            ses_dil_uygula(i)
            i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, True)
            self.sr.startListening(i)
        except Exception as e:
            print('ses kur', e); self._yedek()

    def durdur(self):
        """Kullanıcı/ekran: sonuçsuz kapat (yedek diyalog açılmaz)."""
        if self.bitti: return
        self.bitti = True; self._ui_temizle(); self.olay('son', None)

    def _ui_temizle(self):
        sr, self.sr = self.sr, None
        if sr is None: return
        def f():
            try: sr.cancel()
            except Exception: pass
            try: sr.destroy()
            except Exception: pass
        try:
            from android.runnable import run_on_ui_thread
            run_on_ui_thread(f)()
        except Exception: f()

    @staticmethod
    def _ilk(b):
        try:
            lst = b.getStringArrayList('results_recognition') if b is not None else None
            if lst is not None and lst.size() > 0: return lst.get(0)
        except Exception: pass
        return None


if ANDROID:
    class _SesDinleyici(PythonJavaClass):
        __javainterfaces__ = ['android/speech/RecognitionListener']
        __javacontext__ = 'app'

        def __init__(self, sahip):
            super().__init__(); self.s = sahip

        @java_method('(Landroid/os/Bundle;)V')
        def onReadyForSpeech(self, b): pass

        @java_method('()V')
        def onBeginningOfSpeech(self): pass

        @java_method('(F)V')
        def onRmsChanged(self, db):
            if not self.s.bitti: self.s.olay('rms', max(0.0, min(1.0, (float(db) + 2.0) / 12.0)))

        @java_method('([B)V')
        def onBufferReceived(self, b): pass

        @java_method('()V')
        def onEndOfSpeech(self): pass

        @java_method('(I)V')
        def onError(self, kod):
            # 6 zaman aşımı / 7 eşleşme yok: diyalogdaki gibi sonuçsuz; diğerleri (motor/izin/meşgul): eski diyaloğa düş
            if kod in (6, 7): self.s._bitir(None)
            else: self.s._yedek()

        @java_method('(Landroid/os/Bundle;)V')
        def onResults(self, b): self.s._bitir(CanliSes._ilk(b))

        @java_method('(Landroid/os/Bundle;)V')
        def onPartialResults(self, b):
            m = CanliSes._ilk(b)
            if m and not self.s.bitti: self.s.olay('kismi', m)

        @java_method('(ILandroid/os/Bundle;)V')
        def onEvent(self, t, b): pass

        # API 34 varsayılan metotları: dil algılama açıkken çağrılır; proxy'de eksik kalmasın
        @java_method('(Landroid/os/Bundle;)V')
        def onLanguageDetection(self, b): pass

        @java_method('(Landroid/os/Bundle;)V')
        def onSegmentResults(self, b): pass

        @java_method('()V')
        def onEndOfSegmentedSession(self): pass


def depo_klasoru(app):
    """Veri klasörü; masaüstünde ~/.config yoksa oluşturur (eski sürüm burada çöküyordu)."""
    if not ANDROID:
        taban = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
        try:
            os.makedirs(os.path.join(taban, app.name), exist_ok=True)
        except OSError:
            import tempfile
            return os.path.join(tempfile.gettempdir(), app.name)
    return app.user_data_dir


def indirme_klasoru():
    """İndirmelerin önce yazıldığı UYGULAMAYA ÖZEL klasör (izin gerekmez; Android 10+ kapsamlı depolama).
    Android: getExternalFilesDir(MUSIC) (yoksa iç dizin); masaüstü: ~/Music/Muzik."""
    if ANDROID:
        try:
            Env = autoclass('android.os.Environment')
            d = aktivite().getExternalFilesDir(Env.DIRECTORY_MUSIC)
            if d is not None: return d.getAbsolutePath()
        except Exception as e:
            print('indirme_klasoru', e)
        return os.path.join(aktivite().getFilesDir().getAbsolutePath(), 'indirilenler')
    return os.path.join(os.path.expanduser('~'), 'Music', 'Muzik')


MEDYA_ALT = 'Muzik'   # Paylaşılan Music/ altında


def medyaya_kaydet(yol, ad, mime='audio/mp4'):
    """Uygulama klasöründeki dosyayı paylaşılan Music/Muzik'e kopyalar -> görünür yol (ya da hata).
    API 29+: MediaStore (izin GEREKMEZ, IS_PENDING ile); API <29: doğrudan dosya kopyası + medya tarama.
    Masaüstü: dosya zaten ~/Music/Muzik'te."""
    if not ANDROID: return yol
    Build = autoclass('android.os.Build$VERSION')
    Env = autoclass('android.os.Environment')
    if Build.SDK_INT < 29:
        import shutil
        hedef_kl = os.path.join(Env.getExternalStoragePublicDirectory(Env.DIRECTORY_MUSIC).getAbsolutePath(), MEDYA_ALT)
        os.makedirs(hedef_kl, exist_ok=True)
        hedef = os.path.join(hedef_kl, ad)
        shutil.copyfile(yol, hedef)
        medya_tara(hedef)
        return hedef
    CV = autoclass('android.content.ContentValues')
    Medya = autoclass('android.provider.MediaStore$Audio$Media')
    Sutun = autoclass('android.provider.MediaStore$MediaColumns')
    cr = aktivite().getContentResolver()
    v = CV()
    v.put(Sutun.DISPLAY_NAME, ad)
    v.put(Sutun.MIME_TYPE, mime)
    v.put(Sutun.RELATIVE_PATH, Env.DIRECTORY_MUSIC + '/' + MEDYA_ALT)
    Tam = autoclass('java.lang.Integer')
    v.put(Sutun.IS_PENDING, Tam(1))
    uri = cr.insert(Medya.getContentUri('external_primary'), v)
    if uri is None: raise IOError('MediaStore kaydı oluşturulamadı')
    try:
        out = cr.openOutputStream(uri)
        try:
            with open(yol, 'rb') as f:
                while True:
                    b = f.read(256 * 1024)
                    if not b: break
                    out.write(b)
        finally:
            out.close()
        v2 = CV(); v2.put(Sutun.IS_PENDING, Tam(0))
        cr.update(uri, v2, None, None)
    except Exception:
        try: cr.delete(uri, None, None)
        except Exception: pass
        raise
    try: os.remove(yol)        # kopya paylaşılan klasörde; uygulama klasöründe yer kaplamasın
    except Exception: pass
    return os.path.join(Env.getExternalStorageDirectory().getAbsolutePath(), Env.DIRECTORY_MUSIC, MEDYA_ALT, ad)


def muzik_klasorleri():
    if ANDROID:
        Env = autoclass('android.os.Environment')
        kok = Env.getExternalStorageDirectory().getAbsolutePath()
        return [kok + '/Download', kok + '/Music', indirme_klasoru()]
    import os
    return [os.path.expanduser('~/Downloads'), os.path.expanduser('~/Music')]


def medya_tara(yol):
    """İndirilen dosyayı MediaStore'a bildir (diğer uygulamalarda görünsün)."""
    if not ANDROID: return
    try:
        MSC = autoclass('android.media.MediaScannerConnection')
        MSC.scanFile(aktivite(), [yol], None, None)
    except Exception as e:
        print('tarama', e)


def sure_oku(yol):
    """Yerel dosya süresi (sn). Android'de MediaMetadataRetriever; masaüstünde 0."""
    if not ANDROID: return 0
    r = None
    try:
        r = autoclass('android.media.MediaMetadataRetriever')()
        r.setDataSource(yol)
        d = r.extractMetadata(9)  # METADATA_KEY_DURATION
        return int(int(d) / 1000) if d else 0
    except Exception:
        return 0
    finally:
        try: r and r.release()
        except Exception: pass


def toast(m):
    if not ANDROID: return
    try:
        Toast = autoclass('android.widget.Toast'); String = autoclass('java.lang.String')

        @run_on_ui_thread
        def g():
            Toast.makeText(aktivite(), String(m), 0).show()
        g()
    except Exception:
        pass


def guvenli_kenarlar():
    """1.5.14: sistem çubuğu + çentik inset'leri (px). targetSdk≥35 / Android 15+ edge-to-edge
    zorunlu; içerik status/nav bar altına çizilir. (üst, alt, sol, sağ) Android pikseli.
    Masaüstünde (0,0,0,0). MUZIK_UST_INSET / MUZIK_ALT_INSET ile önizleme simülasyonu."""
    try:
        u = int(os.environ.get('MUZIK_UST_INSET') or 0)
        a = int(os.environ.get('MUZIK_ALT_INSET') or 0)
        if u or a:
            return (max(0, u), max(0, a), 0, 0)
    except Exception:
        pass
    if not ANDROID:
        return (0, 0, 0, 0)
    try:
        act = aktivite()
        sdk = autoclass('android.os.Build$VERSION').SDK_INT
        try:
            hedef = int(act.getApplicationInfo().targetSdkVersion)
        except Exception:
            hedef = sdk
        # Android 15+ (API 35) ve targetSdk≥35: edge-to-edge zorunlu.
        # Daha eski OS'te pencere zaten çubuk dışına sığdırılır; ekstra padding çift boşluk yapar.
        if sdk < 35 or hedef < 35:
            return (0, 0, 0, 0)
        view = act.getWindow().getDecorView()
        insets = view.getRootWindowInsets()
        top = bot = left = right = 0
        if insets is not None and sdk >= 30:
            Type = autoclass('android.view.WindowInsets$Type')
            mask = Type.systemBars() | Type.displayCutout()
            i = insets.getInsets(mask)
            top, bot, left, right = int(i.top), int(i.bottom), int(i.left), int(i.right)
        elif insets is not None:
            top = int(insets.getSystemWindowInsetTop())
            bot = int(insets.getSystemWindowInsetBottom())
            left = int(insets.getSystemWindowInsetLeft())
            right = int(insets.getSystemWindowInsetRight())
        if top <= 0:  # erken kare / null insets yedeği
            res = act.getResources()
            rid = res.getIdentifier('status_bar_height', 'dimen', 'android')
            if rid > 0:
                top = int(res.getDimensionPixelSize(rid))
        return (max(0, top), max(0, bot), max(0, left), max(0, right))
    except Exception as e:
        print('guvenli_kenarlar', e)
        return (0, 0, 0, 0)


def kenar_uygula(cb):
    """Inset'leri UI iş parçacığında oku; (ust,alt,sol,sag) ile cb çağır. Android dışı: anında (0..)."""
    if not ANDROID:
        cb(*guvenli_kenarlar()); return

    @run_on_ui_thread
    def _oku():
        try:
            u, a, s, g = guvenli_kenarlar()
        except Exception as e:
            print('kenar_uygula', e); u = a = s = g = 0
        try:
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: cb(u, a, s, g), 0)
        except Exception:
            cb(u, a, s, g)
    _oku()
