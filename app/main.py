# -*- coding: utf-8 -*-
"""Müzik 1.2.1 — obsidyen/gümüş, ikon odaklı Kivy arayüzü.
Oynatma mantığı oynatma.Denetci'de, ses motoru Java'da (MuzikMotor): arka planda ve kilit
ekranında otomatik geçiş/bildirim düğmeleri Kivy Clock'a bağlı değildir."""
import os, time, threading, traceback
from collections import OrderedDict
import urllib.error
os.environ.setdefault('KIVY_LOG_MODE', 'PYTHON')
from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import (StringProperty, NumericProperty, BooleanProperty, ListProperty,
                             ObjectProperty, DictProperty)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.widget import Widget
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.stencilview import StencilView
from kivy.uix.recycleview import RecycleView
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.textinput import TextInput
from kivy.graphics import Color, Rectangle, RoundedRectangle, Line, Ellipse
from kivy.animation import Animation
from kivy.core.window import Window
from kivy.core.text import LabelBase

try:
    import certifi
    os.environ.setdefault('SSL_CERT_FILE', certifi.where())
except Exception:
    pass

import core
from dil import t


def kubik_bezier(x1, y1, x2, y2):
    """1.4.0: CSS cubic-bezier eşdeğeri Kivy geçişi (t -> ilerleme). 64 noktalı tablo bir kez; çağrı O(1)."""
    def b(t, p1, p2): return 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3
    n = 64; xs = [b(i / n, x1, x2) for i in range(n + 1)]; ys = [b(i / n, y1, y2) for i in range(n + 1)]
    def f(t):
        if t <= 0: return 0.
        if t >= 1: return 1.
        lo, hi = 0, n
        while hi - lo > 1:
            m = (lo + hi) // 2
            if xs[m] < t: lo = m
            else: hi = m
        u = (t - xs[lo]) / ((xs[hi] - xs[lo]) or 1)
        return ys[lo] + (ys[hi] - ys[lo]) * u
    return f


# 1.4.0 hareket dili (tasarım örneği): ad -> (süre, eğri)
EGRI = {'ac': kubik_bezier(.05, .7, .1, 1.), 'kapa': kubik_bezier(.3, 0, .8, .15),
        'standart': kubik_bezier(.2, 0, 0, 1), 'yavasla': kubik_bezier(0, 0, 0, 1)}
SURE = {'ac': .5, 'kapa': .2, 'tutamac': .2, 'oynat': .2, 'sarma': .25, 'tema': .2, 'geri_yay': .3}
import android_bridge as ab
import geri_bildirim as gb
from oynatma import Denetci

BURADA = os.path.dirname(os.path.abspath(__file__))
LabelBase.register('mdi', os.path.join(BURADA, 'assets', 'phosphor.ttf'))   # 1.4.0: Phosphor (MIT)
_FD = os.path.join(BURADA, 'assets', 'fonts')


def _yazi_kaydet(ad, dosya):
    """1.5.2: sabit Medium + Bold dosyası (bold=True gerçek kalın kesimi kullanır, sahte kalın değil)."""
    from tema import YAZI_KALIN
    k = YAZI_KALIN.get(dosya)
    k = os.path.join(_FD, k) if k and os.path.exists(os.path.join(_FD, k)) else None
    LabelBase.register(ad, os.path.join(_FD, dosya), fn_bold=k)
from tema import YAZI_TIPLERI, GRADYAN, HIZLAR
for _ad, _dosya in YAZI_TIPLERI.items():
    if _dosya and os.path.exists(os.path.join(_FD, _dosya)):
        _yazi_kaydet('soz_' + _ad, _dosya)
# Yumuşak tipografi: arayüzün varsayılan yazı tipi Manrope (Roboto adı üzerine kaydedilir)
from tema import TEMA as _T, ARAYUZ_YAZI as _YT, VARSAYILAN_SOZ_YAZI
_ui = _YT.get(_T.get('yazi', 'Manrope')) or 'Manrope-Medium.ttf'
if os.path.exists(os.path.join(_FD, _ui)):
    _yazi_kaydet('Roboto', _ui)


def yazi_tipi(ad):
    return 'soz_' + ad if YAZI_TIPLERI.get(ad) and os.path.exists(os.path.join(_FD, YAZI_TIPLERI[ad])) else 'Roboto'


def _karis(a, b, t):
    a, b = hx(a), hx(b)
    return '%02x%02x%02x' % tuple(int(255 * (a[i] + (b[i] - a[i]) * t)) for i in range(3))


def gradyan_metin(t, pal):
    """Satırı harf harf pal[0] -> pal[1] (-> pal[0]) yumuşak geçişle boyar (markup)."""
    n = len(t)
    if n <= 1 or len(pal) < 2: return '[color=' + pal[0].lstrip('#') + ']' + esc(t) + '[/color]'
    out, son = [], None
    for k, c in enumerate(t):
        x = k / (n - 1)
        r = _karis(pal[0], pal[1], (1 - abs(1 - 2 * x)) if len(pal) == 2 else x)  # altın kenarlar, gümüş orta
        if r != son:
            if son: out.append('[/color]')
            out.append('[color=' + r + ']'); son = r
        out.append(esc(c))
    return ''.join(out) + '[/color]'


def soz_2d():
    """1.5.7 '2d': tüm satırlar tema vurgusunda; pasif tema alfası, aktif vurgunun parlak tonu.
    1.5.13: soz_pasif_alfa tema anahtarı (O/Q WCAG); yoksa açık d0 / koyu 8c.
    Döner: (pasif 'RRGGBBAA', aktif 'RRGGBB')."""
    v = TEMA['vurgu_altin']
    aktif = _karis(v, '#000000', .35) if TEMA.get('acik') else _karis(v, '#FFFFFF', .45)
    alfa = TEMA.get('soz_pasif_alfa') or ('d0' if TEMA.get('acik') else '8c')
    return v.lstrip('#')[:6] + alfa, aktif


SOZ_ODAK = '#C9AE6E'   # kaydırırken odak satırı: soluk altın
from tema import hx, TEMA, SOZ_TEMALARI, I, SEKMELER, KAYNAKLAR, SEKME_RENK, sekme_renk

Window.clearcolor = hx(TEMA['obsidyen'])
try: Window.softinput_mode = 'below_target'
except Exception: pass


def esc(s):
    return (s or '').replace('&', '&amp;').replace('[', '&bl;').replace(']', '&br;')


# ===================== bileşenler =====================
class Ikon(ButtonBehavior, Label):
    ad = StringProperty('')
    alan = NumericProperty(dp(44))
    boyut = StringProperty('24sp')
    alfa = NumericProperty(.92)

    def on_press(self):
        Animation.cancel_all(self, 'opacity'); self.opacity = .45

    def on_release(self):
        Animation(opacity=1, d=.18).start(self)

    def on_touch_up(self, t):
        if t.grab_current is self and not self.collide_point(*t.pos):
            Animation(opacity=1, d=.18).start(self)
        return super().on_touch_up(t)


def oynat_sekli(cx, cy, g, ad):
    """1.4.0: oynat/duraklat simgesi yazı tipi glifi DEĞİL, geometri: font taban çizgisi/yan boşluk kayması yok.
    Duraklat: merkeze göre simetrik iki eşit çubuk (sınır kutusu merkezi = düğme merkezi).
    Oynat: dikeyde ortalı üçgen; yatayda AĞIRLIK MERKEZİ düğme merkezinde (optik ortalama: kutu w/6 sağa kayar).
    Döner: {'cubuklar': [(x, y, w, h), ...], 'r': yarıçap} ya da {'ucgen': [x1, y1, x2, y2, x3, y3]}."""
    if ad.startswith('pause'):
        h, w, ara = .60 * g, .19 * g, .17 * g
        return {'cubuklar': [(cx - ara / 2 - w, cy - h / 2, w, h), (cx + ara / 2, cy - h / 2, w, h)], 'r': w * .32}
    h = .64 * g; w = h * .88
    sol = cx - w / 3.                     # ağırlık merkezi x = (sol + sol + sol + w) / 3 = cx
    return {'ucgen': [sol, cy - h / 2, sol, cy + h / 2, sol + w, cy]}


class OynatDugme(Ikon):
    """1.4.0: parlak dairesel oynat/duraklat; simge değişiminde 200 ms 'standart' biçim geçişi.
    Simge kanvas şekli olarak çizilir (oynat_sekli) — glif metrikleri yüzünden kaymaz."""
    morf = NumericProperty(1.)
    renk = ListProperty([1, 1, 1, 1])   # simge rengi (Label 'color' saydam: glif dokusu asla çizilmez)

    def __init__(self, **kw):
        super().__init__(**kw)
        from kivy.graphics import InstructionGroup
        self._sekil = InstructionGroup(); self.canvas.after.add(self._sekil)
        self.bind(pos=self._ciz_sekil, size=self._ciz_sekil, ad=self._ciz_sekil, morf=self._ciz_sekil,
                  renk=self._ciz_sekil)
        Clock.schedule_once(self._ciz_sekil, 0)

    def on_kv_post(self, *_):
        # Label'ın glif dokusu (font metrikleri yüzünden kayık) hiç çizilmez: ana kanvasın Color/Rectangle'ı atılır
        for ins in [x for x in self.canvas.children if isinstance(x, (Color, Rectangle))]:
            if ins in self.canvas.children: self.canvas.remove(ins)

    def sekil(self):
        return oynat_sekli(self.center_x, self.center_y, sp(30) * self.morf, self.ad or 'play')

    def _ciz_sekil(self, *_):
        from kivy.graphics import Triangle
        g = self._sekil; g.clear(); g.add(Color(*self.renk)); sk = self.sekil()
        for x, y, w, h in sk.get('cubuklar', ()):
            g.add(RoundedRectangle(pos=(x, y), size=(w, h), radius=[sk['r']]))
        if 'ucgen' in sk:
            p = sk['ucgen']; g.add(Triangle(points=p))
            g.add(Line(points=p, close=True, width=dp(1.1), joint='round'))   # köşeleri yumuşatır (simetrik)

    def on_text(self, *_):
        if self.text: self.text = ''      # <Ikon> kv kuralı glifi geri yazmasın: simge yalnız kanvas şekli

    def on_ad(self, *_):
        if self.get_root_window() is None: return
        Animation.cancel_all(self, 'morf'); self.morf = .55
        Animation(morf=1., d=SURE['oynat'], t=EGRI['standart']).start(self)


class Dokunmatik:
    """Kart satırları: dokun, uzun bas (0.5 sn), yatay kaydır."""
    basili = NumericProperty(0)

    def on_touch_down(self, t):
        if not self.collide_point(*t.pos) or getattr(t, 'is_mouse_scrolling', False): return False
        t.grab(self)
        self.basili = 1
        self._uzun_oldu = False
        # ScrollView dokunuşu gecikmeli iletebilir: başlangıcı parmağın İLK değdiği yere göre al
        self._ox = t.x - (t.sx - t.osx) * Window.width
        self._oy = t.y - (t.sy - t.osy) * Window.height
        Clock.unschedule(self._uzun)
        Clock.schedule_once(self._uzun, .5)
        return True

    def _uzun(self, *_):
        self._uzun_oldu = True; self.basili = 0
        self.uzun_bas()

    def on_touch_move(self, t):
        if t.grab_current is self:
            if abs(t.x - self._ox) > dp(10) or abs(t.y - self._oy) > dp(10):
                Clock.unschedule(self._uzun); self.basili = 0
            return True
        return False

    def on_touch_up(self, t):
        if t.grab_current is not self: return False
        t.ungrab(self)
        Clock.unschedule(self._uzun)
        self.basili = 0
        dx, dy = t.x - self._ox, t.y - self._oy
        if self._uzun_oldu: return True
        if abs(dx) > dp(70) and abs(dy) < abs(dx) / 2:
            if self.kaydir(dx): t.ud['kart_kaydi'] = True
            return True
        if abs(dx) < dp(14) and abs(dy) < dp(14) and self.collide_point(*t.pos):
            self.tik()
        return True

    def tik(self): pass

    def uzun_bas(self): pass

    def kaydir(self, dx): return False


class Kart(Dokunmatik, BoxLayout):
    baslik = StringProperty('')
    alt = StringProperty('')
    sag = StringProperty('')
    sag_ikon = BooleanProperty(False)
    ikon = StringProperty('nota')
    vurgu = BooleanProperty(False)
    kaynak = StringProperty('')
    i = NumericProperty(0)
    deger = StringProperty('')

    soluk = BooleanProperty(False)     # 1.5.0: 'Çalındı' satırı (sönük)
    cerceve = BooleanProperty(False)   # 1.5.0: 'Şimdi çalıyor' altın çerçeve
    ekle = BooleanProperty(False)   # 1.4.5: sağda kuyruğa ekle düğmesi (öneriler)

    def on_touch_down(self, t):
        b = self.ids.get('ekle_b')
        if self.ekle and b is not None and b.collide_point(*t.pos) and not getattr(t, 'is_mouse_scrolling', False):
            t.grab(self); t.ud['ekle_b'] = time.time(); b.opacity = .5; return True
        return super().on_touch_down(t)

    def on_touch_move(self, t):
        if t.grab_current is self and 'ekle_b' in t.ud: return True
        return super().on_touch_move(t)

    def on_touch_up(self, t):
        if t.grab_current is self and 'ekle_b' in t.ud:
            t.ungrab(self); b = self.ids.get('ekle_b')
            if b is not None: b.opacity = 1
            if b is not None and b.collide_point(*t.pos):
                a_ = App.get_running_app(); a_._ekle_dugme = b
                a_.kart_ekle(self.kaynak, self.i, time.time() - t.ud.pop('ekle_b') < .5)
            return True
        return super().on_touch_up(t)

    def _rozet_sifirla(self, *_):
        # 1.5.1b: RecycleView satırı başka şarkıya geçince önceki şarkının altın rozeti kalmasın
        b = self.ids.get('ekle_b')
        if b is not None and getattr(b, '_gb_rozet', None):
            try: gb.kuyruk_geri(b, App.get_running_app().tk)
            except Exception: pass

    def on_baslik(self, *_): self._rozet_sifirla()

    def on_i(self, *_): self._rozet_sifirla()

    def tik(self): App.get_running_app().kart_tik(self.kaynak, self.i, self.deger)

    def uzun_bas(self): App.get_running_app().kart_uzun(self.kaynak, self.i, self.deger)

    def kaydir(self, dx): return App.get_running_app().kart_kaydir(self.kaynak, self.i, dx)


# 1.5.8: Ara sekmesi bölüm cam kartları (çok saydam, bulanıklık yok) + 'Son aramalar' ince ayraç
from kivy.graphics import InstructionGroup
from kivy.graphics.texture import Texture
import math as _math
_CAM_DOKU = {}


def _cam_doku(tur):
    d = _CAM_DOKU.get(tur)
    if d is None:
        n = 64
        if tur == 'yatay':   # ortada güçlü, iki kenara kaybolan
            al = [int(255 * (_math.sin(_math.pi * (i + .5) / n) ** 1.5)) for i in range(n)]
            d = Texture.create(size=(n, 1), colorfmt='rgba')
            d.blit_buffer(bytes(b for a in al for b in (255, 255, 255, a)), colorfmt='rgba', bufferfmt='ubyte')
        else:                # dikey parlama: üstte dolu, aşağı söner (doku y=0 alttadır)
            al = [int(255 * ((i + .5) / n) ** 1.6) for i in range(n)]
            d = Texture.create(size=(1, n), colorfmt='rgba')
            d.blit_buffer(bytes(b for a in al for b in (255, 255, 255, a)), colorfmt='rgba', bufferfmt='ubyte')
        d.wrap = 'clamp_to_edge'
        _CAM_DOKU[tur] = d
    return d


class CamParca(object):
    """Satırın arkasına kendi cam kart parçasını çizer: kart = ''|'ust'|'orta'|'alt'|'tek'."""
    kart = StringProperty('')
    ayrac = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(**kw)
        self._cam = InstructionGroup()
        self.canvas.before.insert(0, self._cam)
        self.bind(pos=self._cam_ciz, size=self._cam_ciz, kart=self._cam_ciz, ayrac=self._cam_ciz)
        a = App.get_running_app()
        if a: a.bind(tk=self._cam_ciz)
        self._cam_ciz()

    def _cam_ciz(self, *_):
        g = self._cam; g.clear()
        k = self.kart
        a = App.get_running_app(); T = a.tk if a else TEMA
        acik = bool(T.get('acik'))
        if k:
            m = dp(14); r = dp(16)
            x0, x1 = self.x + m, self.right - m; y0, y1 = self.y, self.top
            ust, alt = k in ('ust', 'tek'), k in ('alt', 'tek')
            dolgu = (30 if acik else 6) / 255.
            g.add(Color(1, 1, 1, dolgu))
            rad = [r if ust else 0, r if ust else 0, r if alt else 0, r if alt else 0]
            g.add(RoundedRectangle(pos=(x0, y0), size=(x1 - x0, y1 - y0), radius=rad))
            if ust:   # yumuşak üst parlama
                g.add(Color(1, 1, 1, (30 if acik else 10) / 255.))
                g.add(RoundedRectangle(pos=(x0, y0), size=(x1 - x0, y1 - y0), radius=rad, texture=_cam_doku('dikey')))
            # ince kenar: üstte belirgin, aşağı doğru söner
            kat = {'ust': 1., 'orta': .7, 'alt': .45, 'tek': .8}[k]
            g.add(Color(1, 1, 1, (140 if acik else 48) / 255. * kat))
            w = dp(.8)
            if ust and alt:
                g.add(Line(rounded_rectangle=(x0, y0, x1 - x0, y1 - y0, r), width=w))
            elif ust:
                g.add(Line(points=[x0, y0, x0, y1 - r], width=w))
                g.add(Line(points=[x1, y0, x1, y1 - r], width=w))
                g.add(Line(circle=(x0 + r, y1 - r, r, 270, 360), width=w))
                g.add(Line(circle=(x1 - r, y1 - r, r, 0, 90), width=w))
                g.add(Line(points=[x0 + r, y1, x1 - r, y1], width=w))
            elif alt:
                g.add(Line(points=[x0, y1, x0, y0 + r], width=w))
                g.add(Line(points=[x1, y1, x1, y0 + r], width=w))
                g.add(Line(circle=(x0 + r, y0 + r, r, 180, 270), width=w))
                g.add(Line(circle=(x1 - r, y0 + r, r, 90, 180), width=w))
                g.add(Line(points=[x0 + r, y0, x1 - r, y0], width=w))
            else:
                g.add(Line(points=[x0, y0, x0, y1], width=w))
                g.add(Line(points=[x1, y0, x1, y1], width=w))
        if self.ayrac:   # vurgu renginde, ortada güçlü, kenarlarda kaybolan çizgi
            g.add(Color(*hx(T.get('vurgu_altin', '#E6C77F'), (150 if acik else 110) / 255.)))
            g.add(Rectangle(pos=(self.x + dp(34), self.y), size=(self.width - dp(68), dp(1)), texture=_cam_doku('yatay')))


class Bosluk(CamParca, Widget):
    """Ara: bölümler arası boşluk / kart alt payı."""
    pass


class Oneri(CamParca, Dokunmatik, BoxLayout):
    metin = StringProperty('')
    ikon = StringProperty('ara')
    tur = StringProperty('ara')
    ok = BooleanProperty(True)
    veri = ObjectProperty(None, allownone=True)
    panel = ObjectProperty(None, allownone=True)
    silinir = BooleanProperty(False)   # son arama / son çalınan: × ya da sola kaydır = kaldır

    def on_touch_down(self, t):
        b = self.ids.get('ekle_b')
        if self.tur == 'sarki' and self.veri and b is not None and b.collide_point(*t.pos):
            t.grab(self); t.ud['ekle_b'] = time.time(); t.ud['kaydirma_yok'] = True; b.opacity = .5; return True
        if self.silinir and self.collide_point(*t.pos):
            t.ud['kaydirma_yok'] = True          # satırda kaydırma sekme değiştirmez, satırı siler
            x = self.ids.get('sil_x')
            if x is not None and x.collide_point(*t.pos):
                self.sil(); return True
        return super().on_touch_down(t)

    def on_touch_move(self, t):
        if t.grab_current is self and 'ekle_b' in t.ud: return True
        return super().on_touch_move(t)

    def on_touch_up(self, t):
        if t.grab_current is self and 'ekle_b' in t.ud:
            t.ungrab(self); b = self.ids.get('ekle_b'); b.opacity = 1
            if b.collide_point(*t.pos):
                a_ = App.get_running_app(); a_._ekle_dugme = b
                a_.oneri_kuyruga(self.veri, time.time() - t.ud.pop('ekle_b') < .5)
            return True
        return super().on_touch_up(t)

    def kaydir(self, dx):
        if self.silinir and dx < 0:
            self.sil(); return True
        return False

    def sil(self):
        if self.panel: self.panel.oneri_sil(self)

    def tik(self):
        if self.panel: self.panel.oneri_sec(self)


class Avatar(ButtonBehavior, Widget):
    """1.4.0: sanatçı fotoğrafı: daire kırpma + hafif koyu örtü + ince gümüş halka; yoksa baş harf.
    Fotoğraf arka planda (core.sanatci_foto); dokusu ana iş parçacığında bir kez oluşturulur, bellek önbelleğinde."""
    ad = StringProperty('')
    _DOKU = OrderedDict()   # ad -> texture (ya da False = yok); 1.4.2: LRU, en çok DOKU_SINIR
    DOKU_SINIR = 100

    @classmethod
    def _doku_koy(cls, ad, doku):
        cls._DOKU[ad] = doku; cls._DOKU.move_to_end(ad)
        if len(cls._DOKU) > cls.DOKU_SINIR:
            canli = {w.ad for w in cls._canli}
            for k in list(cls._DOKU):
                if len(cls._DOKU) <= cls.DOKU_SINIR: break
                if k in canli or cls._DOKU[k] is None: continue   # ekrandaki / yüklenen kalır
                del cls._DOKU[k]

    def __init__(self, **kw):
        super().__init__(**kw)
        self._harf = Label(font_size='20sp', color=hx(TEMA['gumus'], .85), bold=True)
        self.add_widget(self._harf)
        self.bind(pos=self._ciz, size=self._ciz, ad=self._ad_degisti)
        self._ad_degisti()

    def _ad_degisti(self, *a):
        ad = self.ad
        if ad and ad not in Avatar._DOKU:
            Avatar._doku_koy(ad, None)
            def is_():
                try: yol = core.sanatci_foto(ad)
                except Exception: yol = None
                self._geldi(ad, yol)
            threading.Thread(target=is_, daemon=True, name='avatar').start()
        self._ciz()

    @mainthread
    def _geldi(self, ad, yol):
        doku = False
        if yol:
            try:
                from kivy.core.image import Image as CoreImage
                t = CoreImage(yol).texture; k = min(t.width, t.height)
                doku = t.get_region((t.width - k) // 2, (t.height - k) // 2, k, k)
            except Exception: doku = False
        Avatar._doku_koy(ad, doku)
        for w in list(Avatar._canli):
            if w.ad == ad: w._ciz()

    _canli = set()

    def on_parent(self, w, p):
        (Avatar._canli.add if p is not None else Avatar._canli.discard)(self)

    def _ciz(self, *a):
        d = Avatar._DOKU.get(self.ad)
        if self.ad in Avatar._DOKU: Avatar._DOKU.move_to_end(self.ad)
        r = min(self.width, self.height); x = self.center_x - r / 2; y = self.center_y - r / 2
        self.canvas.before.clear()
        with self.canvas.before:
            if d:
                Color(1, 1, 1, 1); Ellipse(pos=(x, y), size=(r, r), texture=d)
                Color(0, 0, 0, .22); Ellipse(pos=(x, y), size=(r, r))          # hafif koyu örtü
            else:
                Color(*hx(TEMA['karo'], 1)); Ellipse(pos=(x, y), size=(r, r))  # soluk daire
            Color(*hx(TEMA['gumus'], .45)); Line(circle=(self.center_x, self.center_y, r / 2 - dp(.6)), width=dp(.8))
        self._harf.text = '' if d else (self.ad[:1].upper() if self.ad else '')
        self._harf.center = self.center; self._harf.font_size = max(12, r * .38)


class SanatciSirasi(BoxLayout):
    """Arama: SANATÇILAR yatay avatar satırı."""
    sanatcilar = ListProperty([])
    kaynak = StringProperty('arama')

    def on_sanatcilar(self, *a):
        kutu = self.ids.kutu; kutu.clear_widgets()
        for ad in self.sanatcilar:
            b = BoxLayout(orientation='vertical', size_hint=(None, 1), width=dp(76), spacing=dp(6))
            av = Avatar(ad=ad, size_hint=(None, None), size=(dp(64), dp(64)), pos_hint={'center_x': .5})
            av.bind(on_release=lambda w: App.get_running_app().kart_tik(self.kaynak, -1, 'sanatci:' + w.ad))
            b.add_widget(av)
            b.add_widget(Label(text=ad, font_size='12sp', color=hx(TEMA['sanatci']), shorten=True,
                               size_hint_y=None, height=dp(18), text_size=(dp(74), None), halign='center'))
            kutu.add_widget(b)
        kutu.width = len(self.sanatcilar) * (dp(76) + dp(10))


class SanatciKarti(Dokunmatik, BoxLayout):
    """1.5.16: Favoriler/Geçmiş sanatçı kartı (avatar + ad + 'N şarkı'). Dokun = o sanatçının o listedeki şarkıları;
    uzun bas = Çal / Karışık / Kuyruğa / Aç. Boş kart (tek sayıda son sıra) dokunuş almaz."""
    ad = StringProperty('')
    alt = StringProperty('')
    deger = StringProperty('')
    kaynak = StringProperty('listeler')

    def on_touch_down(self, t):
        if not self.ad: return False
        return super().on_touch_down(t)

    def tik(self): App.get_running_app().kart_tik(self.kaynak, 0, self.deger)

    def uzun_bas(self): App.get_running_app().kart_uzun(self.kaynak, 0, self.deger)


class SanatciKartSirasi(BoxLayout):
    """1.5.16: Liste satırı başına iki sanatçı kartı (RecycleView tek satır = iki kart)."""
    ad1 = StringProperty(''); alt1 = StringProperty(''); deger1 = StringProperty('')
    ad2 = StringProperty(''); alt2 = StringProperty(''); deger2 = StringProperty('')


class SanatciBaslik(BoxLayout):
    """Sanatçı sayfası başlığı: büyük avatar + ad + şarkı sayısı."""
    baslik = StringProperty('')
    alt = StringProperty('')
    deger = StringProperty('')
    kaynak = StringProperty('')
    i = NumericProperty(-1)
    ikon = StringProperty('mikrofon')
    vurgu = BooleanProperty(True)


class BolumBaslik(CamParca, BoxLayout):
    """Küçük bölüm başlığı + sağda sade 'tümünü temizle' (çöp) simgesi."""
    metin = StringProperty('')
    tur = StringProperty('')
    panel = ObjectProperty(None, allownone=True)

    def temizle(self):
        if self.panel: self.panel.bolum_temizle(self.tur)


class CalindiBaslik(ButtonBehavior, BoxLayout):
    """1.5.0: Kuyruk sekmesi 'Çalındı · N' katlanır başlığı."""
    metin = StringProperty('')
    acik = BooleanProperty(False)
    basili = NumericProperty(0)

    def on_press(self): self.basili = 1

    def on_release(self):
        self.basili = 0
        App.get_running_app().calindi_ac_kapa()

    def on_touch_up(self, t):
        self.basili = 0
        return super().on_touch_up(t)


class BilgiSatiri(BoxLayout):
    ikon = StringProperty('bilgi')
    metin = StringProperty('')


class YukleniyorSatiri(BoxLayout):
    """1.4.6b: listenin altında belirgin 'yükleniyor' satırı: dönen halka + nabız gibi atan noktalar."""
    metin = StringProperty(t('Daha fazla öneri yükleniyor…'))
    adim = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(orientation='horizontal', size_hint_y=None, height=dp(72), padding=(dp(24), 0), spacing=dp(14), **kw)
        self._halka = Widget(size_hint=(None, None), size=(dp(22), dp(22)))
        with self._halka.canvas:
            Color(*hx(TEMA['altin']))
            self._cizgi = Line(width=dp(1.6))
        self._halka.bind(pos=self._ciz, size=self._ciz)
        hk = AnchorLayout(size_hint_x=None, width=dp(22)); hk.add_widget(self._halka)
        self.add_widget(hk)
        self._lbl = Label(color=hx(TEMA['gumus']), font_size='14sp', halign='left', valign='middle')
        self._lbl.bind(size=lambda w, *_: setattr(w, 'text_size', w.size))
        self.add_widget(self._lbl)
        self.bind(metin=self._yaz, adim=self._yaz); self._yaz()
        self._saat = None

    def on_parent(self, _w, p):
        if p is not None and self._saat is None: self._saat = Clock.schedule_interval(self._tik, 1 / 20.)
        elif p is None and self._saat is not None: self._saat.cancel(); self._saat = None

    def _tik(self, dt):
        self.adim = (self.adim + dt) % 60; self._ciz()

    def _yaz(self, *_):
        n = int(self.adim * 2.5) % 4
        self._lbl.text = self.metin.rstrip('…').rstrip('.') + '.' * n

    def _ciz(self, *_):
        w = self._halka; a = (self.adim * 360) % 360
        self._cizgi.circle = (w.center_x, w.center_y, w.width / 2, a, a + 270)


class Liste(RecycleView):
    """Kart listesi; her öğenin 'height' değeri satır boyuna ('ks') çevrilir (karışık satır yükseklikleri)."""

    def on_data(self, *_):
        _v = {'ekle': False, 'soluk': False, 'cerceve': False}   # 1.4.5/1.5.0: yeniden kullanılan satırda eski durum kalmasın
        if any(d.get('viewclass') == 'Kart' and any(k not in d for k in _v) for d in self.data):
            self.data = [dict(_v, **d) if d.get('viewclass') == 'Kart' else d for d in self.data]; return
        _c = ('Oneri', 'BolumBaslik', 'Bosluk')   # 1.5.8: cam kart parçası durumu taşınmasın
        if any(d.get('viewclass') in _c and ('kart' not in d or 'ayrac' not in d) for d in self.data):
            self.data = [dict({'kart': '', 'ayrac': False}, **d) if d.get('viewclass') in _c else d for d in self.data]; return
        if any('ks' not in d for d in self.data):
            self.data = [dict(d, ks=(None, d.get('height', dp(72)))) for d in self.data]


class Ilerleme(Widget):
    """İnce gümüş ilerleme çizgisi + küçük düğme; sürüklenebilir."""
    sure = NumericProperty(0)
    deger = NumericProperty(0)
    oran = NumericProperty(0)
    zamanlar = BooleanProperty(False)
    sol_yazi = StringProperty('0:00')
    sag_yazi = StringProperty('0:00')
    kenar = NumericProperty(dp(6))
    dugme = NumericProperty(dp(10))
    cizgi_y = NumericProperty(0)
    surukleniyor = BooleanProperty(False)
    __events__ = ('on_birak',)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self._y, size=self._y, zamanlar=self._y, deger=self._oran, sure=self._oran)
        self._y(); self._oran()

    def _y(self, *_):
        self.cizgi_y = self.y + (self.height * .64 if self.zamanlar else self.height / 2)

    YUMUSAK = SURE['sarma']   # sn: ±10 sn gibi atlamalarda çubuk yumuşakça kayar
    def _oran(self, *_):
        if self.surukleniyor: return        # sürüklerken konum yoklaması çubuğu ASLA geri çekmez
        yeni = max(0., min(1., self.deger / self.sure)) if self.sure else 0.
        Animation.cancel_all(self, 'oran')
        if self.sure and abs(yeni - self.oran) * self.sure > 2.5 and self.get_root_window() is not None:
            Animation(oran=yeni, d=self.YUMUSAK, t=EGRI['yavasla']).start(self)
        else:
            self.oran = yeni

    def _oran_dokunus(self, t):
        w = self.width - 2 * self.kenar
        self.oran = max(0., min(1., (t.x - self.x - self.kenar) / w)) if w > 0 else 0
        if self.zamanlar and self.sure:
            self.sol_yazi = core.sure_metni(self.oran * self.sure, '0:00')

    def on_touch_down(self, t):
        if not self.collide_point(*t.pos) or not self.sure: return super().on_touch_down(t)
        t.grab(self); t.ud['kaydirma_yok'] = True
        self.surukleniyor = True; Animation.cancel_all(self, 'oran')
        Animation(dugme=dp(16), d=SURE['tutamac'], t=EGRI['standart']).start(self)
        self._oran_dokunus(t)
        return True

    def on_touch_move(self, t):
        if t.grab_current is self:
            self._oran_dokunus(t); return True
        return super().on_touch_move(t)

    def on_touch_up(self, t):
        if t.grab_current is self:
            t.ungrab(self)
            self._oran_dokunus(t)
            self.surukleniyor = False
            Animation(dugme=dp(10), d=SURE['tutamac'], t=EGRI['standart']).start(self)
            self.dispatch('on_birak', self.oran * self.sure)
            return True
        return super().on_touch_up(t)

    def on_birak(self, deger): pass


class Anahtar(ButtonBehavior, Widget):
    """Özel gümüş anahtar (CheckBox yerine)."""
    acik = BooleanProperty(False)
    kay = NumericProperty(0)

    def on_acik(self, *_):
        Animation(kay=1 if self.acik else 0, d=.16, t='out_quad').start(self)


class Cubuklar(Widget):
    """Küçük çubuk grafik; isi=True ise ısı şeridi (opaklık değere göre)."""
    degerler = ListProperty([])
    etiketler = ListProperty([])
    isi = BooleanProperty(False)
    deger_yazi = ListProperty([])   # çubuk üstü değerler (ör. dakika)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.size_hint_y = None; self.height = dp(64)
        self._lbl = []
        self.bind(pos=self._ciz, size=self._ciz, degerler=self._ciz)

    def _ciz(self, *a):
        from kivy.graphics import Color, RoundedRectangle
        self.canvas.clear()
        for l in self._lbl: self.remove_widget(l)
        self._lbl = []
        n = len(self.degerler)
        if not n: return
        m = max(self.degerler) or 1
        ara = dp(3 if n > 12 else 8); w = (self.width - ara * (n - 1)) / n
        alt = dp(16); ust = dp(14) if self.deger_yazi else 0; h = self.height - alt - ust
        altin, gumus = hx(TEMA['vurgu_altin']), hx(TEMA['gumus'])
        with self.canvas:
            for i, v in enumerate(self.degerler):
                x = self.x + i * (w + ara); r = v / m
                if self.isi:
                    Color(*(altin[:3] if r > .66 else gumus[:3]), .08 + .9 * r)
                    RoundedRectangle(pos=(x, self.y + alt), size=(w, h), radius=[dp(4)])
                else:
                    Color(*hx(TEMA['karo'])[:3], 1)
                    RoundedRectangle(pos=(x, self.y + alt), size=(w, h), radius=[dp(6)])
                    Color(*(altin if v == m and v > 0 else gumus)[:3], .95)
                    if v > 0:
                        RoundedRectangle(pos=(x, self.y + alt), size=(w, max(dp(4), h * r)), radius=[dp(6)])
        for i, e in enumerate(self.etiketler[:n]):
            if not e: continue
            l = Label(text=e, font_size='10sp', color=hx(TEMA['gumus_soluk']), size=(max(w, dp(16)), alt),
                      pos=(self.x + i * (w + ara) + w / 2 - max(w, dp(16)) / 2, self.y), size_hint=(None, None))
            self.add_widget(l); self._lbl.append(l)
        for i, e in enumerate(self.deger_yazi[:n]):
            if not e: continue
            r = self.degerler[i] / m
            l = Label(text=e, font_size='9.5sp', color=hx(TEMA['sanatci']), size=(max(w, dp(20)), ust), size_hint=(None, None),
                      pos=(self.x + i * (w + ara) + w / 2 - max(w, dp(20)) / 2, self.y + alt + max(dp(4), h * r)))
            self.add_widget(l); self._lbl.append(l)


class IstatKart(BoxLayout):
    """Yumuşak istatistik kartı: ikon + büyük sayı + kısa yazı (+ isteğe bağlı grafik)."""
    giris = NumericProperty(1.)     # 1.4.0 giriş: 0 gizli + 16 dp aşağıda .. 1 yerinde

    def on_giris(self, _, v):
        self.opacity = v; self._kay.y = -dp(16) * (1 - v)

    def __init__(self, ikon='istat', sayi='', yazi='', genis=False, cubuk=None, vurgu=False, ek='', **kw):
        super().__init__(orientation='vertical', size_hint_y=None, padding=(dp(16), dp(14)), spacing=dp(6), **kw)
        from kivy.graphics import Color, RoundedRectangle, PushMatrix, PopMatrix, Translate
        self.etiket = yazi; self.giris_n = 0
        with self.canvas.before:
            PushMatrix(); self._kay = Translate(0, 0)
        with self.canvas.after:
            PopMatrix()
        with self.canvas.before:
            Color(*hx(TEMA['kart'])); self._bg = RoundedRectangle(radius=[dp(TEMA['kart_yaricap'])])
        self.bind(pos=lambda *a: setattr(self._bg, 'pos', self.pos), size=lambda *a: setattr(self._bg, 'size', self.size))
        ust = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(10))
        ust.add_widget(Label(text=I.get(ikon, I['nota']), font_name='mdi', font_size='22sp', size_hint_x=None, width=dp(26),
                             color=hx(TEMA['vurgu_altin']) if vurgu else hx(TEMA['gumus'])))
        if genis:
            l = Label(text=yazi, font_size='13sp', color=hx(TEMA['gumus_soluk']), halign='left', valign='middle')
            l.bind(size=lambda w, v: setattr(w, 'text_size', v)); ust.add_widget(l)
            ust.add_widget(Label(text=sayi, font_size='15sp', bold=True, color=hx(TEMA['beyaz']), size_hint_x=None,
                                 width=dp(90), halign='right', valign='middle', text_size=(dp(90), dp(30))))
            self.add_widget(ust); self.add_widget(cubuk or Widget(size_hint_y=None, height=0))
            self.height = dp(14 * 2 + 30 + 6) + (cubuk.height if cubuk else 0)
            return
        ust.add_widget(Widget())
        self.add_widget(ust)
        b = Label(text=sayi, font_size='26sp' if len(sayi) < 14 else '19sp', bold=True, color=hx(TEMA['beyaz']), size_hint_y=None, height=dp(36),
                  halign='left', valign='middle', shorten=True)
        b.bind(width=lambda w, v: setattr(w, 'text_size', (v, dp(36))))
        y = Label(text=yazi, font_size='12sp', color=hx(TEMA['gumus_soluk']), size_hint_y=None, height=dp(18),
                  halign='left', valign='middle', shorten=True)
        y.bind(width=lambda w, v: setattr(w, 'text_size', (v, dp(18))))
        self.add_widget(b); self.add_widget(y)
        self.height = dp(14 * 2 + 30 + 36 + 18 + 12)
        self.sayi_lbl, self.yazi_lbl = b, y
        if ek:
            e = Label(text=ek, font_size='11sp', color=hx(TEMA['sure'], .8), size_hint_y=None, height=dp(16),
                      halign='left', valign='middle', shorten=True)
            e.bind(width=lambda w, v: setattr(w, 'text_size', (v, dp(16)))); self.add_widget(e); self.height += dp(22)


class TemaKaro(ButtonBehavior, Widget):
    """Tek tema örneği: varyantın gradyanı + gümüş/altın yazı çizgileri; seçiliyse altın çerçeve + onay."""
    def __init__(self, ad, secili, bekliyor, **kw):
        super().__init__(size_hint=(None, None), size=(dp(72), dp(96)), **kw)
        import tema as _tm
        v = _tm.TEMA_VARYANT[ad]; self.ad = ad
        from kivy.graphics.texture import Texture
        buf = bytearray()
        for i in range(32):
            t = i / 31; a, b, u = (v['obsidyen'], v['obsidyen_orta'] or v['obsidyen'], t / .55) if t < .55 else (v['obsidyen_orta'] or v['obsidyen'], v['obsidyen_ust'], (t - .55) / .45)
            buf += bytes(int(255 * (hx(a)[c] + (hx(b)[c] - hx(a)[c]) * u)) for c in range(3))
        tx = Texture.create(size=(1, 32), colorfmt='rgb'); tx.blit_buffer(bytes(buf), colorfmt='rgb', bufferfmt='ubyte')
        if v.get('resim'):   # 1.5.5: resimli temanın küçük önizlemesi
            try:
                from kivy.core.image import Image as _CI
                tx = _CI(os.path.join(BURADA, 'assets', 'tema', v['resim'])).texture
            except Exception: pass
        with self.canvas:
            self._c1 = Color(*hx(TEMA['vurgu_altin'], .9 if secili or bekliyor else 0)); self._cer = Line(width=dp(1.2))
            Color(1, 1, 1, 1); self._bg = RoundedRectangle(texture=tx, radius=[dp(16)])
            Color(*hx(v['baslik'])); self._l1 = RoundedRectangle(radius=[dp(2)])
            Color(*hx(v['sanatci'])); self._l2 = RoundedRectangle(radius=[dp(2)])
            Color(*hx(v['sure'], .8)); self._l3 = RoundedRectangle(radius=[dp(2)])
        self._ok = Label(font_name='mdi', text=I['tamam'] if secili or bekliyor else '', font_size='16sp',
                         color=hx(TEMA['vurgu_altin']), size=(dp(20), dp(20)), size_hint=(None, None))
        # 1.5.6: harf yerine tema adı (ortalı, gerekirse 2 satır)
        self._ad = Label(text=v.get('ad', ad), font_size='10sp', color=hx(v['baslik']), bold=True, halign='center', valign='middle',
                         size=(dp(64), dp(26)), size_hint=(None, None), text_size=(dp(62), dp(26)), shorten=False,
                         outline_width=1, outline_color=(0, 0, 0, .35) if not v.get('acik') else (1, 1, 1, .5))
        self.add_widget(self._ok); self.add_widget(self._ad)
        self.bind(pos=self._yer, size=self._yer); self._yer()

    def _yer(self, *a):
        x, y, w, h = self.x, self.y, self.width, self.height
        self._bg.pos = (x + dp(3), y + dp(3)); self._bg.size = (w - dp(6), h - dp(6))
        self._cer.rounded_rectangle = (x + dp(1), y + dp(1), w - dp(2), h - dp(2), dp(18))
        self._l1.pos = (x + dp(12), y + h * .6); self._l1.size = (w * .55, dp(4))
        self._l2.pos = (x + dp(12), y + h * .6 - dp(9)); self._l2.size = (w * .35, dp(3))
        self._l3.pos = (x + w - dp(22), y + h * .6 - dp(9)); self._l3.size = (dp(10), dp(3))
        self._ok.pos = (x + w - dp(24), y + h - dp(24)); self._ad.pos = (x + (w - self._ad.width) / 2, y + dp(6))


class TemaSecici(BoxLayout):
    """Ayarlar: 3 küçük tema karosu (A/B/C), metinsiz; seçim kalıcı."""
    def __init__(self, secili='B', kayitli='B', sec=None, **kw):
        super().__init__(size_hint_y=None, height=dp(120), padding=(dp(20), dp(12)), spacing=dp(14), **kw)
        self.add_widget(Label(font_name='mdi', text=I['palet'], font_size='22sp', color=hx(TEMA['gumus']),
                              size_hint_x=None, width=dp(28)))
        self.karolar = {}
        # 1.5.2: 7 tema: karolar yatay kaydırılır
        from kivy.uix.scrollview import ScrollView
        import tema as _tm
        sv = ScrollView(do_scroll_y=False, bar_width=0, effect_cls='ScrollEffect')
        sira = BoxLayout(size_hint=(None, 1), spacing=dp(14)); sira.bind(minimum_width=sira.setter('width'))
        for ad in _tm.TEMA_VARYANT:
            k = TemaKaro(ad, ad == kayitli, False); k.pos_hint = {'center_y': .5}
            k.bind(on_release=lambda w: sec and sec(w.ad)); self.karolar[ad] = k; sira.add_widget(k)
        sv.add_widget(sira); self.add_widget(sv)


class AyarBaslik(Label):
    def __init__(self, **kw):
        super().__init__(font_size='11sp', color=hx(TEMA['sure'], .75), size_hint_y=None, height=dp(40),
                         halign='left', valign='bottom', padding=(dp(20), dp(6)), **kw)
        self.bind(size=lambda *a: setattr(self, 'text_size', self.size))


class AyarCizgi(ButtonBehavior, BoxLayout):
    """Dolgusuz ayar satırı: ikon + başlık/değer + sağda ok/anahtar, altta ince çizgi (şarkı satırlarıyla uyumlu)."""
    def __init__(self, ikon='ayar', baslik='', deger='', eylem=None, sag=None, cizgi=True, **kw):
        super().__init__(size_hint_y=None, height=dp(64), padding=(dp(20), dp(10), dp(18), dp(10)), spacing=dp(16), **kw)
        self.eylem = eylem; self.baslik = baslik; self.aktif = False; self.anahtar = sag if isinstance(sag, Anahtar) else None
        self.add_widget(Label(font_name='mdi', text=I.get(ikon, ''), font_size='20sp', color=hx(TEMA['gumus'], .85),
                              size_hint_x=None, width=dp(24)))
        b = BoxLayout(orientation='vertical')
        self.deger_lbl = None
        for t, c, fs in ((baslik, TEMA['baslik'], '15sp'), (deger, TEMA['sanatci'], '12sp')):
            if not t: continue
            l = Label(text=t, color=hx(c), font_size=fs, halign='left', valign='middle', shorten=True)
            l.bind(size=lambda w, *a: setattr(w, 'text_size', w.size)); b.add_widget(l)
            if c is TEMA['sanatci'] and t is deger: self.deger_lbl = l
        if self.deger_lbl is None: self.deger_lbl = Label(text='')
        self.add_widget(b)
        if isinstance(sag, Anahtar):   # 1.5.7: anahtar satırda dikey ortalı, sağ kenarı ok sütunuyla hizalı
            from kivy.uix.anchorlayout import AnchorLayout
            _k = AnchorLayout(anchor_x='right', anchor_y='center', size_hint_x=None, width=dp(58), padding=(0, 0, dp(14), 0)); _k.add_widget(sag); sag = _k
        self.add_widget(sag if sag is not None else Label(font_name='mdi', text=I['sag'] if eylem else '', font_size='20sp',
                                                          color=hx(TEMA['sanatci'], .6), size_hint_x=None, width=dp(24)))
        if cizgi:
            with self.canvas.after:
                Color(*hx(TEMA['sanatci'], .22)); self._c = Rectangle()
            self.bind(pos=self._y, size=self._y)

    def _y(self, *a): self._c.pos = (self.x + dp(60), self.y); self._c.size = (self.width - dp(78), dp(.7))

    def aktif_yap(self, a):
        """Açık/etkin ayar: alt yazı altın; anahtar varsa o da."""
        self.aktif = bool(a)
        if self.deger_lbl is not None: self.deger_lbl.color = hx(TEMA['sure']) if a else hx(TEMA['sanatci'])
        if self.anahtar is not None and self.anahtar.acik != bool(a): self.anahtar.acik = bool(a)

    acik = property(lambda self: self.aktif, lambda self, v: self.aktif_yap(v))   # Anahtar ile uyumlu

    def on_release(self):
        if self.eylem: self.eylem()


class AyarKaro(ButtonBehavior, BoxLayout):
    """Izgara karosu: çok hafif cam dolgu + ince kenar, ikon üstte, başlık + değer."""
    def __init__(self, ikon, baslik, deger, eylem=None, aktif=False, **kw):
        super().__init__(orientation='vertical', size_hint_y=None, height=dp(104), padding=(dp(16), dp(14)), spacing=dp(2), **kw)
        self.eylem = eylem
        with self.canvas.before:
            Color(*hx(TEMA['karo'], .55)); self._bg = RoundedRectangle(radius=[dp(20)])
            self._lc = Color(*hx(TEMA['parlama'] or '#FFFFFF', .06)); self._ln = Line(width=dp(.8))
        self.bind(pos=self._y, size=self._y)
        self.baslik = baslik
        ust = Label(font_name='mdi', text=I.get(ikon, ''), font_size='22sp', color=hx(TEMA['sure'], .9),
                    halign='left', valign='top', size_hint_y=None, height=dp(34))
        ust.bind(size=lambda w, *a: setattr(w, 'text_size', w.size)); self.add_widget(ust)
        for t, c, fs in ((baslik, TEMA['baslik'], '14sp'), (deger, TEMA['sanatci'], '11.5sp')):
            l = Label(text=t, color=hx(c), font_size=fs, halign='left', valign='middle', shorten=True)
            l.bind(size=lambda w, *a: setattr(w, 'text_size', w.size)); self.add_widget(l)
        self.deger_lbl = l; self.aktif_yap(aktif)

    acik = property(lambda self: self.aktif, lambda self, v: self.aktif_yap(v))   # Anahtar ile uyumlu

    def aktif_yap(self, a):
        self.aktif = bool(a)
        self._lc.rgba = hx(TEMA['sure'], .55) if a else hx(TEMA['parlama'] or '#FFFFFF', .06)
        self.deger_lbl.color = hx(TEMA['sure']) if a else hx(TEMA['sanatci'])

    def _y(self, *a):
        self._bg.pos = self.pos; self._bg.size = self.size
        self._ln.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(20))

    def on_release(self):
        if self.eylem: self.eylem()


class AyarYuvarlak(ButtonBehavior, BoxLayout):
    """Kompakt kontrol: dairesel ikon + küçük etiket."""
    def __init__(self, ikon, baslik, deger, eylem=None, aktif=False, **kw):
        super().__init__(orientation='vertical', spacing=dp(6), **kw)
        self.eylem = eylem
        kap = Widget(size_hint_y=None, height=dp(48))
        with kap.canvas:
            Color(*hx(TEMA['sure'], .22) if aktif else hx(TEMA['karo'], .8)); self._bg = Ellipse()
            Color(*hx(TEMA['parlama'] or '#FFFFFF', .08)); self._ln = Line(width=dp(.8))
        ik = Label(font_name='mdi', text=I.get(ikon, ''), font_size='22sp', color=hx(TEMA['sure'] if aktif else TEMA['gumus']))
        def y(*a):
            d = dp(48); x = kap.center_x - d / 2
            self._bg.pos = (x, kap.y); self._bg.size = (d, d); self._ln.circle = (kap.center_x, kap.y + d / 2, d / 2)
            ik.center = (kap.center_x, kap.y + d / 2)
        kap.bind(pos=y, size=y); kap.add_widget(ik); self.add_widget(kap)
        self.add_widget(Label(text=deger if len(deger) < 9 else baslik, font_size='11sp', color=hx(TEMA['sanatci']), size_hint_y=None, height=dp(16)))

    def on_release(self):
        if self.eylem: self.eylem()


class AyarHero(ButtonBehavior, BoxLayout):
    """Ayarlar üstü dinleme özeti; her sayının altında kısa, soluk açıklama. Dokununca İstatistikler."""
    baslik = t('İstatistikler')

    def __init__(self, sure=t('0 dk'), seri=0, sanatci='—', sanatci_n=0, hafta=t('0 dk'), eylem=None, **kw):
        super().__init__(orientation='vertical', size_hint_y=None, height=dp(196), padding=(dp(22), dp(18), dp(22), dp(18)), spacing=dp(2), **kw)
        self.eylem = eylem
        with self.canvas.before:
            Color(*hx(TEMA['obsidyen_ust'], .9)); self._bg = RoundedRectangle(radius=[dp(26)])
            Color(*hx(TEMA['parlama'] or '#FFFFFF', .07)); self._ln = Line(width=dp(.8))
        self.bind(pos=self._y, size=self._y)
        def lb(kap, t, c, fs, h, **k):
            l = Label(text=t, color=hx(c) if isinstance(c, str) else c, font_size=fs, halign='left', valign='middle',
                      size_hint_y=None, height=dp(h), shorten=True, **k)
            l.bind(size=lambda w, *a: setattr(w, 'text_size', w.size)); kap.add_widget(l); return l
        ust = BoxLayout(size_hint_y=None, height=dp(56))
        self.sure_lbl = lb(ust, sure, TEMA['baslik'], '38sp', 56)
        ust.add_widget(Label(font_name='mdi', text=I['sag'], font_size='20sp', color=hx(TEMA['sanatci'], .6), size_hint_x=None, width=dp(20)))
        self.add_widget(ust)
        lb(self, t('Bugün dinleme süresi'), hx(TEMA['sanatci'], .85), '11.5sp', 18)
        self.add_widget(Widget(size_hint_y=None, height=dp(12)))
        alt = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(12))
        for ik, d, a in (('ates', t('{n} gün', n=seri), t('Dinleme serisi')), ('takvim', hafta, t('Bu hafta')),
                         ('mikrofon', sanatci, t('En çok · {n} dinleme', n=sanatci_n) if sanatci_n else t('En çok dinlenen'))):
            k = BoxLayout(orientation='vertical')
            lb(k, f"[font=mdi][color=#{TEMA['sure'].lstrip('#')}]{I[ik]}[/color][/font] {d}", TEMA['baslik'], '13.5sp', 24, markup=True)
            lb(k, a, hx(TEMA['sanatci'], .8), '10.5sp', 16)
            k.add_widget(Widget()); alt.add_widget(k)
        self.add_widget(alt)

    def _y(self, *a):
        self._bg.pos = (self.x + dp(4), self.y + dp(6)); self._bg.size = (self.width - dp(8), self.height - dp(12))
        self._ln.rounded_rectangle = (self.x + dp(4), self.y + dp(6), self.width - dp(8), self.height - dp(12), dp(26))

    def on_release(self):
        if self.eylem: self.eylem()


class EqSatiri(Dokunmatik, BoxLayout):
    """1.4.2 EQ satırı: dolgusuz (Ayarlar gibi), ince gümüş ayraç; seçili = altın başlık + sol altın çizgi +
    altın 'Açık' alt yazısı + sağda altın nokta. Seçim değişimi 'secim' (0..1) ile yumuşak geçer. Renkler temadan."""
    secim = NumericProperty(0)
    GECIS = .26

    def __init__(self, ad='', secili=False, eylem=None, cizgi=True, **kw):
        super().__init__(size_hint_y=None, height=dp(72), padding=(dp(20), dp(10), dp(18), dp(10)), spacing=dp(16), **kw)
        self.ad = ad; self.eylem = eylem; self.cizgi = cizgi; self.secili = bool(secili)
        self.ikon_lbl = Label(font_name='mdi', text=I.get('eq', ''), font_size='20sp', size_hint_x=None, width=dp(24))
        self.add_widget(self.ikon_lbl)
        b = BoxLayout(orientation='vertical')
        self.baslik_lbl = Label(text=t(ad), font_size='15sp', halign='left', valign='middle', shorten=True)
        self.alt_lbl = Label(text=t('Açık'), font_size='12sp', halign='left', valign='top', shorten=True)
        for l in (self.baslik_lbl, self.alt_lbl):
            l.bind(size=lambda w, *a: setattr(w, 'text_size', w.size)); b.add_widget(l)
        self.add_widget(b)
        self.nokta = Widget(size_hint_x=None, width=dp(24))
        self.add_widget(self.nokta); self.nokta.bind(pos=self._yerles, size=self._yerles)
        with self.canvas.before:
            self._bc = Color(1, 1, 1, 0); self._bas = Rectangle()          # basılı geri bildirimi
        with self.canvas.after:
            self._cc = Color(*hx('#C9CED6', .12 if cizgi else 0)); self._cz = Rectangle()   # ayraç
            self._sc = Color(0, 0, 0, 0); self._sol = RoundedRectangle(radius=[dp(1.5)])    # sol altın çizgi
            self._nc = Color(0, 0, 0, 0); self._nk = Ellipse()                              # sağ altın nokta
        self.secim = 1. if self.secili else 0.
        self.bind(pos=self._yerles, size=self._yerles, secim=self._renk, basili=self._renk)
        self._yerles(); self._renk()
        if App.get_running_app(): App.get_running_app().bind(tk=self._renk)

    def secili_yap(self, v, anim=True):
        self.secili = bool(v); Animation.cancel_all(self, 'secim')
        if anim: Animation(secim=1. if v else 0., d=self.GECIS, t='out_cubic').start(self)
        else: self.secim = 1. if v else 0.

    @staticmethod
    def _karis(a, b, k):
        return [a[i] + (b[i] - a[i]) * k for i in range(3)] + [1]

    def _renk(self, *_):
        T = App.get_running_app().tk if App.get_running_app() else TEMA
        k = self.secim; au = list(hx(T["altin"]))
        self.baslik_lbl.color = self._karis(hx(T['baslik']), au, k)
        self.ikon_lbl.color = self._karis(hx(T['gumus'], .85), au, k)
        self.alt_lbl.color = au[:3] + [k]
        self.alt_lbl.size_hint_y = .02 + .98 * k; self.alt_lbl.opacity = k
        self._sc.rgba = au[:3] + [k]; self._nc.rgba = au[:3] + [.95 * k]
        self._bc.rgba = (1, 1, 1, .04 * self.basili)
        self._yerles()

    def _yerles(self, *_):
        self._bas.pos = self.pos; self._bas.size = self.size
        self._cz.pos = (self.x + dp(60), self.y); self._cz.size = (self.width - dp(78), dp(.7))
        h = dp(26) * (.4 + .6 * self.secim)
        self._sol.pos = (self.x + dp(2), self.center_y - h / 2); self._sol.size = (dp(3), h)
        r = dp(7) * (.3 + .7 * self.secim)
        self._nk.pos = (self.nokta.center_x - r / 2, self.center_y - r / 2); self._nk.size = (r, r)

    def tik(self):
        if self.eylem: self.eylem()


class AyarSatiri(Dokunmatik, BoxLayout):
    ikon = StringProperty('ayar')
    baslik = StringProperty('')
    alt = StringProperty('')
    ikon_renk = ObjectProperty(None, allownone=True)
    eylem = ObjectProperty(None, allownone=True)

    def __init__(self, sag=None, **kw):
        super().__init__(**kw)
        self.ids.sag.add_widget(sag if sag is not None else
                                Label(font_name='mdi', text=I['sag'], font_size='22sp', color=hx(TEMA['gumus_soluk'])))

    def on_touch_down(self, t):
        # sağdaki anahtar kendi dokunuşunu alsın
        if self.ids.sag.collide_point(*t.pos) and self.ids.sag.children and isinstance(self.ids.sag.children[0], Anahtar):
            return self.ids.sag.children[0].on_touch_down(t)
        return super().on_touch_down(t)

    def tik(self):
        if self.eylem: self.eylem()


class Sekme(ButtonBehavior, BoxLayout):
    ikon = StringProperty('')
    yazi = StringProperty('')
    aktif = BooleanProperty(False)
    aktif_oran = NumericProperty(0)
    ekran = StringProperty('')
    renk = StringProperty('#C9CDD4')

    def on_aktif(self, *_):
        Animation(aktif_oran=1 if self.aktif else 0, d=.2).start(self)


class DevamSatiri(ButtonBehavior, Label):
    pass


class Cip(ButtonBehavior, FloatLayout):
    ikon = StringProperty('')
    yazi = StringProperty('')
    aktif = BooleanProperty(False)
    kaynak = StringProperty('')


def soz_sar(t, en, boyut, font=None, olcer=None):
    """Kelimeleri bölmeden açgözlü sarma; 'olcer(metin) -> genişlik'. Satırlar '\\n' ile birleşir."""
    if olcer is None:
        from kivy.core.text import Label as _CL
        cl = _CL(font_size=boyut, font_name=font or 'Roboto', bold=True)
        olcer = lambda m: cl.get_extents(m)[0]
    if en <= 0 or olcer(t) <= en: return t
    satirlar, cur = [], ''
    for k in t.split():
        aday = (cur + ' ' + k) if cur else k
        if cur and olcer(aday) > en:
            satirlar.append(cur); cur = k
        else:
            cur = aday
    if cur: satirlar.append(cur)
    return '\n'.join(satirlar)


class SozGosterge(ButtonBehavior, BoxLayout):
    """Kaydırırken ortadaki satır: ▶ + zaman (soluk altın). Dokununca o satıra sarar."""
    zaman = StringProperty('0:00')

    def on_release(self):
        app = App.get_running_app()
        if getattr(app, '_soz_odak', None) is not None: app.soz_satira_git(app._soz_odak)


class SozAlani(ButtonBehavior, FloatLayout):
    """Söz alanı: dikey sürükleme sözleri kaydırır (otomatik takip 3 sn durur), satıra dokunmak oraya sarar."""
    kirpar = True   # sözler başlığın altına taşmaz: alan dışı kırpılır (scissor)

    def __init__(self, **kw):
        super().__init__(**kw)
        from kivy.graphics import ScissorPush, ScissorPop
        with self.canvas.before:
            self._sc = ScissorPush(x=0, y=0, width=1, height=1)
        with self.canvas.after:
            ScissorPop()
        self.bind(pos=self._kirp, size=self._kirp, parent=self._ata_bagla)

    def _ata_bagla(self, *_):
        """Ekran (Screen = RelativeLayout) kayarken pencere koordinatları değişir: atalarını izle."""
        w = self.parent
        while w is not None and w is not w.parent:
            w.fbind('pos', self._kirp); w = w.parent
        self._kirp()

    def _kirp(self, *_):
        x, y = self.to_window(self.x, self.y)
        self._sc.x, self._sc.y = int(x), int(y)
        self._sc.width, self._sc.height = int(self.width), int(self.height)

    TUT_SN = .3   # basılı tutma eşiği: sözlerde basılı tut = duraklat + kaydırarak satır seç

    def on_touch_down(self, t):
        if self.collide_point(*t.pos):
            t.ud['soz_son_y'] = t.y; t.ud['soz_kay'] = False
            app = App.get_running_app()
            if app.soz_kaydirilabilir() and app._soz_zamanli:
                ev = Clock.schedule_once(lambda dt: self._tut(t), self.TUT_SN); t.ud['soz_tut_ev'] = ev
        return super().on_touch_down(t)

    def _tut(self, t):
        if not t.ud.get('soz_tutuldu'):
            t.ud['soz_tutuldu'] = True; App.get_running_app().soz_tut_bas()

    def on_touch_move(self, t):
        app = App.get_running_app()
        if 'soz_son_y' in t.ud and app.soz_kaydirilabilir():
            if t.ud['soz_kay'] or (abs(t.y - t.oy) > dp(12) and abs(t.y - t.oy) > abs(t.x - t.ox)):
                if not t.ud['soz_kay']:
                    t.ud['soz_son_y'] = t.y
                    if t.ud.get('soz_tut_ev'): self._tut(t)   # sürükleme = tutma: duraklat
                t.ud['soz_kay'] = True; t.ud['kaydirma_yok'] = True
                app.soz_kaydir(t.y - t.ud['soz_son_y']); t.ud['soz_son_y'] = t.y
                return True
        return super().on_touch_move(t)

    def on_touch_up(self, t):
        app = App.get_running_app()
        ev = t.ud.pop('soz_tut_ev', None)
        if ev: ev.cancel()
        if t.ud.get('soz_tutuldu'):
            if t.grab_current is self: t.ungrab(self)
            self.state = 'normal'; app.soz_tut_birak(); return True
        if t.ud.get('soz_kay'):
            if t.grab_current is self: t.ungrab(self)
            self.state = 'normal'; app.soz_kaydir_bitti(); return True
        if t.grab_current is self and (abs(t.x - t.ox) > dp(14) or abs(t.y - t.oy) > dp(14)):
            t.ungrab(self); self.state = 'normal'; self.last_touch = t
            return True
        if t.grab_current is self and app.soz_kaydirilabilir():
            j = app.soz_satir_bul(*t.pos)
            if j is not None:
                t.ungrab(self); self.state = 'normal'; app.soz_satira_git(j); return True
        return super().on_touch_up(t)


class Mini(ButtonBehavior, BoxLayout):
    def on_release(self):
        App.get_running_app().ekrana('oynatici')


class Kayan(ButtonBehavior, StencilView):
    """Çerçevesiz, ortalanmış başlık; sığmazsa yavaşça kayar (marquee)."""
    metin = StringProperty('')
    font_size = StringProperty('22sp')
    renk = ListProperty([1, 1, 1, 1])

    def __init__(self, **kw):
        super().__init__(**kw)
        self.lbl = Label(size_hint=(None, None))
        self.add_widget(self.lbl)
        self.bind(metin=self._yenile, size=self._yenile, pos=self._yenile, renk=self._yenile)

    def _yenile(self, *_):
        Animation.cancel_all(self.lbl)
        l = self.lbl
        l.text = self.metin; l.font_size = self.font_size; l.color = self.renk
        l.texture_update(); l.size = l.texture_size
        l.y = self.center_y - l.height / 2
        if l.width <= self.width:
            l.center_x = self.center_x; return
        bas = self.x + dp(4); son = self.right - l.width - dp(4)
        l.x = bas
        an = (Animation(x=bas, d=2) + Animation(x=son, d=(l.width - self.width) / dp(28)) +
              Animation(x=son, d=2) + Animation(x=bas, d=(l.width - self.width) / dp(28)))
        an.repeat = True; an.start(l)


class ButtonLabel(ButtonBehavior, Label):
    pass


class HizCip(ButtonBehavior, Label):
    """Çerçevesiz hap: seçiliyse yumuşak dolgu."""
    metin = StringProperty('')
    secili = BooleanProperty(False)


class Ipuclari(ModalView):
    """İlk açılış: tek seferlik yumuşak hareket ipuçları. Dokun = sonraki, son ipucunda kapanır."""
    adim = NumericProperty(0)
    kay = NumericProperty(0)   # tutamak animasyonu 0..1
    # 1.4.0: güncel arayüz; gruplu, sayfalı (her kart: başlık + [(ikon, kısa metin)])
    IPUCLARI = [
        (t('OYNATICI'), [('ara', t('Büyüteç · sözlerin yerinde arama')), ('parilti', t('Parıltı simgesi · Senin için'))]),
        (t('SÖZLER'), [('soz', t('Satıra dokun · o satıra atla')),
                    ('tutamac', t('Basılı tut, sürükle · bırakınca o satırdan sürer'))]),
        (t('KUYRUK'), [('menu', t('Üç nokta › Kuyruk')), ('tutamac', t('Sürükle-bırak · sırala')), ('yana', t('Satırı kaydır · çıkar'))]),
        (t('ÖNERİLER'), [('gizle', t('Üç nokta › Bunu önerme')), ('karistir', t('Akıllı karışık'))]),
        (t('AYARLAR'), [('dengele', t('Ses dengesi')), ('hiz', t('Çalma hızı')), ('uyku', t('Uyku zamanlayıcı'))]),
        (t('GEZİNME'), [('yana', t('Sola/sağa kaydır · sekmeler')), ('mikrofon', t('Aramada sanatçıya dokun · sayfası'))]),
        (t('GÖRÜNÜM'), [('palet', t('Tema anında değişir · yeniden açmadan'))]),
    ]

    def __init__(self, **kw):
        super().__init__(background='', background_color=(0, 0, 0, 0), overlay_color=(0, 0, 0, .86),
                         auto_dismiss=False, size_hint=(1, 1), **kw)
        self.bind(adim=self._ciz); Clock.schedule_once(self._ciz, 0)
        App.get_running_app().bind(tk=self._ciz)   # 1.5.10: tema değişince ipucu renkleri de güncellenir

    def _ciz(self, *_):
        m = self.ids.get('maddeler'); nk = self.ids.get('noktalar')
        if m is None: return
        m.clear_widgets(); nk.clear_widgets()
        for ik, yazi in self.IPUCLARI[self.adim][1]:
            r = BoxLayout(size_hint_y=None, height=dp(64), spacing=dp(14), padding=(dp(6), dp(10)))
            r.add_widget(Label(font_name='mdi', text=I.get(ik, ''), font_size='24sp', size_hint_x=None, width=dp(32),
                               color=hx(App.get_running_app().tk['gumus'])))
            l = Label(text=yazi, font_size='15sp', color=hx(App.get_running_app().tk['baslik']), halign='left', valign='middle')
            l.bind(size=lambda w, s: setattr(w, 'text_size', s)); r.add_widget(l)
            m.add_widget(r)
        for i in range(len(self.IPUCLARI)):
            w = Widget(size_hint_x=None, width=dp(18 if i == self.adim else 6))
            with w.canvas:
                Color(*hx(App.get_running_app().tk['gumus'], 1 if i == self.adim else .3))
                rr = RoundedRectangle(radius=[dp(3)])
            w.bind(pos=lambda w, p, rr=rr: setattr(rr, 'pos', p), size=lambda w, s, rr=rr: setattr(rr, 'size', (s[0], dp(6))))
            nk.add_widget(w)

    def on_dismiss(self):
        Animation.cancel_all(self)
        App.get_running_app().unbind(tk=self._ciz)

    def on_touch_down(self, t):
        if self.adim >= len(self.IPUCLARI) - 1: self.dismiss()
        else: self.adim += 1
        return True


class SiraSatiri(BoxLayout):
    """Kuyruk satırı (dolgusuz, ince çizgi): dokun=çal, yatay kaydır=çıkar, uzun bas=eylemler, ≡ tutamak=sürükle."""
    def __init__(self, s, qi, cal=False, **kw):
        super().__init__(size_hint_y=None, height=dp(64), padding=(dp(14), dp(8), dp(4), dp(8)), spacing=dp(12), **kw)
        self.s, self.qi, self.calan, self.surukleniyor = s, qi, cal, False
        sn, pr = core.baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
        with self.canvas.before:
            self._bc = Color(1, 1, 1, .045 if cal else 0); self._bg = RoundedRectangle(radius=[dp(12)])
            self._kc = Color(*hx(TEMA['sure'], 0)); self._kn = Line(width=dp(.9))
        with self.canvas.after:
            Color(*hx('#9A9AA0', .18)); self._cz = Rectangle()
        self.bind(pos=self._ciz, size=self._ciz)
        self.add_widget(Label(font_name='mdi', text=I['liste_cal' if cal else 'nota'], font_size='18sp', size_hint_x=None,
                              width=dp(22), color=hx(TEMA['vurgu_altin'] if cal else TEMA['gumus'], 1 if cal else .7)))
        kol = BoxLayout(orientation='vertical', spacing=dp(1))
        if s.get('oto') and not cal: sn = (sn + t(' · öneri')) if sn else t('öneri')
        for t, c, fs in ((pr or s.get('baslik', ''), TEMA['calan_baslik'] if cal else TEMA['baslik'], '15sp'), (sn, TEMA['sanatci'], '12sp')):
            l = Label(text=t, color=hx(c), font_size=fs, halign='left', valign='middle', shorten=True)
            l.bind(size=lambda w, *a: setattr(w, 'text_size', w.size)); kol.add_widget(l)
        self.add_widget(kol)
        self.tutamac = Label(font_name='mdi', text='' if cal else I['tutamac'], font_size='22sp', size_hint_x=None,
                             width=dp(48), color=hx(TEMA['gumus'], .55))
        self.add_widget(self.tutamac)
        self.kaydir_x = 0

    def _ciz(self, *_):
        x = self.x + self.kaydir_x
        self._bg.pos = (x + dp(4), self.y + dp(2)); self._bg.size = (self.width - dp(8), self.height - dp(4))
        self._kn.rounded_rectangle = (x + dp(4), self.y + dp(2), self.width - dp(8), self.height - dp(4), dp(12))
        self._cz.pos = (self.x + dp(48), self.y); self._cz.size = (self.width - dp(64), dp(.7))

    def kaldir_yap(self, v):
        self.surukleniyor = v
        self._bc.a = .07 if v else (.045 if self.calan else 0)
        self._kc.rgba = hx(TEMA['sure'], .6 if v else 0)

    def tutamakta(self, x, y):
        return not self.calan and self.tutamac.collide_point(x, y)


class SiraGorunumu(BoxLayout):
    """Kaydırılabilir kuyruk: ≡'dan sürükleyerek sırala; bırakınca kuyruk kalıcı güncellenir."""
    def __init__(self, app, **kw):
        from kivy.uix.scrollview import ScrollView
        super().__init__(orientation='vertical', **kw)
        self.app = app
        self.sv = ScrollView(do_scroll_x=False, bar_width=dp(2), bar_color=hx(TEMA['gumus'], .3))
        self.icerik = BoxLayout(orientation='vertical', size_hint_y=None)
        self.icerik.bind(minimum_height=self.icerik.setter('height'))
        self.sv.add_widget(self.icerik); self.add_widget(self.sv)
        self.sv.on_touch_down = self._sv_down
        self._surukle = None
        self.yenile()

    def satirlar(self):
        return [w for w in reversed(self.icerik.children) if isinstance(w, SiraSatiri)]

    def yenile(self):
        if self._surukle: return
        k = self.app.denetci.kuyruk
        self.icerik.clear_widgets()
        if k.mevcut is not None:
            self.icerik.add_widget(SiraSatiri(k.mevcut, k.indeks, cal=True))
        sira = self.app.denetci.kullanici_sirasi()   # 1.4.6: öneriler burada görünmez
        if sira:
            self.icerik.add_widget(baslik_lbl(t('Sıradaki'), '12sp', 'gumus_soluk', dp(26)))
        for qi, s in sira: self.icerik.add_widget(SiraSatiri(s, qi))
        if not self.app.denetci.liste_modu():
            l = baslik_lbl(t('Kuyruk boş — öneriler çalıyor') if not sira else t('Kuyruk bitince öneriler kaldığı yerden sürer'),
                           '11sp', 'gumus_soluk', dp(30)); l.halign = 'center'
            self.icerik.add_widget(l)

    # ---- dokunuş: tutamakta ise ScrollView'u atla, doğrudan sürükle ----
    def _sv_down(self, t):
        from kivy.uix.scrollview import ScrollView
        if not self.sv.collide_point(*t.pos): return False
        lx, ly = self.sv.to_local(*t.pos)
        for r in self.satirlar():
            if r.collide_point(lx, ly):
                if r.tutamakta(lx, ly):
                    self.surukle_basla(r, ly); t.grab(self); t.ud['sira'] = 'surukle'; return True
                t.ud['sira'] = ('satir', r, lx, ly, time.time())
                Clock.schedule_once(lambda dt, t=t, r=r: self._uzun(t, r), .5)
        return ScrollView.on_touch_down(self.sv, t)

    def _uzun(self, t, r):
        u = t.ud.get('sira')
        if isinstance(u, tuple) and u[1] is r and t.time_end < 0 and abs(t.oy - t.y) < dp(10) * 0 + 99999:
            if abs(self.sv.to_local(*t.pos)[1] - u[3]) < dp(10):
                t.ud['sira'] = 'uzun'; self.app.sira_eylem(r.qi)

    def on_touch_move(self, t):
        if t.grab_current is self and self._surukle:
            self.surukle_tasi(self.sv.to_local(*t.pos)[1]); return True
        u = t.ud.get('sira')
        if isinstance(u, tuple):
            lx, ly = self.sv.to_local(*t.pos); dx = lx - u[2]
            if abs(dx) > dp(14) and abs(dx) > abs(ly - u[3]) * 2 and not u[1].calan:
                u[1].kaydir_x = dx; u[1]._ciz(); u[1].opacity = max(.25, 1 - abs(dx) / (self.width or 1))
        return super().on_touch_move(t)

    def on_touch_up(self, t):
        if t.grab_current is self:
            t.ungrab(self); self.surukle_bitir(); return True
        u = t.ud.get('sira')
        if isinstance(u, tuple):
            lx, ly = self.sv.to_local(*t.pos); dx, dy = lx - u[2], ly - u[3]; r = u[1]
            if abs(dx) > dp(80) and abs(dy) < abs(dx) / 2 and not r.calan:
                t.ud['sira'] = None; self.app.denetci.kuyruktan_kaldir(r.qi); return True
            r.kaydir_x = 0; r._ciz(); r.opacity = 1
            if abs(dx) < dp(12) and abs(dy) < dp(12) and not r.calan:
                t.ud['sira'] = None; self.app.denetci.kuyruk_git(r.qi); return True
        return super().on_touch_up(t)

    # ---- sürükle-bırak çekirdeği (testlerden de çağrılır) ----
    def surukle_basla(self, r, y):
        self._surukle = {'r': r, 'qi': r.qi, 'dy': y - r.y}
        self.sv.do_scroll_y = False; r.kaldir_yap(True)

    def surukle_tasi(self, y):
        d = self._surukle
        if not d: return
        rows = [w for w in self.satirlar() if not w.calan]
        r = d['r']
        diger = [w for w in rows if w is not r]
        # parmağın altındaki hedef sıra (yukarıdan aşağı)
        j = sum(1 for w in diger if w.center_y > y)
        cocuk = list(reversed(self.icerik.children))
        ilk = cocuk.index(rows[0]) if rows else 0
        hedef = ilk + j
        if cocuk.index(r) != hedef:
            self.icerik.remove_widget(r)
            self.icerik.add_widget(r, index=len(self.icerik.children) - hedef)
            self.icerik.do_layout()
        d['j'] = j

    def surukle_bitir(self):
        d, self._surukle = self._surukle, None
        self.sv.do_scroll_y = True
        if not d: return
        d['r'].kaldir_yap(False)
        rows = [w for w in self.satirlar() if not w.calan]
        if rows:
            qis = sorted(w.qi for w in rows)   # 1.4.6: görünen satırların gerçek indeksleri
            yeni = qis[rows.index(d['r'])]
            if yeni != d['qi']: self.app.denetci.kuyruk_tasi(d['qi'], yeni)
        self.yenile()


class Sayfa(ModalView):
    """Çerçevesiz obsidyen sayfa (Kivy Popup yerine). konum: 'alt' ya da 'ust'.
    Dışına dokununca ya da kaydırınca (alt: aşağı, üst: yukarı) kapanır."""

    def __init__(self, konum='alt', yukseklik=None, tam=False, **kw):
        super().__init__(background='', background_color=(0, 0, 0, 0), overlay_color=(0, 0, 0, .55),
                         auto_dismiss=True, size_hint=(1, 1), **kw)
        self._anim_duration = .12
        self.konum = konum
        self._animde = False
        self.kap = FloatLayout()
        self.panel = BoxLayout(orientation='vertical', size_hint=(None, None),
                               height=yukseklik or dp(300), padding=(dp(12), dp(8), dp(12), dp(14)), spacing=dp(6))
        with self.panel.canvas.before:
            Color(*hx(TEMA['sayfa']))
            self._rr = RoundedRectangle(radius=[0 if tam else dp(TEMA['sayfa_yaricap'])] * 4)
        self.tam = tam   # tam ekran: köşesiz, tüm ekranı kaplar (müzik sürer)
        if tam:
            self.overlay_color = (0, 0, 0, 0)
            Window.bind(height=lambda w, h: setattr(self.panel, 'height', h))
        self.panel.bind(pos=self._ciz, size=self._ciz)
        self.tutamak = Widget(size_hint_y=None, height=dp(16))
        with self.tutamak.canvas:
            Color(*hx(TEMA['gumus'], .45)); self._tut = RoundedRectangle(radius=[dp(2)])
        self.tutamak.bind(pos=self._tc, size=self._tc)
        if konum == 'alt' and not tam: self.panel.add_widget(self.tutamak)
        self.kap.add_widget(self.panel)
        self.add_widget(self.kap)
        self.kap.bind(size=self._yerles, pos=self._yerles)
        self.panel.bind(height=self._yerles)

    def _tc(self, *_):
        t = self.tutamak; self._tut.pos = (t.center_x - dp(18), t.center_y - dp(2)); self._tut.size = (dp(36), dp(4))

    def _ciz(self, *_):
        p = self.panel
        if self.konum == 'alt':   # alt köşeler ekran dışına taşar: yalnızca üst köşeler yuvarlak görünür
            self._rr.pos = p.pos; self._rr.size = (p.width, p.height + dp(30))
        else:
            self._rr.pos = (p.x, p.y); self._rr.size = (p.width, p.height + dp(30))

    def _hedef_y(self):
        return self.kap.y if self.konum == 'alt' else self.kap.top - self.panel.height

    def _yerles(self, *_):
        self.panel.x = self.kap.x; self.panel.width = self.kap.width
        if self._animde:   # açılış/kapanış sürerken panel animasyonun konumunda kalır
            if getattr(self, '_bekliyor', False): self.panel.y = self._baslangic_y()
            return
        self.panel.y = self._hedef_y()

    def _baslangic_y(self):
        return (self._hedef_y() - self.panel.height) if self.konum == 'alt' else self.kap.top

    _son_acilis = [0.0]

    def open(self, *a, **kw):
        """Tek, yumuşak açılış: panel ilk karede ekran dışında başlar (önce hedefte görünüp
        sonra yeniden kayması 'iki kez açılıyor' gibi görünüyordu); çift dokunuş ikinci sayfayı açmaz."""
        simdi = time.monotonic()
        if simdi - Sayfa._son_acilis[0] < .45 and any(isinstance(w, Sayfa) for w in Window.children):
            return
        Sayfa._son_acilis[0] = simdi
        self._animde = True; self._bekliyor = True
        self.panel.y = -10 * max(Window.height, 1)
        return super().open(*a, **kw)

    def on_open(self):
        self._bekliyor = False
        self._yerles()
        hedef = self._hedef_y()
        self.panel.y = self._baslangic_y()
        self._animde = True
        a = Animation(y=hedef, d=SURE['ac'], t=EGRI['ac'])
        a.bind(on_complete=lambda *_: setattr(self, '_animde', False))
        a.start(self.panel)

    def kapat(self, *_):
        if getattr(self, '_kapaniyor', False): return
        self._kapaniyor = True
        hedef = (self.kap.y - self.panel.height) if self.konum == 'alt' else self.kap.top
        self._animde = True
        Animation.cancel_all(self.panel)
        a = Animation(y=hedef, d=SURE['kapa'], t=EGRI['kapa'])
        y0 = self.panel.y; yol = max(abs(y0 - hedef), 1)
        o0 = 1 - abs(y0 - hedef) / max(self.panel.height, 1) if self.konum == 'alt' else 0
        a.bind(on_progress=lambda *_: self._ortu(o0 + (1 - o0) * (1 - abs(self.panel.y - hedef) / yol)))
        a.bind(on_complete=lambda *_: self.dismiss())
        a.start(self.panel)

    # ---- 1.4.0: tutamaktan sürükleyerek kapatma (yalnızca tutamak/başlık şeridinden) ----
    TUTAMAK_ALAN = 48     # dp: panelin üst şeridi (tutamak + başlık) — sürükleme yalnızca buradan başlar
    ESIK = .25            # bırakınca panel yüksekliğinin %25'inden fazla indiyse kapanır
    SAVURMA = 1000        # dp/sn: aşağı hızlı savurma kapatır
    KAYMA = 6             # dp: dokunuş eğimi; altında dokunuş çocuklara (düğmelere) aittir

    def suruklenebilir(self):
        return self.konum == 'alt' and not self.tam

    def tutamak_bolgesi(self, x, y):
        """Dokunuş tutamak/başlık şeridinde mi? Kaydırılabilir içerik (ScrollView/RecycleView) ASLA sayılmaz."""
        from kivy.uix.scrollview import ScrollView
        p = self.panel
        if not self.suruklenebilir() or not p.collide_point(x, y) or y < p.top - dp(self.TUTAMAK_ALAN): return False
        for w in p.walk(restrict=True):
            if isinstance(w, ScrollView) and w.collide_point(*w.to_parent(*w.to_widget(x, y))):
                return False
        return True

    def _tam_ortu(self):
        return getattr(self, '_ortu_a', None) or self.overlay_color[3]

    def _ortu(self, oran):
        """Örtü (scrim) panelin inişiyle orantılı solar: oran 0 = tam açık, 1 = kapalı."""
        if self.tam: return
        a = self._tam_ortu(); self._ortu_a = a
        c = list(self.overlay_color); c[3] = a * max(0., min(1., 1 - oran)); self.overlay_color = c

    def surukle_basla(self, y, zaman=None):
        Animation.cancel_all(self.panel); self._animde = True
        zaman = zaman if zaman is not None else time.monotonic()
        self._sur = {'y0': y, 't0': zaman, 'p0': self._hedef_y(), 'iz': [(zaman, y)], 'aktif': False}

    def surukle_tasi(self, y, zaman=None):
        d = getattr(self, '_sur', None)
        if not d: return
        zaman = zaman if zaman is not None else time.monotonic()
        dy = d['y0'] - y
        if not d['aktif'] and abs(dy) < dp(self.KAYMA): return
        d['aktif'] = True
        self.panel.y = d['p0'] - max(0., dy)          # parmağı 1:1 izler; yukarı çekme açık konumda durur
        d['iz'] = (d['iz'] + [(zaman, y)])[-6:]
        self._ortu(max(0., dy) / max(self.panel.height, 1))

    def _hiz(self):
        """1.4.2: kare hızından bağımsız savurma hızı (dp/sn, aşağı = pozitif).
        Düşük FPS'te örnekler seyrek/toplu gelir: sabit 100 ms penceresi tek örnek bırakıp 0 veriyordu.
        Gerçek zaman damgalı son örneklerden (>=10 ms aralık) hız + tüm sürüklemenin ortalaması; büyüğü alınır."""
        d = self._sur; iz = d['iz']
        if len(iz) < 2: return 0.
        t1, y1 = iz[-1]
        ref = None
        for t, yy in iz[:-1]:                       # pencere içindeki en eski geçerli örnek
            if .01 <= t1 - t <= .15: ref = (t, yy); break
        if ref is None:                             # pencere boş: son örnekten önceki ayrık örnek
            for t, yy in reversed(iz[:-1]):
                if t1 - t >= .01: ref = (t, yy); break
        v = (ref[1] - y1) / (t1 - ref[0]) if ref else 0.
        ts, ys = d.get('t0', iz[0][0]), d['y0']     # yedek: toplam mesafe / toplam süre
        ort = (ys - y1) / max(t1 - ts, .01)
        return max(v, ort) / dp(1)

    def surukle_birak(self, y, zaman=None):
        d, self._sur = getattr(self, '_sur', None), None
        if not d: return None
        if not d['aktif']:
            self._animde = False; return None
        zaman = zaman if zaman is not None else time.monotonic()
        if zaman >= d['iz'][-1][0]: d['iz'] = (d['iz'] + [(zaman, y)])[-6:]
        self._sur = d; v = self._hiz(); self._sur = None
        inen = d['p0'] - self.panel.y
        if inen > self.panel.height * self.ESIK or (v > self.SAVURMA and inen > dp(12)):
            self.kapat(); return 'kapat'
        a = Animation(y=d['p0'], d=SURE['geri_yay'], t=EGRI['standart'])
        a.bind(on_progress=lambda *_: self._ortu((d['p0'] - self.panel.y) / max(self.panel.height, 1)))
        def bitti(*_):
            self._animde = False; self._ortu(0)
        a.bind(on_complete=bitti); a.start(self.panel)
        return 'geri'

    def on_touch_down(self, t):
        if not self.panel.collide_point(*t.pos):
            t.ud['sayfa_dis'] = self
            return True
        t.ud['sayfa_ic'] = (t.x, t.y)
        if self.tutamak_bolgesi(t.x, t.y) and not getattr(self, '_kapaniyor', False):
            t.grab(self); t.ud['sayfa_tut'] = self; self.surukle_basla(t.y, getattr(t, 'time_start', None) or None)
        super().on_touch_down(t)
        return True

    def on_touch_move(self, t):
        if t.ud.get('sayfa_tut') is self and t.grab_current is self:
            self.surukle_tasi(t.y, getattr(t, 'time_update', None) or None)
            if self._sur and self._sur['aktif']: return True   # şerit sürüklenirken başlık düğmeleri tetiklenmez
        if t.grab_current is self: return True
        return super().on_touch_move(t)

    def on_touch_up(self, t):
        if t.ud.get('sayfa_dis') is self:
            if not self.panel.collide_point(*t.pos): self.kapat()
            return True
        if t.ud.get('sayfa_tut') is self:
            if t.grab_current is self:
                t.ungrab(self)
                if self.surukle_birak(t.y, getattr(t, 'time_update', None) or None) is not None:
                    t.ud['sayfa_tut'] = None; return True
            else:
                return True
            t.ud['sayfa_tut'] = None
        # İçerikten (kaydırılabilir alan) sürükleme sayfayı ASLA taşımaz/kapatmaz.
        super().on_touch_up(t)
        return True


def baslik_lbl(metin, boyut='17sp', renk='beyaz', h=None):
    l = Label(text=metin, font_size=boyut, color=hx(TEMA[renk]), size_hint_y=None, height=h or dp(38),
              halign='left', valign='middle', shorten=True, padding=(dp(6), 0))
    l.bind(width=lambda w, v: setattr(w, 'text_size', (v, None)))
    return l


class AramaKutusu(BoxLayout):
    panel = ObjectProperty(None, allownone=True)
    cizgi = NumericProperty(0)          # alt çizgi animasyonu: 0 soluk taban, 1 tam açık (odakta)
    hizala = StringProperty('left')
    yazi_boyut = StringProperty('17sp')

    def __init__(self, **kw):
        super().__init__(**kw)
        Clock.schedule_once(lambda dt: self.ids.girdi.bind(focus=self._odak), 0)

    def _odak(self, w, v):
        Animation.cancel_all(self, 'cizgi')
        Animation(cizgi=1 if v else 0, d=.28 if v else .2, t='out_cubic').start(self)

    dinliyor = NumericProperty(0)       # 1.4.3 canlı sesli arama: 0/1
    ses = NumericProperty(0)            # yumuşatılmış ses seviyesi 0..1 (hızlı yükselir, yavaş düşer)
    halka = NumericProperty(-1)         # yayılan halka ilerlemesi 0..1 (-1 yok)
    halka2 = NumericProperty(-1)

    def dinle_bas(self):
        self.dinliyor = 1; self.ses = 0; self.halka = self.halka2 = -1
        self._son_halka = 0; self._hedef = 0
        Clock.unschedule(self._kare); Clock.schedule_interval(self._kare, 1 / 30.)

    def dinle_bitir(self):
        Clock.unschedule(self._kare)
        self.dinliyor = 0; self.ses = 0; self.halka = self.halka2 = -1

    def ses_seviye(self, r):
        self._hedef = r

    def _kare(self, dt):
        r = getattr(self, '_hedef', 0)
        self.ses += (r - self.ses) * (.55 if r > self.ses else .18)
        sim = time.monotonic()
        for ad in ('halka', 'halka2'):
            v = getattr(self, ad)
            if v >= 0: setattr(self, ad, -1 if v + dt / .9 >= 1 else v + dt / .9)
        if self.ses > .35 and sim - self._son_halka > .45:
            self._son_halka = sim
            if self.halka < 0: self.halka = 0
            elif self.halka2 < 0: self.halka2 = 0

    def sag_tik(self):
        g = self.ids.girdi
        if self.dinliyor:
            App.get_running_app().sesli_durdur(); return
        if g.text:
            g.text = ''; g.focus = True
        else:
            App.get_running_app().sesli_ara(self.panel)


class SatirAramaKutusu(BoxLayout):
    pass


class HizliSanatci(ButtonBehavior, BoxLayout):
    baslik = StringProperty('')
    kaynak = StringProperty('hizli')

    def on_release(self):
        App.get_running_app().satir_ara_sanatci(self.baslik)


class SatirAramaKarti(BoxLayout):
    """1.4.0: oynatıcıda yerinde arama sonucu: sözlerin yerini alan opak obsidyen kart (sözlerle asla üst üste binmez)."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.rv = Liste(); self.add_widget(self.rv)

    def on_touch_down(self, t):
        if self.opacity > .05 and self.collide_point(*t.pos):
            super().on_touch_down(t); return True     # alttaki söz alanına dokunuş geçmez
        return False

    def on_touch_move(self, t):
        if self.opacity > .05 and self.collide_point(*t.pos):
            super().on_touch_move(t); return True
        return False

    def on_touch_up(self, t):
        if self.opacity > .05 and self.collide_point(*t.pos):
            super().on_touch_up(t); return True
        return False


class AramaPaneli(BoxLayout):
    """Hızlı arama: öneriler (YouTube suggest + son aramalar + favori/geçmiş eşleşmeleri) ve sonuç kartları.
    Hem 'Ara' sekmesinde hem de oynatıcıda yukarıdan inen sayfada kullanılır."""
    GECIKME = .15   # otomatik tamamlama gecikmesi (sn): yazarken anlık öneri

    def __init__(self, sayfada=False, **kw):
        super().__init__(orientation='vertical', spacing=dp(8), **kw)
        self.sayfada = sayfada
        self.app = App.get_running_app()
        if sayfada:   # tam ekran: arama çizgisi görünür alanın tam ortasında, öneriler altında
            self.ust_bosluk = Widget(size_hint_y=None, height=dp(200))
            self.add_widget(self.ust_bosluk)
        ust = BoxLayout(size_hint_y=None, height=dp(56), padding=(dp(28) if sayfada else dp(14), 0))
        self.kutu = AramaKutusu(panel=self, hizala='center' if sayfada else 'left',
                                yazi_boyut='20sp' if sayfada else '17sp')
        ust.add_widget(self.kutu)
        self.add_widget(ust)
        self.rv = Liste()
        self.add_widget(self.rv)
        self.klavye_bosluk = Widget(size_hint_y=None, height=0)   # liste klavyenin altında kalmasın
        self.add_widget(self.klavye_bosluk)
        self.girdi = self.kutu.ids.girdi
        self.bind(height=self._ortala)
        Window.bind(keyboard_height=self._ortala)
        self.girdi.bind(focus=self._ortala)
        Clock.schedule_once(self._ortala, 0)
        self.girdi.bind(text=self._yazildi, on_text_validate=lambda w: self.ara(w.text))
        self.sonuclar = []; self.sanatci = None; self.sanatci_sayfasi = None; self._sorgu = ""
        self.sonuclar_gosteriliyor = False
        self._nesil = 0
        self._son_metin = ''
        self.eklenen = set()
        self.goster_oneriler('')

    def klavye_yuksekligi(self):
        kh = getattr(Window, 'keyboard_height', 0) or 0
        if kh > Window.height * .7: kh = 0
        if not kh and getattr(self, 'girdi', None) is not None and self.girdi.focus and ab.ANDROID:
            kh = Window.height * .4     # bazı klavyeler yüksekliği geç bildirir
        return kh

    def _ortala(self, *_):
        """Klavye kapalıyken arama çizgisi ortada; açıkken en üstte ve geçmiş klavyenin üstünde görünür."""
        kh = self.klavye_yuksekligi()
        self.klavye_bosluk.height = kh
        if not self.sayfada: return
        if kh or self.girdi.focus:
            hedef = dp(12)
        else:
            hedef = max(dp(24), self.height / 2 - dp(28))
        Animation.cancel_all(self.ust_bosluk)
        Animation(height=hedef, d=.18, t='out_cubic').start(self.ust_bosluk)

    # --- öneriler
    def _yazildi(self, w, metin):
        if metin == self._son_metin: return
        self._son_metin = metin
        Clock.unschedule(self._oneri_cek)
        self._nesil += 1
        self.goster_oneriler(metin)       # yerel eşleşmeler anında
        if metin.strip():
            Clock.schedule_once(self._oneri_cek, self.GECIKME)

    def _oneri_cek(self, *_):
        q = self.girdi.text.strip()
        if not q: return
        self._nesil += 1; n = self._nesil

        def is_():
            uzak = core.oneriler(q)
            self._oneri_geldi(n, q, uzak)
        threading.Thread(target=is_, daemon=True).start()

    @mainthread
    def _oneri_geldi(self, n, q, uzak):
        if n != self._nesil or self.girdi.text.strip() != q or self.sonuclar_gosteriliyor: return
        self.goster_oneriler(q, uzak)

    def goster_oneriler(self, q, uzak=()):
        self.sonuclar_gosteriliyor = False
        ql = q.strip().lower()
        veri, gorulen = [], set()

        def ekle(metin, ikon, tur, v=None, ok=True, basa=False, sil=False):
            anah = core.arama_anahtar(metin) if tur == 'ara' else ('s', metin.lower())
            if anah in gorulen or not metin: return
            gorulen.add(anah)
            d = {'viewclass': 'Oneri', 'metin': metin, 'ikon': ikon, 'tur': tur, 'veri': v,
                 'ok': ok, 'panel': self, 'height': dp(50), 'silinir': sil, 'kart': '', 'ayrac': False}
            veri.insert(0, d) if basa else veri.append(d)
        son = self.app.depo.son_aramalar()
        if not ql:
            # Tertipli geçmiş: son aramalar; × / sola kaydır = kaldır, çöp = tümü
            # 1.5.8: her bölüm kendi cam kartında (başlık=ust, satırlar=orta, alt pay=alt), kartlar arası boşluk
            def bolum(baslik, tur, ekle_f, ayrac):
                bas = len(veri)
                veri.append({'viewclass': 'BolumBaslik', 'metin': baslik, 'tur': tur,
                             'panel': self, 'height': dp(34), 'kart': 'ust'})
                ekle_f()
                sat = [d for d in veri[bas + 1:] if d.get('viewclass') == 'Oneri']
                for j, d in enumerate(sat):
                    d['kart'] = 'orta'; d['ayrac'] = ayrac and j < len(sat) - 1
                veri.append({'viewclass': 'Bosluk', 'height': dp(10), 'kart': 'alt'})
            if son:
                veri.append({'viewclass': 'Bosluk', 'height': dp(6), 'kart': ''})
                bolum(t('Son aramalar'), 'ara', lambda: [ekle(x, 'gecmis', 'ara', sil=True) for x in son], True)
            # 1.5.16: 'Son çalınanlar' bölümü kaldırıldı (yalnız Son aramalar kalır; geçmiş/favori verisi silinmedi)
        else:
            n = 0
            for x in son:
                if ql in core.arama_anahtar(x):
                    ekle(x, 'gecmis', 'ara'); n += 1
                if n >= 3: break
        if ql:
            ekle(q.strip(), 'ara', 'ara', basa=True)
            # yerel sanatçılar: önekle eşleşen önce ('emin' -> 'Eminem')
            for ad in core.oneri_birlestir(ql, self.app.depo.sanatci_adlari(), []):
                ekle(ad, 'sanatci', 'ara')
            for u in uzak:
                ekle(u, 'ara', 'ara')
            n = 0
            for kaynak, ikon in (('favoriler', 'kalp_bos'), ('gecmis', 'nota')):
                for s in self.app.depo.oku(kaynak, []):
                    if ql in (s.get('baslik', '') + ' ' + s.get('kanal', '')).lower():
                        ekle(core.temiz_baslik(s.get('baslik', '')) or s.get('baslik', ''), ikon, 'sarki', s, False)
                        n += 1
                    if n >= 3: break
        if not veri:
            veri.append({'viewclass': 'BilgiSatiri', 'ikon': 'ara', 'height': dp(150),
                         'metin': t('Şarkı ya da sanatçı yazın.\nSonuca dokunun: hemen çalar\nUzun basın ya da kaydırın: kuyruğa ekler')})
        self.rv.data = veri
        self.rv.scroll_y = 1

    def oneri_sil(self, w):
        if w.tur == 'ara': self.app.depo.arama_sil(w.metin)
        elif w.veri: self.app.depo.ara_gizle(w.veri.get('url'))
        self.goster_oneriler(self.girdi.text)
        self.app.esitle_arama_panelleri(self)

    def bolum_temizle(self, tur):
        if tur == 'ara': self.app.depo.aramalari_temizle()
        else:
            self.app.depo.ara_gizle(*[d['veri'].get('url') for d in self.rv.data
                                      if d.get('tur') == 'sarki' and d.get('veri')])
        self.goster_oneriler(self.girdi.text)
        self.app.esitle_arama_panelleri(self)

    def oneri_sec(self, w):
        if w.tur == 'sarki' and w.veri:
            self.app.denetci.simdi_cal(dict(w.veri)); self._bitti(); return
        self._son_metin = w.metin
        self.girdi.text = w.metin
        self.ara(w.metin)

    # --- arama
    def ara(self, sorgu):
        sorgu = (sorgu or '').strip()
        if not sorgu: return
        Clock.unschedule(self._oneri_cek)
        self._nesil += 1; n = self._nesil
        self._sorgu = sorgu; self.sanatci = None; self.sanatci_sayfasi = None
        self.sonuclar_gosteriliyor = True
        self.app.depo.arama_ekle(sorgu)
        self.girdi.focus = False
        self.rv.data = [{'viewclass': 'BilgiSatiri', 'ikon': 'ara', 'metin': t('Aranıyor…'), 'height': dp(120)}]

        def is_():
            try:
                s = core.ara(sorgu, 15); hata = None
            except Exception as e:
                s, hata = [], e
            self._sonuc(n, s, hata)
        threading.Thread(target=is_, daemon=True).start()

    @mainthread
    def _sonuc(self, n, s, hata):
        if n != self._nesil: return
        self.sanatci = None if hata is not None else core.sanatci_tespit(getattr(self, '_sorgu', ''), s)
        # sanatçı aranınca: en üstte sanatçı satırı, hemen altında O sanatçının şarkıları
        s = core.arama_tekillestir(s)
        self.sonuclar = core.sanatci_once(s, self.sanatci) if self.sanatci else s
        self.eklenen = set()
        if hata is not None:
            self.rv.data = [{'viewclass': 'BilgiSatiri', 'ikon': 'bilgi', 'height': dp(140),
                             'metin': t('Bağlantı yok ya da arama yapılamadı.\nİnternetinizi kontrol edip tekrar deneyin.')}]
            return
        if not s:
            self.rv.data = [{'viewclass': 'BilgiSatiri', 'ikon': 'ara', 'metin': t('Sonuç bulunamadı'), 'height': dp(120)}]
            return
        self._ciz()
        b = getattr(self, '_bekleyen_sanatci', None)
        if b:
            self._bekleyen_sanatci = None; self.sanatci_ac(b)
        # 1.4.0: ilk 4 sonucun akış adresi arka planda (düşük öncelik, yeni aramada iptal)
        core.ON_COZ.arama([x.get('url') for x in self.sonuclar if x.get('url') and not x.get('yerel')], 4)

    def _ciz(self):
        kaynak = 'arama_sayfa' if self.sayfada else 'arama'
        ust = []
        sp_ = getattr(self, 'sanatci_sayfasi', None)
        ad = sp_ or getattr(self, 'sanatci', None)
        if sp_:   # 1.4.0: sanatçı sayfası başlığı, aynı avatar
            n = sum(1 for x in self.sonuclar if core.sanatci_mi(x, ad))
            ust.append({'viewclass': 'SanatciBaslik', 'baslik': ad, 'alt': t('{n} şarkı', n=n), 'kaynak': kaynak,
                        'i': -1, 'deger': 'sanatci_baslik:' + ad, 'ikon': 'mikrofon', 'vurgu': True, 'height': dp(150)})
        else:     # 1.4.0: SANATÇILAR avatar satırı, sonra ŞARKILAR
            adlar = core.arama_sanatcilari(self.sonuclar, ad)
            if adlar:
                ust.append({'viewclass': 'BolumBaslik', 'metin': t('SANATÇILAR'), 'tur': '', 'panel': self, 'height': dp(34)})
                ust.append({'viewclass': 'SanatciSirasi', 'sanatcilar': adlar, 'kaynak': kaynak,
                            'deger': 'sanatci:' + adlar[0], 'ikon': 'mikrofon', 'height': dp(104)})
            ust.append({'viewclass': 'BolumBaslik', 'metin': t('ŞARKILAR'), 'tur': '', 'panel': self, 'height': dp(34)})
        self.rv.data = ust + [dict(self.app.kart_verisi(x, kaynak, i),
                                   ikon='liste_tamam' if x['url'] in self.eklenen else 'nota')
                              for i, x in enumerate(self.sonuclar)]

    def sanatci_ac(self, ad):
        """Sanatçı sayfası: çevrimiçi aramadan yalnızca o sanatçının şarkıları + kullanıcının dinledikleri."""
        self._nesil += 1; n = self._nesil
        self.sanatci_sayfasi = ad
        onceki = [x for x in self.sonuclar if core.sanatci_mi(x, ad)]
        self.sonuclar = onceki; self._ciz()

        def is_():
            try: uzak = core.ara(ad, 30)
            except Exception: uzak = []
            self._sanatci_sonuc(n, ad, onceki, uzak)
        threading.Thread(target=is_, daemon=True).start()

    @mainthread
    def _sanatci_sonuc(self, n, ad, onceki, uzak):
        if n != self._nesil: return
        gor, liste = set(), []
        yerel = []
        try: yerel = self.app.depo.sanatci_sarkilari(ad)
        except Exception: pass
        for x in list(onceki) + [x for x in uzak if core.sanatci_mi(x, ad)] + list(yerel):
            u = x.get('url')
            if u and u not in gor: gor.add(u); liste.append(x)
        self.sonuclar = liste; self._ciz()

    def sonuc_tik(self, i):
        if 0 <= i < len(self.sonuclar):
            self.app.denetci.simdi_cal(dict(self.sonuclar[i]))
            self._bitti()

    def sonuc_kuyruga(self, i):
        if 0 <= i < len(self.sonuclar):
            s = self.sonuclar[i]
            self.app.kuyruk_mesaj(self.app.denetci.kuyruga_ekle_mesaj(dict(s)))
            self.eklenen.add(s['url']); self._ciz()

    def _bitti(self):
        if self.sayfada and self.app.arama_sayfasi:
            self.app.arama_sayfasi.kapat()
        else:
            self.app.ekrana('oynatici')


class Kok(BoxLayout):
    """Kök: sekmeler arası yatay kaydırma, oynatıcıda yukarıdan aşağı kaydırma = hızlı arama."""

    ESIK = dp(72)          # en az yatay mesafe
    HIZLI = 0.45           # sn: bu sürede ESIK aşılırsa "fırlatma"; daha yavaşsa ekran genişliğinin %35'i gerekir

    def on_touch_down(self, t):
        t.ud['kok_bas'] = (t.x, t.y, time.time())
        app = App.get_running_app()
        return super().on_touch_down(t)

    def yatay_kaydirma(self, t):
        """(dx) ya da None: tek bir yatay kaydırma hareketi mi (eşik + hız)."""
        bas = t.ud.get('kok_bas')
        if not bas: return None
        dx, dy = t.x - bas[0], t.y - bas[1]
        if abs(dx) < self.ESIK or abs(dy) > abs(dx) / 2: return None
        sure = time.time() - bas[2]
        if sure > self.HIZLI and abs(dx) < self.width * .35: return None
        return dx

    def on_touch_up(self, t):
        r = super().on_touch_up(t)
        bas = t.ud.get('kok_bas')
        if (bas and t.grab_current is None and not t.ud.get('kaydirma_yok') and not t.ud.get('kok_islendi')):
            dx, dy = t.x - bas[0], t.y - bas[1]
            app = App.get_running_app()
            yx = self.yatay_kaydirma(t)
            if yx is not None and yx > 0 and app._sanatci_kart_acik():
                t.ud['kok_islendi'] = True    # 1.5.17: satır dışındaki sağa kaydırma da sanatçı kartından çıkar
                app.sanatci_kart_geri(); return r
            if yx is not None:
                t.ud['kok_islendi'] = True    # hareket başına tek eylem
                # Yatay kaydırma yalnızca ana sekmeleri değiştirir; Listeler'in alt bölümleri
                # (kuyruk, favoriler, geçmiş, indirilenler, listeler) yalnızca çiplere dokunarak değişir.
                app.sekme_kaydir(-1 if yx > 0 else 1)
            # v1.3.9: dikey hareketler (aşağı = hızlı arama, yukarı = Senin için) kaldırıldı;
            # ikisi de oynatıcı başlığındaki simgelerden açılır.
        return r


# ===================== uygulama =====================
class MuzikApp(App):
    title = 'F-Music'
    durum = StringProperty('')
    parca = StringProperty('')
    sanatci = StringProperty('')
    soz_metni = StringProperty('')
    konum = NumericProperty(0)
    sure = NumericProperty(0)
    konum_yazi = StringProperty('0:00')
    sure_yazi = StringProperty('0:00')
    caliyor = BooleanProperty(False)
    calan_var = BooleanProperty(False)
    basladi = BooleanProperty(False)
    yukleniyor = BooleanProperty(False)
    yukle_alfa = NumericProperty(1.)
    GIT_TUT_SN = 4.0      # sarma hedefinde en fazla bu kadar tutulur (arama tamamlanana dek)
    soz_hiza = NumericProperty(0)      # 1.5.11: söz bloğunu alana göre hizalar (aktif satır ortada / düz söz üstten)
    soz_kayma = NumericProperty(0)     # söz satırı değişince kısa kaydırma animasyonu (px)
    soz_saydam = NumericProperty(1.)
    favoride = BooleanProperty(False)
    ara_k = NumericProperty(0)          # 1.4.0 yerinde arama: 0 kapalı .. 1 açık (geçiş)
    ara_acik = BooleanProperty(False)
    tekrar = BooleanProperty(False)
    oneri_k = NumericProperty(0)     # 'Senin için' alt sayfası: 0 kapalı, 1 açık
    hiz = NumericProperty(1.0)
    hiz_yazi = StringProperty('1x')
    soz_font = StringProperty('Roboto')
    # 1.5.14: Android 15+ edge-to-edge (targetSdk≥35) — sistem çubuğu inset'leri (px)
    ust_guvenli = NumericProperty(0)
    alt_guvenli = NumericProperty(0)
    sol_guvenli = NumericProperty(0)
    sag_guvenli = NumericProperty(0)

    def modal_acik(self):
        from kivy.uix.modalview import ModalView
        return any(isinstance(w, ModalView) for w in Window.children)

    def oneri_ac(self):
        """Tam ekran 'Senin için' sayfası: şarkılar alt alta, sanatçısıyla; müzik çalmaya devam eder."""
        if getattr(self, 'oneri_sayfasi', None) is not None: return self.oneri_sayfasi
        calan = self.denetci.calan
        yerel = self.oneri_sarkilari(haric=[calan] if calan else [], n=40)
        on = getattr(self, '_oneri_onbellek', {}).get((calan or {}).get('url'))
        gz = self._onerme_filtre()
        yerel = [x for x in yerel if not gz(x)]
        if calan and on:   # çevrimiçi benzerlik hazır: yalnız o (geçmişten ilgisiz şarkı karışmaz)
            sar = core.oneri_sirala(calan, on, n=core.SENIN_ICIN_ADET, gizli=gz)
            self._oneri_on_coz(sar)
        elif calan:        # beklerken: yalnız aynı sanatçıdan yerel şarkılar
            sn = core.sarki_sanatcisi(calan)
            sar = core.oneri_sirala(calan, [x for x in yerel if core._ayni_sanatci(sn, x)], gizli=gz)
        else:
            sar = yerel[:core.ONERI_HEDEF]
        self._oneri_sarkilar = sar
        sayfa = Sayfa(konum='alt', yukseklik=Window.height, tam=True)
        p = sayfa.panel; p.padding = (dp(12), dp(28), dp(12), 0)
        ust = BoxLayout(size_hint_y=None, height=dp(56), padding=(dp(8), 0, 0, 0))
        bas = Label(text=t('Senin için'), font_size='22sp', bold=True, color=hx(TEMA['beyaz']),
                    halign='left', valign='middle')
        bas.bind(size=lambda w, *_: setattr(w, 'text_size', w.size))
        ust.add_widget(bas)
        kapa = Ikon(ad='asagi', alan=dp(48), boyut='24sp', alfa=.55)
        kapa.bind(on_release=lambda *_: sayfa.kapat())
        ust.add_widget(kapa)
        p.add_widget(ust)
        alt = Label(text=self._oneri_alt(sar, calan, on is None and calan is not None), font_size='12sp',
                    color=hx(TEMA['gumus_soluk']), size_hint_y=None, height=dp(22), halign='left', valign='middle',
                    padding=(dp(8), 0))
        alt.bind(size=lambda w, *_: setattr(w, 'text_size', w.size))
        p.add_widget(alt)
        rv = Liste()
        bekle = on is None and calan is not None and not calan.get('yerel')
        rv.data = self._oneri_veri(sar, bekle)
        rv.scroll_y = 1
        p.add_widget(rv)
        self.oneri_rv = rv; self.oneri_alt_lbl = alt
        self._oneri_daha = {'yuk': False, 'bitti': False, 'n': 0}
        rv.bind(scroll_y=lambda w, v: v < .08 and len(rv.data) >= 6 and self.oneri_daha_yukle())
        self.oneri_sayfasi = sayfa
        if calan and on is None and not calan.get('yerel') and calan.get('url') not in self._oneri_suren():
            self._oneri_cevrimici(calan, yerel)   # ön yükleme sürüyorsa o bitince liste kendiliğinden dolar

        def kapandi(*_):
            self.oneri_sayfasi = None
            Animation.cancel_all(self, 'oneri_k'); self.oneri_k = 0
        sayfa.bind(on_dismiss=kapandi)
        sayfa.open()
        Animation.cancel_all(self, 'oneri_k'); Animation(oneri_k=1, d=SURE['ac'], t=EGRI['ac']).start(self)
        return sayfa

    def _onerme_filtre(self):
        so, ss = list(self.ayar.get('onerme') or []), list(self.ayar.get('onerme_sanatci') or [])
        return lambda x: core.onerilmez(x, so, ss)

    @staticmethod
    def _oneri_alt(sar, calan, yukleniyor):
        if not sar: return t('Benzer şarkılar aranıyor…') if yukleniyor else ''
        if calan:
            sn = core.baslik_ayir(calan.get('baslik', ''), calan.get('kanal', ''))[0]
            if sn: return t('{n} şarkı · {sn}, benzer tarzlar ve popülerler', n=len(sar), sn=sn) + (t(' · aranıyor…') if yukleniyor else '')
        return t('{n} şarkı · dinlediklerine göre', n=len(sar))

    SENIN_ICIN_TTL = 6 * 3600   # 1.4.0: tohum sanatçı başına disk önbelleği

    @staticmethod
    def _oneri_on_coz(sar):
        """1.4.0: ilk 4 Senin için satırı: eşleme + akış ön çözümü (düşük öncelik)."""
        try:
            for x in sar[:4]:
                if str(x.get('url', '')).startswith('dz:'):
                    core.ON_COZ.ekle_is(x['url'], lambda x=dict(x): core.dz_on_coz(x), 1)
        except Exception: pass

    def _oneri_veri(self, sar, yukleniyor):
        """1.4.6b: kart satırları; yüklenirken en altta belirgin yükleniyor satırı (+ az şarkı varsa iskelet)."""
        d = [self.kart_verisi(x, 'oneri', i) for i, x in enumerate(sar)]
        if yukleniyor:
            return d + [{'viewclass': 'YukleniyorSatiri', 'metin': t('Daha fazla öneri yükleniyor…') if d else t('Öneriler hazırlanıyor…'),
                         'height': dp(72)}]
        return d or [{'viewclass': 'BilgiSatiri', 'ikon': 'nota', 'metin': t('Dinledikçe öneriler burada görünür'), 'height': dp(120)}]

    def _oneri_suren(self):
        if not hasattr(self, '_oneri_suren_k'): self._oneri_suren_k = set()
        return self._oneri_suren_k

    def oneri_onyukle(self, calan):
        """1.4.6b: şarkı başlar başlamaz 'Senin için' arka planda hazırlanır; panel açılınca liste dolu gelir."""
        if not isinstance(calan, dict) or calan.get('yerel') or not calan.get('url'): return False
        if calan['url'] in getattr(self, '_oneri_onbellek', {}) or calan['url'] in self._oneri_suren(): return False
        self._oneri_cevrimici(calan, [])
        return True

    def _oto_oneri(self, calan, haric):
        """1.4.0: kurumayan kuyruk için öneriler: Senin için önbelleği (anında) ya da hızlı Deezer motoru."""
        onb, yas = self.senin_icin_onbellek(calan)
        pk = core.parca_anahtari(calan)   # 1.5.16: önbellekteki öneriler de çalanla aynı parça (remix/farklı sanatçı) olmasın
        # 1.5.17: Deezer genel listesinden (grup 'p', /chart/0/tracks) gelen şarkılar otomatik sıradakilere karışmaz;
        # önceden kaydedilmiş önbellekteki 'p' satırları da burada süzülür (önbellek 'Senin için' ile ortak, ona dokunulmaz).
        if onb: return [x for x in onb if x.get('url') not in haric and not core.parca_ayni(x, pk) and x.get('oneri_grup') != 'p']
        try: profil = core.kisisel_profil(self.depo.dinlemeler())
        except Exception: profil = None
        son = self.depo.oku('gecmis', [])[:30]
        liste = core.senin_icin_hizli(calan, haric=son, gizli=self._onerme_filtre(), n=core.SENIN_ICIN_ADET, profil=profil)
        if liste: self._senin_icin_sakla(calan, liste)
        return [x for x in (liste or []) if x.get('url') not in haric and not core.parca_ayni(x, pk)
                and x.get('oneri_grup') != 'p']   # 1.5.17: genel liste şarkıları yok

    def _senin_icin_anahtar(self, calan):
        return core._norm_ad(core.baslik_ayir(calan.get('baslik', ''), calan.get('kanal', ''))[0])

    # 1.4.2: öneri disk önbelleği: tohum sanatçı anahtarı, 7 gün ömür, LRU (son erişim) en çok 200
    # kayıt; okuma bellekten, yazma arka planda atomik (depo.yaz: tmp + os.replace). 'Bunu önerme'
    # okumada süzülür (sonradan gizlenen şarkı/sanatçı önbellekten gelmez).
    SENIN_ICIN_OMUR = 7 * 86400
    SENIN_ICIN_SINIR = 200
    _sio_kilit = threading.Lock()

    def _sio(self):
        ob = getattr(self, '_sio_bellek', None)
        if ob is None:
            ob = self.depo.oku('senin_icin_onbellek', {}) or {}
            self._sio_bellek = ob
        return ob

    def _sio_kaydet(self):
        with self._sio_kilit:
            self._sio_kirli = True
            if getattr(self, '_sio_yazici', False): return
            self._sio_yazici = True

        def yaz():
            while True:
                with self._sio_kilit:
                    if not self._sio_kirli:
                        self._sio_yazici = False; return
                    self._sio_kirli = False
                    kopya = {k: list(v) for k, v in self._sio().items()}
                try: self.depo.yaz('senin_icin_onbellek', kopya)
                except Exception: pass
        threading.Thread(target=yaz, daemon=True, name='sio-yaz').start()

    def senin_icin_onbellek(self, calan):
        """(liste, yaş_sn) ya da (None, None). Süresi dolmuş kayıt yok sayılır; gizlenenler süzülür."""
        k = self._senin_icin_anahtar(calan); simdi = time.time()
        with self._sio_kilit:
            ob = self._sio(); v = ob.get(k)
            try:
                yas = simdi - float(v[0]); liste = list(v[1])
            except Exception: return None, None
            if yas > self.SENIN_ICIN_OMUR or yas < -60:
                ob.pop(k, None); kirli = True
            else:
                kirli = False
                if len(v) < 3: v.append(simdi)
                else: v[2] = simdi   # LRU erişim zamanı (diske tembel yazılır)
        if kirli:
            self._sio_kaydet(); return None, None
        gz = self._onerme_filtre()
        liste = [x for x in liste if isinstance(x, dict) and not gz(x)]
        return (liste, yas) if liste else (None, None)

    def _senin_icin_sakla(self, calan, liste):
        simdi = time.time()
        with self._sio_kilit:
            ob = self._sio()
            ob[self._senin_icin_anahtar(calan)] = [simdi, liste, simdi]
            for k in [k for k, v in ob.items() if not isinstance(v, list) or len(v) < 2
                      or simdi - float(v[0]) > self.SENIN_ICIN_OMUR]:
                ob.pop(k, None)
            if len(ob) > self.SENIN_ICIN_SINIR:
                erisim = lambda k: float(ob[k][2] if len(ob[k]) > 2 else ob[k][0])
                for k in sorted(ob, key=erisim)[:len(ob) - self.SENIN_ICIN_SINIR]: ob.pop(k, None)
        self._sio_kaydet()

    def _oneri_cevrimici(self, calan, yerel, arayici=None, es=False):
        """Aynı sanatçı + benzer sanatçı/tür (YouTube) arka planda; gelince liste yenilenir.
        1.4.0: önbellek varsa anında gösterilir (6 sa içinde ağ yok; eskiyse arkada tazelenir);
        satırlar eşlendikçe akar."""
        onb, yas = self.senin_icin_onbellek(calan)
        if onb:
            self._oneri_geldi(calan, onb, yerel)
            if yas < self.SENIN_ICIN_TTL: return
        akis = {'t': 0.0}
        url = calan.get('url'); self._oneri_suren().add(url)

        def ara_sonuc(kismi):
            if onb or time.time() - akis['t'] < .25: return   # önbellek gösteriliyorsa titreşme yok
            akis['t'] = time.time(); self._oneri_geldi(calan, kismi, yerel, ara=True)

        def is_():
            son = self.depo.oku('gecmis', [])[:30]   # yakında çalınanlar önerilmez
            try:
                try: profil = core.kisisel_profil(self.depo.dinlemeler())
                except Exception: profil = None
                # 1.4.0: yalnız Deezer (YouTube eşlemesi dokununca / ilk 4 için ön çözümde)
                liste = core.senin_icin_hizli(calan, haric=son, gizli=self._onerme_filtre(),
                                              n=core.SENIN_ICIN_ADET, profil=profil, ilerleme=ara_sonuc)
                if not liste:   # Deezer yok: eski YouTube eşlemeli yol
                    liste = core.senin_icin(calan, arayici=arayici, haric=son, gizli=self._onerme_filtre(),
                                            n=core.SENIN_ICIN_ADET, ilerleme=ara_sonuc)
                if liste: self._senin_icin_sakla(calan, liste)
            except Exception: liste = []   # ağ / kapanış sırasında iş parçacığı havuzu
            if not liste and onb:
                self._oneri_suren().discard(url); return
            if not liste:   # benzerlik kaynağına ulaşılamadı: eski YouTube aramalı yedek
                ayni, benzer = core.benzer_sarkilar(calan, arayici=arayici)
                liste = ayni + benzer
            self._oneri_suren().discard(url)
            self._oneri_geldi(calan, liste, yerel)
        if es: is_()
        else: threading.Thread(target=is_, daemon=True).start()

    @mainthread
    def _oneri_geldi(self, calan, cevrimici, yerel, ara=False):
        if not hasattr(self, '_oneri_onbellek'): self._oneri_onbellek = {}
        if not ara: self._oneri_onbellek[calan.get('url')] = cevrimici
        if self.denetci.calan is not calan and (self.denetci.calan or {}).get('url') != calan.get('url'): return
        sar = core.oneri_sirala(calan, cevrimici, n=core.SENIN_ICIN_ADET, gizli=self._onerme_filtre())
        self._oneri_sarkilar = sar
        if getattr(self, 'oneri_sayfasi', None) is None: return   # 1.4.6b: ön yüklemede YouTube eşlemesi yok (panel açılınca)
        if not ara: self._oneri_on_coz(sar)
        self.oneri_rv.data = self._oneri_veri(sar, ara)
        self.oneri_alt_lbl.text = self._oneri_alt(sar, calan, ara)

    ONERI_DAHA_SINIR = 8   # en çok bu kadar ek parti (ağ yükünü sınırla)

    def oneri_daha_yukle(self, es=False):
        """1.4.5: sonsuz kaydırma: listenin sonuna yaklaşınca arka planda yeni parti; tekilleştirilir, donma yok."""
        d = getattr(self, '_oneri_daha', None); calan = self.denetci.calan
        if not d or d['yuk'] or d['bitti'] or not calan or calan.get('yerel'): return False
        if d['n'] >= self.ONERI_DAHA_SINIR: d['bitti'] = True; return False
        d['yuk'] = True; d['n'] += 1; parti = d['n']
        mevcut = list(self._oneri_sarkilar or [])
        rv = getattr(self, 'oneri_rv', None)
        if rv is not None and not any(x.get('viewclass') in ('BilgiSatiri', 'YukleniyorSatiri') for x in rv.data[-1:]):
            rv.data = rv.data + [{'viewclass': 'YukleniyorSatiri', 'metin': t('Daha fazla öneri yükleniyor…'), 'height': dp(72)}]

        def is_():
            yeni = []
            try:
                son = self.depo.oku('gecmis', [])[:30]
                gor = set()
                for x in mevcut + [calan] + son: gor |= core.sarki_anahtarlari(x)
                gor_o = [core.oneri_anahtari(x) for x in mevcut + [calan]]   # 1.4.6b: her sürüm aynı şarkı
                # tohum: önce çalan, sonra gösterilen önerilerden biri (çeşitlilik)
                tohumlar = [calan] + [mevcut[(parti * 5 + j) % len(mevcut)] for j in range(2)] if mevcut else [calan]
                for t in tohumlar[(1 if parti > 1 else 0):]:
                    for x in core.senin_icin_hizli(t, haric=mevcut + son, gizli=self._onerme_filtre(), n=core.SENIN_ICIN_ADET) or []:
                        ks = core.sarki_anahtarlari(x)
                        ko = core.oneri_anahtari(x)
                        if ks & gor or any(core.ayni_sarki(ko, o) for o in gor_o): continue
                        gor |= ks; gor_o.append(ko); yeni.append(x)
                    if len(yeni) >= 6: break
            except Exception: yeni = []
            self._oneri_daha_geldi(calan, yeni)
        if es: is_()
        else: threading.Thread(target=is_, daemon=True).start()
        return True

    @mainthread
    def _oneri_daha_geldi(self, calan, yeni):
        d = getattr(self, '_oneri_daha', None)
        if d is None: return
        d['yuk'] = False
        if not yeni: d['bitti'] = True
        if (self.denetci.calan or {}).get('url') != calan.get('url'): return
        self._oneri_sarkilar = list(self._oneri_sarkilar or []) + list(yeni)
        rv = getattr(self, 'oneri_rv', None)
        if rv is None or getattr(self, 'oneri_sayfasi', None) is None: return
        rv.data = [self.kart_verisi(x, 'oneri', i) for i, x in enumerate(self._oneri_sarkilar)]
        try: self.oneri_alt_lbl.text = self._oneri_alt(self._oneri_sarkilar, calan, False)
        except Exception: pass

    def oneri_kapat(self):
        s = getattr(self, 'oneri_sayfasi', None)
        if s is not None: s.kapat()
        else: self.oneri_k = 0

    tk = DictProperty(dict(TEMA))   # 1.4.0: gözlemlenebilir tema (kv renkleri buna bağlı; canlı geçiş)
    ust_op = NumericProperty(1)   # 1.3.8: başlık kalıcı
    sekme = StringProperty('oynatici')
    liste_baslik = StringProperty(t('Kuyruk'))
    sanatci_geri = BooleanProperty(False)        # 1.5.17: Favoriler/Geçmiş'te açılmış sanatçı kartı: geri düğmesi görünür
    sanatci_geri_yazi = StringProperty('')
    kaynak = StringProperty('kuyruk')

    tema = TEMA

    # ---------- kurulum ----------
    def build(self):
        self.depo = core.Depo(os.path.join(ab.depo_klasoru(self), 'veri'))
        try: core.avatar_ayarla(os.path.join(self.depo.klasor, 'avatar'))   # 1.4.0: sanatçı fotoğrafları
        except Exception: pass
        try: core.akis_disk_ayarla(self.depo.klasor)   # 1.4.0: önceki oturumun geçerli akış adresleri
        except Exception: pass
        self.ayar = self.depo.ayarlar()
        self.tekrar = bool(self.ayar.get('tekrar'))
        # Tema kv'den ÖNCE uygulanır (ortam değişkeni önizleme için önceliklidir)
        import tema as _tm
        self.tema_adi = _tm.tema_uygula(os.environ.get('MUZIK_TEMA') or self.ayar.get('tema', 'M'))
        if self.ayar.get('tema') not in _tm.TEMA_VARYANT: self.ayar['tema'] = self.tema_adi   # 1.5.6: eski A–G
        Window.clearcolor = hx(TEMA['obsidyen'])
        self.tk = dict(TEMA)
        _f = _YT.get(TEMA.get('yazi')) or 'Manrope-Medium.ttf'
        if os.path.exists(os.path.join(_FD, _f)): _yazi_kaydet('Roboto', _f)
        Builder.load_file(os.path.join(BURADA, 'arayuz.kv'))
        if not self.ayar.get('soz_rengi_v157'):   # 1.5.7: eski kayıtlı renk açıkça seçilmiş sayılmaz -> tema rengi (2d)
            self.ayar['soz_rengi'] = 'Tema'; self.ayar['soz_rengi_v157'] = True
        if self.ayar.get('soz_rengi') not in SOZ_TEMALARI and self.ayar.get('soz_rengi') != 'Tema':
            self.ayar['soz_rengi'] = 'Tema'
        if self.ayar.get('soz_yazi') not in YAZI_TIPLERI:
            self.ayar['soz_yazi'] = 'Playfair Display' if self.ayar.get('soz_yazi') == 'Playfair' else VARSAYILAN_SOZ_YAZI
        self.soz_font = yazi_tipi(self.ayar['soz_yazi'])
        self.sozler = []
        self._soz_i = -2
        self.yerel = None
        self.acik_liste = None
        self.gosterilen = []
        self.arama_sayfasi = None
        self.hizli_panel = None
        self._oneri_sarkilar = []
        self.root_w = Kok()
        self.denetci = Denetci(self.depo, ab.Oynatici, self._denetci_olay, lambda: self.ayar)
        self.denetci.oneri_fab = self._oto_oneri
        self._sekmeler = {}
        for ekran, ikon, yazi in SEKMELER:
            s = Sekme(ikon=ikon, yazi=t(yazi), ekran=ekran, renk=sekme_renk(ekran))
            s.bind(on_release=lambda w: self.ekrana(w.ekran))
            self._sekmeler[ekran] = s
            self.root_w.ids.sekmeler.add_widget(s)
        self._sekmeler['oynatici'].aktif = True
        self.bind(sekme=self._sekme_degisti)
        self.ara_paneli = AramaPaneli()
        self.root_w.ids.ara_kap.add_widget(self.ara_paneli)
        self._cipler = {}
        for k, ikon, yazi in KAYNAKLAR:
            c = Cip(ikon=ikon, yazi=t(yazi), kaynak=k, aktif=(k == 'kuyruk'))
            c.bind(on_release=lambda w: self.liste_goster(w.kaynak))
            self._cipler[k] = c; self.root_w.ids.cipler.add_widget(c)
        Clock.schedule_once(lambda dt: self.ayarlari_ciz(), .4)   # tembel: ilk kare önce çizilsin
        s = self.denetci.calan
        if s:   # yeniden açılış: son şarkı kaldığı yerde, DURAKLATILMIŞ (dokununca oradan sürer)
            self._sarki_bilgisi(s)
            self.konum = self.denetci.son_konum
            self.konum_yazi = core.sure_metni(self.konum, '0:00')
            self.basladi = True; self.caliyor = False
            # 1.5.11: geri yüklenen şarkının sözleri de yüklenir (önceden 'sarki' olayı gelmediği için söz alanı boş kalıyordu)
            self.sozler = []; self._soz_i = -2; self._soz_zamanli = True; self._soz_ofs = None
            self.soz_metni = self._yer_tutucu(t('Sözler aranıyor…'))
            try:
                import threading as _th
                _d = self.denetci
                _th.Thread(target=_d._soz, args=(s, _d.nesil), daemon=True, name='soz').start()
            except Exception: traceback.print_exc()
        Clock.schedule_once(lambda dt: self._baslangic_ciz(), 0)
        self._tik_n = 0
        Clock.schedule_interval(self._tik, .1)   # 10 Hz yalnızca oynatıcı görünürken; diğer sekmelerde 1 Hz
        Window.bind(on_keyboard=self._tus)
        core.GUNLUK_YOLU = os.path.join(ab.depo_klasoru(self), 'hata_gunlugu.txt')
        Clock.schedule_interval(lambda dt: self.denetci.kaydet(), 15)
        Clock.schedule_once(lambda dt: ab.izin_iste(), .6)
        if ab.ANDROID or os.environ.get('MUZIK_ISIT'):
            Clock.schedule_once(lambda dt: self._isit(), .8)
        self.hiz_uygula(self.ayar.get('hiz', 1.0), sessiz=True)
        if not self.ayar.get('ipucu_goruldu') and not os.environ.get('MUZIK_IPUCU_YOK'):
            Clock.schedule_once(lambda dt: self.ipuclari_goster(), 1.0)
        # 1.5.14: status/nav bar inset — tüm sekmeler Kok padding ile kayar
        self._guvenli_yenile()
        Clock.schedule_once(lambda dt: self._guvenli_yenile(), .3)
        Clock.schedule_once(lambda dt: self._guvenli_yenile(), 1.2)
        return self.root_w

    # ---------- çalma hızı ----------
    def hiz_uygula(self, h, sessiz=False):
        h = h if h in HIZLAR else 1.0
        self.hiz = h
        self.hiz_yazi = ('%g' % h).replace('.', ',') + 'x'
        self._ayar_kaydet(hiz=h)
        try: self.denetci.oynatici.hiz_ayarla(h)
        except Exception: traceback.print_exc()
        try: self.soz_esitle()
        except Exception: pass
        if not sessiz:
            try: self.ayarlari_ciz()
            except Exception: pass

    def hiz_dongu(self):
        """'1x' çipine dokun: sıradaki hıza geç."""
        i = HIZLAR.index(self.hiz) if self.hiz in HIZLAR else 2
        self.hiz_uygula(HIZLAR[(i + 1) % len(HIZLAR)])

    def hiz_sayfasi(self):
        sayfa = Sayfa(konum='alt', yukseklik=dp(150))
        sayfa.panel.add_widget(baslik_lbl(t('Hız'), '16sp', 'beyaz', dp(30)))
        satir = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(6), padding=(dp(6), 0))
        for h in HIZLAR:
            c = HizCip(metin=('%g' % h).replace('.', ',') + 'x', secili=(h == self.hiz))
            c.bind(on_release=lambda w, h=h: (self.hiz_uygula(h), sayfa.kapat()))
            satir.add_widget(c)
        sayfa.panel.add_widget(satir); sayfa.panel.add_widget(Widget())
        sayfa.open()
        return sayfa

    # ---------- ilk açılış ipuçları ----------
    def ipuclari_goster(self):
        if getattr(self, '_ipucu', None) is not None: return
        ip = Ipuclari()
        def bitti(*_):
            self._ipucu = None; self._ayar_kaydet(ipucu_goruldu=True)
        ip.bind(on_dismiss=bitti)
        self._ipucu = ip
        ip.open()
        return ip


    def _guvenli_yenile(self, *_):
        """Android sistem çubuğu inset'lerini oku; Kok padding güncellenir (arka plan edge-to-edge kalır)."""
        def uygula(u, a, s, g):
            # Kivy Android'de pencere pikseli ≈ cihaz pikseli
            self.ust_guvenli = float(u or 0)
            self.alt_guvenli = float(a or 0)
            self.sol_guvenli = float(s or 0)
            self.sag_guvenli = float(g or 0)
        try:
            ab.kenar_uygula(uygula)
        except Exception:
            try:
                uygula(*ab.guvenli_kenarlar())
            except Exception as e:
                print('guvenli', e)

    def derinlik(self, w):
        """Üstten aşağı yumuşak obsidyen derinlik gradyanı."""
        from kivy.graphics.texture import Texture
        if not hasattr(self, '_grad') and TEMA.get('resim'):   # 1.5.5: resimli tema (net, bulanıklıksız)
            try:
                from kivy.core.image import Image as _CI
                self._grad = _CI(os.path.join(BURADA, 'assets', 'tema', TEMA['resim'])).texture
            except Exception as e:
                core.gunluk('tema resim', e)
        if not hasattr(self, '_grad'):
            top, alt = hx(TEMA['obsidyen_ust']), hx(TEMA['obsidyen'])
            orta = hx(TEMA['obsidyen_orta']) if TEMA.get('obsidyen_orta') else None
            par = hx(TEMA['parlama']) if TEMA.get('parlama') else None
            n = 256; buf = bytearray()
            for i in range(n):
                t = i / (n - 1)   # 0 = alt, 1 = üst
                if orta:
                    a, b, u = (alt, orta, t / .55) if t < .55 else (orta, top, (t - .55) / .45)
                    u = u * u * (3 - 2 * u); c3 = [a[c] + (b[c] - a[c]) * u for c in range(3)]
                else:
                    c3 = [alt[c] + (top[c] - alt[c]) * t * t for c in range(3)]
                if par:   # üstte ince cam parıltısı
                    g = .07 * max(0, (t - .9) / .1) ** 2
                    c3 = [c3[c] + (par[c] - c3[c]) * g for c in range(3)]
                buf += bytes(int(255 * min(1, max(0, v))) for v in c3)
            self._grad = Texture.create(size=(1, n), colorfmt='rgb')
            self._grad.blit_buffer(bytes(buf), colorfmt='rgb', bufferfmt='ubyte')
        rect = getattr(w, '_grad_rect', None)
        if rect is None:   # tek seferlik talimat; sonra yalnızca konum/boyut güncellenir
            if not hasattr(self, '_grad_w'): self._grad_w = []
            (w in self._grad_w) or self._grad_w.append(w)
            w.canvas.before.add(Color(1, 1, 1, 1))
            w._grad_rect = rect = Rectangle(texture=self._grad)
            w.canvas.before.add(rect)
        rect.pos = w.pos; rect.size = w.size
        self._kapla(rect, w.size)
        if TEMA.get('resim'): rect.size = (0, 0)   # 1.5.5: resimli temada ortak sabit arka plan (Kok) görünür

    def arka_resim(self, w):
        """1.5.5: resimli temada tüm sekmelerin (ara, kitaplık, ayarlar, gezinme) arkasındaki sabit resim.
        Gradyanlı temalarda görünmez (alfa 0) -> eski tasarım aynen kalır."""
        if not hasattr(self, '_grad'):
            _d = Widget(); self.derinlik(_d); self._grad_w.remove(_d)
        r = getattr(w, '_arka_r', None)
        if r is None:
            w._arka_c = Color(1, 1, 1, 0); r = w._arka_r = Rectangle()
            w.canvas.before.add(w._arka_c); w.canvas.before.add(r); self._arka_w = w
        resim = bool(TEMA.get('resim'))
        w._arka_c.a = 1 if resim else 0
        r.texture = self._grad if resim else None
        r.pos = w.pos; r.size = w.size; self._kapla(r, w.size)

    def _kapla(self, rect, boyut):
        """1.5.5: resim dokusu ekranı orantısını bozmadan kaplar (ortadan kırpılır); gradyanda tam doku."""
        tx = rect.texture
        if not TEMA.get('resim') or tx is None or tx.height <= 1 or boyut[0] <= 0 or boyut[1] <= 0:
            if tx is not None: rect.tex_coords = tx.tex_coords
            return
        oran_e, oran_r = boyut[0] / boyut[1], tx.width / tx.height
        if oran_e < oran_r: u, v = oran_e / oran_r, 1.
        else: u, v = 1., oran_r / oran_e
        x0, y0 = (1 - u) / 2, (1 - v) / 2
        t = tx.tex_coords   # dokunun kendi köşeleri (resimler dikey çevrik olabilir)
        def k(fx, fy):
            ax, ay = t[0] + (t[2] - t[0]) * fx, t[1] + (t[3] - t[1]) * fx
            bx, by = t[6] + (t[4] - t[6]) * fx, t[7] + (t[5] - t[7]) * fx
            return ax + (bx - ax) * fy, ay + (by - ay) * fy
        rect.tex_coords = k(x0, y0) + k(x0 + u, y0) + k(x0 + u, y0 + v) + k(x0, y0 + v)

    # ---------- gezinme ----------
    def ekrana(self, e):
        sm = self.root_w.ids.sm
        if e != sm.current:
            self.sesli_durdur()                        # 1.4.3: ekrandan çıkınca canlı tanımayı kapat
            from kivy.uix.screenmanager import SlideTransition
            sira = [x[0] for x in SEKMELER]
            sm.transition = SlideTransition(direction='left' if sira.index(e) > sira.index(sm.current) else 'right',
                                            duration=TEMA['anim_sekme'])
            sm.current = e
        if e == 'kitaplik': self.liste_goster(self.kaynak)

    def sekme_kaydir(self, yon):
        sira = [x[0] for x in SEKMELER]
        i = sira.index(self.root_w.ids.sm.current) + yon
        if 0 <= i < len(sira): self.ekrana(sira[i])

    def _sekme_degisti(self, *_):
        for e, s in self._sekmeler.items(): s.aktif = (e == self.sekme)
        if self.sekme != 'ara':
            self.ara_paneli.girdi.focus = False

    def ust_degistir(self, *_):
        """1.3.8: başlık kalıcı (hız, şarkı/sanatçı, menü hep görünür); eski aç-kapa davranışı yok."""
        self.ust_op = 1.0

    def esitle_arama_panelleri(self, kaynak=None):
        """Ara sekmesi ile hızlı arama aynı geçmişi gösterir: birinde silineni diğeri de yeniler."""
        for p in (getattr(self, 'ara_paneli', None), getattr(self, 'hizli_panel', None)):
            if p is not None and p is not kaynak and not p.sonuclar_gosteriliyor:
                p.goster_oneriler(p.girdi.text)

    # ---------- 1.4.0: oynatıcıda yerinde hızlı arama (seçenek 1) ----------
    SATIR_GECIKME = .3     # sn: yazarken canlı sonuç gecikmesi
    SATIR_ADET = 8

    def hizli_ara(self):
        """Başlık alanı arama alanına dönüşür, sözler tamamen solar, aynı alanda sonuç kartı belirir.
        Müzik ve söz eşitleme arka planda sürer (yalnız görünüm gizlenir)."""
        if self.ara_acik: return self.satir_kart
        if self.sekme != 'oynatici': self.ekrana('oynatici')
        ids = self.root_w.ids
        kart = getattr(self, 'satir_kart', None)
        if kart is None:
            kart = self.satir_kart = SatirAramaKarti(size_hint=(None, None))
            ekran = ids.sm.get_screen('oynatici')
            ekran.add_widget(kart)
            for w in (ids.soz_alani, ids.oneri_ikon, ekran): w.bind(pos=self._satir_yerles, size=self._satir_yerles)
            Window.bind(keyboard_height=self._satir_yerles)
        self.ara_acik = True; self._satir_nesil = getattr(self, '_satir_nesil', 0) + 1
        self.satir_sonuclar = []; self.satir_sanatci = None
        g = ids.satir_kutu.ids.girdi; g.text = ''
        self._satir_ciz()
        self._satir_yerles()
        Animation.cancel_all(self, 'ara_k')
        Animation(ara_k=1, d=SURE['ac'], t=EGRI['ac']).start(self)
        Clock.schedule_once(lambda dt: setattr(g, 'focus', True), .05)
        return kart

    def klavye_yuksekligi(self):
        kh = getattr(Window, 'keyboard_height', 0) or 0
        if kh > Window.height * .7: kh = 0
        g = self.root_w.ids.satir_kutu.ids.girdi
        if not kh and g.focus and ab.ANDROID: kh = Window.height * .4   # bazı klavyeler geç bildirir
        return kh

    def _satir_yerles(self, *_):
        """Kart: ✦ satırının üstünden söz alanının altına; klavye açıksa klavyenin üstünde biter."""
        k = getattr(self, 'satir_kart', None)
        if k is None: return
        ids = self.root_w.ids; sa = ids.soz_alani; ekran = k.parent
        if ekran is None: return
        ust = ekran.to_widget(*sa.to_window(sa.x, ids.oneri_ikon.top))[1]
        alt = ekran.to_widget(*sa.to_window(sa.x, sa.y))[1]
        kh = self.klavye_yuksekligi()
        if kh: alt = max(alt, ekran.to_widget(0, kh + dp(8))[1])
        k.x = dp(10); k.width = ekran.width - dp(20)
        k.y = alt; k.height = max(dp(120), ust - alt)

    def satir_ara_yazildi(self, metin):
        if not self.ara_acik: return
        Clock.unschedule(self._satir_cek)
        self._satir_nesil += 1
        if metin.strip(): Clock.schedule_once(self._satir_cek, self.SATIR_GECIKME)
        else: self.satir_sonuclar = []; self.satir_sanatci = None; self._satir_ciz()

    def satir_ara_simdi(self):
        Clock.unschedule(self._satir_cek); self._satir_cek()

    def _satir_cek(self, *_):
        q = self.root_w.ids.satir_kutu.ids.girdi.text.strip()
        if not q or not self.ara_acik: return
        self._satir_nesil += 1; n = self._satir_nesil
        if not self.satir_sonuclar:
            self._satir_ciz(bilgi=t('Aranıyor…'))

        def is_():
            try: s, hata = core.ara(q, self.SATIR_ADET + 4), None
            except Exception as e: s, hata = [], e
            self._satir_sonuc(n, q, s, hata)
        threading.Thread(target=is_, daemon=True, name='satir_ara').start()

    @mainthread
    def _satir_sonuc(self, n, q, s, hata):
        if n != self._satir_nesil or not self.ara_acik: return
        if hata is not None:
            self.satir_sonuclar = []; self.satir_sanatci = None
            return self._satir_ciz(bilgi=t('Bağlantı yok ya da arama yapılamadı'))
        s = core.arama_tekillestir(s)
        sn = core.sanatci_tespit(q, s)
        if not sn:
            ad = core.arama_sanatcilari(s, None, 1)
            sn = ad[0] if ad and core.arama_anahtar(ad[0]).startswith(core.arama_anahtar(q)[:3]) else None
        self.satir_sanatci = sn
        self.satir_sonuclar = (core.sanatci_once(s, sn) if sn else s)[:self.SATIR_ADET]
        self._satir_ciz(bilgi='' if s else t('Sonuç bulunamadı'))
        # hızlı arama + akış ön çözümü: ilk 4 sonuç arka planda (yeni aramada iptal)
        core.ON_COZ.arama([x.get('url') for x in self.satir_sonuclar if x.get('url') and not x.get('yerel')], 4)

    def _satir_ciz(self, bilgi=''):
        k = getattr(self, 'satir_kart', None)
        if k is None: return
        d = []
        if self.satir_sanatci:
            d.append({'viewclass': 'HizliSanatci', 'baslik': self.satir_sanatci, 'height': dp(76)})
        calan = (self.denetci.calan or {}).get('url')
        for i, x in enumerate(self.satir_sonuclar):
            d.append(dict(self.kart_verisi(x, 'hizli', i, vurgu=x.get('url') == calan), ikon='play'))
        if bilgi:
            d.append({'viewclass': 'AltNot', 'text': bilgi, 'height': dp(60)})
        d.append({'viewclass': 'AltNot', 'text': t('Müzik çalmaya devam ediyor · sözler kapatınca döner'), 'height': dp(44)})
        k.rv.data = d

    def satir_tik(self, i):
        if 0 <= i < len(getattr(self, 'satir_sonuclar', [])):
            s = dict(self.satir_sonuclar[i])
            q = self.root_w.ids.satir_kutu.ids.girdi.text.strip()
            if q: self.depo.arama_ekle(q)
            self.denetci.simdi_cal(s)
            self.satir_ara_kapat()

    def satir_kuyruga(self, i):
        if 0 <= i < len(getattr(self, 'satir_sonuclar', [])):
            self.kuyruk_mesaj(self.denetci.kuyruga_ekle_mesaj(dict(self.satir_sonuclar[i]))); return True
        return False

    def satir_ara_sanatci(self, ad):
        """Sanatçı satırı: Ara sekmesinde sanatçı sayfası (aynı avatar)."""
        self.satir_ara_kapat(solma=False)
        p = self.ara_paneli; p._bekleyen_sanatci = ad
        self.ara(ad)

    def satir_ara_kapat(self, solma=True):
        if not self.ara_acik: return
        self.ara_acik = False; self._satir_nesil += 1
        Clock.unschedule(self._satir_cek)
        g = self.root_w.ids.satir_kutu.ids.girdi; g.focus = False
        # sözler o anki konumun satırında, kaydırma animasyonu olmadan geri gelir
        self._soz_son_m = None; self._soz_i = -2
        Animation.cancel_all(self, 'soz_kayma', 'soz_saydam'); self.soz_kayma = 0; self.soz_saydam = 1.
        self._tik(0)
        Animation.cancel_all(self, 'ara_k')
        if solma: Animation(ara_k=0, d=SURE['kapa'], t=EGRI['kapa']).start(self)
        else: self.ara_k = 0

    def on_ara_k(self, _, v):
        k = getattr(self, 'satir_kart', None)
        if k is not None: k.opacity = v; k.disabled = v < .01

    # ---------- olaylar (Denetci -> arayüz, her iş parçacığından) ----------
    def _denetci_olay(self, ad, **v):
        Clock.schedule_once(lambda dt: self._olay_ui(ad, v), 0)

    def _olay_ui(self, ad, v):
        if ad == 'sarki':
            self._sarki_bilgisi(v['sarki']); self.sozler = []; self._soz_i = -2; self._soz_zamanli = True; self._soz_ofs = None
            self.konum = 0; self.konum_yazi = '0:00'
            self.soz_metni = self._yer_tutucu(t('Sözler aranıyor…'))
            self.durum = ''; self.yukleniyor = True
            if not self.basladi:
                self.basladi = True; self._baslangic_ciz()
            self._yenile(('kuyruk', 'gecmis', 'favoriler'))
            sv = v['sarki']   # 1.4.6b: Senin için ön yükleme (akış çözümüne yer bırakmak için kısa gecikme)
            Clock.schedule_once(lambda dt: self.denetci.calan is sv and self.oneri_onyukle(sv), .8)
        elif ad == 'uyku':
            self.toast(t('Uyku: müzik durduruldu')); self._uyku_karo()
        elif ad == 'hazir':
            self.durum = ''; self.yukleniyor = False
        elif ad == 'yukleniyor':
            self.yukleniyor = bool(v.get('deger'))
        elif ad == 'durum':
            self.caliyor = v.get('caliyor', False); self.soz_esitle()
        elif ad == 'arandi':
            self.soz_esitle()
        elif ad == 'soz':
            c = self.denetci.calan
            if v.get('url') and isinstance(c, dict) and c.get('url') != v.get('url'): return   # eski şarkının geç gelen sözü
            self.sozler = v.get('satirlar') or []; self._soz_i = -2
            self._soz_zamanli = bool(v.get('zamanli', True)); self._soz_ofs = None; self._duz_bas = 0
            if self.sozler and not self._soz_zamanli: self._duz_ciz()
            if not self.sozler:
                self.soz_metni = self._yer_tutucu(t('Enstrümantal') if v.get('enstrumantal') else
                                                 t('Sözler yüklenemedi') if v.get('ag_hatasi') else t('Söz bulunamadı'))
        elif ad == 'odak_yok':
            self.toast(t('Ses başka bir uygulamada (ör. arama); çalma bekletildi'))
        elif ad in ('hata', 'mesaj'):
            if ad == 'hata': self.yukleniyor = False
            self.durum = t(v.get('mesaj', ''))
            if ad == 'hata': self.toast(self.durum)
        elif ad == 'kuyruk':
            self._yenile(('kuyruk',)); self._sira_yenile()

    def _yer_tutucu(self, alt):
        # Başlık/sanatçı sabit üst bilgide zaten var: burada tekrarlanmaz, yalnızca soluk tek satır.
        # 1.5.12: açık temada tam opaklık (WCAG AA); koyu temada %60 alfa kalır.
        a = 'ff' if TEMA.get('acik') else '99'
        return '[color=' + TEMA['gumus_soluk'].lstrip('#') + a + ']' + esc(alt) + '[/color]'

    def _isit(self):
        """Açılışta arka planda yt-dlp'yi yükle ve geri yüklenen şarkının akışını önceden çöz:
        ilk 'oynat' dokunuşu beklemeden başlar."""
        core.isit()
        s = self.denetci.calan
        if isinstance(s, dict) and s.get('url') and not s.get('yerel'):
            core.on_coz(s['url'])

    # ---------- yükleme göstergesi: yay yok; oynat simgesi hafifçe "nefes alır" ----------
    def on_yukleniyor(self, *_):
        self._nabiz_guncelle()

    def _nabiz_guncelle(self, tampon=False):
        aktif = bool(self.yukleniyor or tampon)
        if aktif == getattr(self, '_nabiz_aktif', False): return
        self._nabiz_aktif = aktif
        Animation.cancel_all(self, 'yukle_alfa')
        if aktif:
            a = Animation(yukle_alfa=.35, d=.7, t='in_out_sine') + Animation(yukle_alfa=.8, d=.7, t='in_out_sine')
            a.repeat = True; a.start(self)
        else:
            Animation(yukle_alfa=1., d=.15).start(self)

    def _sarki_bilgisi(self, s):
        sanatci, parca = core.baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
        self.parca = parca or s.get('baslik', '')
        self.sanatci = sanatci
        self.calan_var = True
        try: self.favoride = bool(self.depo.favori_mi(s.get('url')))
        except Exception: pass
        if s.get('sure'):
            self.sure = s['sure']; self.sure_yazi = core.sure_metni(s['sure'], '0:00')

    # ---------- başlangıç ekranı: son çalınan + öneriler ----------
    def oneri_sarkilari(self, haric=(), n=8):
        """Favoriler + geçmişten öneriler; url kimliği ve normalize başlığa göre tekilleştirilmiş."""
        out, gor = [], set()
        for h in haric:
            if h: gor.update(self._oneri_anahtar(h))
        for kaynak in ('favoriler', 'gecmis'):
            for x in self.depo.oku(kaynak, []):
                k = self._oneri_anahtar(x)
                if not k or gor & k: continue
                gor.update(k); out.append(x)
                if len(out) >= n: return out
        return out

    @staticmethod
    def _oneri_anahtar(x):
        k = set()
        if x.get('url'): k.add('u:' + x['url'])
        sn, pr = core.baslik_ayir(x.get('baslik', ''), x.get('kanal', ''))
        t = ' '.join((pr or core.temiz_baslik(x.get('baslik', '')) or '').lower().split())
        if t: k.add('t:' + t)
        return k

    def _baslangic_ciz(self):
        """Hiç şarkı yokken boş oynatıcı: ortada sade nota + arama simgesi."""
        kap = self.root_w.ids.baslangic
        kap.clear_widgets()
        if self.basladi:
            kap.opacity = 0; kap.disabled = False; return   # disabled widget dokunuşu yutar
        kap.opacity = 1; kap.disabled = False
        # 1.5.10: ortadaki nota ve arama düğmesi kaldırıldı (arama üst çubukta zaten var); alan boş kalır

    # ---------- kartlar ----------
    def kart_verisi(self, s, kaynak, i, vurgu=False):
        sanatci, parca = core.baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))
        sure = s.get('sure') or 0
        return {'viewclass': 'Kart', 'baslik': parca or s.get('baslik', ''), 'alt': sanatci,
                'sag': core.sure_metni(sure, '') if sure else '', 'sag_ikon': False,
                'ikon': 'liste_cal' if vurgu else ('telefon' if s.get('yerel') else 'nota'),
                'vurgu': vurgu, 'kaynak': kaynak, 'i': i, 'deger': '', 'height': dp(72), 'ekle': kaynak == 'oneri'}

    def _kaynak_liste(self, kaynak):
        if kaynak == 'kuyruk': return self.denetci.kuyruk.sarkilar
        if kaynak == 'oneri': return self._oneri_sarkilar
        if kaynak in ('devam', 'simdi'): return [self.denetci.calan] if self.denetci.calan else []
        if kaynak == 'calindi': return self.denetci.calindi_goster()
        return self.gosterilen

    def _panel(self, kaynak):
        return self.ara_paneli if kaynak == 'arama' else self.hizli_panel

    def kart_tik(self, kaynak, i, deger=''):
        if kaynak == 'hizli':
            self.satir_tik(i); return
        if kaynak in ('arama', 'arama_sayfa'):
            p = self._panel(kaynak)
            if p and (deger or '').startswith('sanatci:'): p.sanatci_ac(deger[8:]); return
            if p and (deger or '').startswith('sanatci_baslik:'): return
            if p: p.sonuc_tik(i)
            return
        if kaynak == 'listeler':
            self._liste_ac(deger); return
        if kaynak == 'devam':
            self.denetci.oynat_duraklat(); return
        if kaynak == 'kuyruk':
            self.denetci.kuyruk_git(i); return
        if kaynak == 'calindi':   # 1.5.0: çalananın arkasına kopya ekle + çal (Sıradaki FIFO korunur)
            self.denetci.calindi_cal(i); return
        if kaynak == 'simdi':
            self.ekrana('oynatici'); return
        lst = self._kaynak_liste(kaynak)
        if 0 <= i < len(lst):
            if kaynak == 'oneri':
                self.denetci.simdi_cal(dict(lst[i])); self.oneri_kapat()
            else:
                self.denetci.sec_ve_cal([dict(x) for x in lst], i)
            if not self._gecmisten(kaynak): self.ekrana('oynatici')   # 1.4.8: Geçmiş -> mini oynatıcıda kal

    def _gecmisten(self, kaynak):
        """Geçmiş sekmesinden (düz geçmiş ya da Geçmiş'teki sanatçı listesi) mi çalındı?"""
        return kaynak == 'gecmis' or (kaynak == 'liste' and (self.acik_liste or '').startswith(('sanatci:', 'ks:gecmis:')))

    def kart_kaydir(self, kaynak, i, dx):
        """Arama sayfasında kaydır = kuyruğa ekle (sekmelerde kaydırma sekme değiştirir)."""
        if kaynak == 'hizli':
            return self.satir_kuyruga(i)
        if kaynak == 'arama_sayfa' and self.hizli_panel:
            self.hizli_panel.sonuc_kuyruga(i); return True
        if dx > 0 and kaynak == 'liste' and self._sanatci_kart_acik():   # 1.5.17: sağa kaydır = sanatçı kartından çık
            return self.sanatci_kart_geri()
        if kaynak == 'kuyruk' and dx < 0:   # 1.4.5: sola kaydır = kuyruktan çıkar (çalan şarkı hariç)
            return self.kuyruktan_cikar(i)
        return False

    def calindi_ac_kapa(self):
        self._calindi_acik = not getattr(self, '_calindi_acik', False)
        if self.kaynak == 'kuyruk': self._yenile(('kuyruk',))

    def kuyruktan_cikar(self, i):
        k = self.denetci.kuyruk
        if not 0 <= i < len(k.sarkilar) or (i == k.indeks and not k.calan_silindi): return False
        s = dict(k.sarkilar[i])
        self.denetci.kuyruktan_kaldir(i)
        self._kuyruk_geri = (i, s)
        Clock.unschedule(self._kuyruk_geri_sil); Clock.schedule_once(self._kuyruk_geri_sil, 8)
        self.toast(t('Kuyruktan çıkarıldı · geri almak için ↶'))
        self._yenile(('kuyruk',)); return True

    def _kuyruk_geri_sil(self, *_):
        self._kuyruk_geri = None
        if self.kaynak == 'kuyruk': self._yenile(('kuyruk',))

    def kuyruk_geri_al(self):
        g, self._kuyruk_geri = getattr(self, '_kuyruk_geri', None), None
        if not g: return
        i, s = g; d = self.denetci; k = d.kuyruk
        if d.kuyruga_ekle(dict(s)) is True:
            j = next((x for x in range(len(k.sarkilar) - 1, -1, -1) if k.sarkilar[x].get('url') == s.get('url')), None)
            if j is not None and j != i: d.kuyruk_tasi(j, min(i, len(k.sarkilar) - 1))
            self.toast(t('Geri alındı'))
        self._yenile(('kuyruk',))

    def kart_ekle(self, kaynak, i, siradaki):
        """1.4.5: öneri satırındaki ekle düğmesi: dokun = sıradaki, uzun bas = sona."""
        lst = self._kaynak_liste(kaynak)
        if kaynak == 'calindi': siradaki = False   # 1.5.0: Çalındı satırı düğmesi = Sıradaki'nin SONUNA (FIFO)
        if 0 <= i < len(lst): self.oneri_kuyruga(lst[i], siradaki)

    def oneri_kuyruga(self, s, siradaki):
        r = self.denetci.kuyruga_ekle(dict(s), siradaki)
        b, self._ekle_dugme = getattr(self, '_ekle_dugme', None), None
        if r is True: self.kuyruk_geri_bildirim(b)   # 1.5.0: metin yerine animasyon
        elif r == 'dolu': self.toast(t('Kuyruk dolu (%d şarkı)') % self.denetci.kuyruk.sinir)
        else:   # 1.5.1b: zaten kullanıcı kuyruğunda: ikinci dokunuş = kuyruktan çıkar (aç/kapa)
            k = self.denetci.kuyruk
            j = next((x for x, y in self.denetci.kullanici_sirasi() if y.get('url') == s.get('url')), None)
            if j is not None and self.kuyruktan_cikar(j):
                try: gb.kuyruk_geri(b, self.tk)
                except Exception: traceback.print_exc()
            else: self.toast(t('Zaten kuyrukta'))

    def kart_uzun(self, kaynak, i, deger=''):
        if kaynak == 'hizli':
            self.satir_kuyruga(i); return
        if kaynak in ('arama', 'arama_sayfa'):
            p = self._panel(kaynak)
            if p and 0 <= i < len(p.sonuclar):   # 1.4.8: uzun bas = eylem sayfası (Sıradaki / Listeye; Kuyruğa satırda)
                s = p.sonuclar[i]
                self.eylem_sayfasi(s, [('liste_cal', t('Sıradaki'), lambda: self._ekle_toast(s, True)),
                                       ('kaydet', t('Listeye'), lambda: self.listeye_ekle_sor([s]))])
            return
        if kaynak == 'listeler':
            self._liste_islem(deger); return
        lst = self._kaynak_liste(kaynak)
        if not 0 <= i < len(lst): return
        s = lst[i]
        if kaynak == 'kuyruk':
            eylemler = [('play', t('Çal'), lambda: self.denetci.kuyruk_git(i))]
        else:
            eylemler = [('kuyruk_ok', t('Kuyruğa'), lambda: self._ekle_toast(s)),
                        ('liste_cal', t('Sıradaki'), lambda: self._ekle_toast(s, True))]
        fav = self.depo.favori_mi(s.get('url'))
        eylemler.append(('kalp' if fav else 'kalp_bos', t('Favori'), lambda: (self.depo.favori_degistir(s), self._yenile())))
        eylemler.append(('kaydet', t('Listeye'), lambda: self.listeye_ekle_sor([s])))
        if kaynak == 'kuyruk':
            eylemler.append(('liste_eksi', t('Çıkar'), lambda: self.denetci.kuyruktan_kaldir(i)))
        elif kaynak in ('favoriler', 'gecmis', 'liste'):
            eylemler.append(('sil', t('Kaldır'), lambda: self._kaynaktan_sil(kaynak, i)))
        self.eylem_sayfasi(s, eylemler)

    def _ekle_toast(self, s, siradaki=False):
        self.kuyruk_mesaj(self.denetci.kuyruga_ekle_mesaj(dict(s), siradaki))

    def kuyruk_mesaj(self, m, b=None):
        """1.5.0: başarı = animasyon (tik + rozet nabzı), hata = metin."""
        if m == 'Kuyruğa eklendi': self.kuyruk_geri_bildirim(b)
        else: self.toast(m)

    def kuyruk_geri_bildirim(self, b=None):
        mini = self.root_w.ids.get('mini')
        rozet = mini if (mini is not None and mini.opacity > 0) else self._sekmeler.get('kitaplik')
        try: gb.kuyruk(b, self.tk, rozet)
        except Exception: traceback.print_exc(); self.toast(t('Kuyruğa eklendi'))

    def eylem_sayfasi(self, s, eylemler, baslik=None):
        satir = (len(eylemler) + 4) // 5
        sayfa = Sayfa(konum='alt', yukseklik=dp(96 + 84 * satir))
        if s:
            v = self.kart_verisi(s, '', 0)
            sayfa.panel.add_widget(baslik_lbl(v['baslik'], '16sp', 'beyaz', dp(24)))
            sayfa.panel.add_widget(baslik_lbl(v['alt'] or ' ', '12sp', 'gumus_soluk', dp(18)))
        else:
            sayfa.panel.add_widget(baslik_lbl(baslik or '', '16sp', 'beyaz', dp(42)))
        sayfa.panel.add_widget(self._ikon_izgara(sayfa, eylemler))
        sayfa.panel.add_widget(Widget())
        sayfa.open()
        return sayfa

    def _ikon_izgara(self, sayfa, eylemler):
        from kivy.uix.gridlayout import GridLayout
        g = GridLayout(cols=5, size_hint_y=None, padding=(0, dp(6)))
        g.bind(minimum_height=g.setter('height'))
        for ikon, yazi, fn in eylemler:
            k = BoxLayout(orientation='vertical', size_hint_y=None, height=dp(82))
            ic = Ikon(ad=ikon, alan=dp(52), boyut='26sp', pos_hint={'center_x': .5})
            ic.bind(on_release=lambda w, fn=fn: (sayfa.kapat(), Clock.schedule_once(lambda dt: fn(), .05)))
            k.add_widget(ic)
            et = Label(text=yazi, font_size='11sp', color=hx(TEMA['gumus_soluk']), size_hint_y=None, height=dp(24),
                       halign='center', valign='top', shorten=True, shorten_from='right')
            et.bind(width=lambda w, v: setattr(w, 'text_size', (v, None)))
            k.add_widget(et)
            g.add_widget(k)
        return g

    # ---------- kitaplık ----------
    def liste_goster(self, kaynak):
        if kaynak != getattr(self, '_son_kaynak', None) and 'liste_ara' in self.root_w.ids:
            self._son_kaynak = kaynak; self._tam_veri = []
            self.root_w.ids.liste_ara.text = ''
        self.kaynak = kaynak
        if kaynak != 'liste': self.acik_liste = None
        _ks = str(self.acik_liste or '') if kaynak == 'liste' else ''
        self.sanatci_geri = _ks.startswith(('ks:favoriler:', 'ks:gecmis:'))
        self.sanatci_geri_yazi = (t('Geçmiş') if _ks.startswith('ks:gecmis:') else t('Favoriler')) if self.sanatci_geri else ''
        # 1.5.1b: her alt sekme kendi kaydırma konumunu korur (paylaşılan rv_liste'de sızma vardı)
        anahtar = (kaynak, self.acik_liste if kaynak == 'liste' else None)
        onceki = getattr(self, '_kaydirma_anahtar', None)
        if anahtar != onceki:
            if not hasattr(self, '_kaydirma'): self._kaydirma = {}
            if onceki is not None: self._kaydirma[onceki] = self.root_w.ids.rv_liste.scroll_y
            self._kaydirma_anahtar = anahtar
            hedef = self._kaydirma.get(anahtar, 1.)
            rvl = self.root_w.ids.rv_liste; rvl.scroll_y = hedef
            Clock.schedule_once(lambda dt: setattr(rvl, 'scroll_y', hedef), 0)
        for k, c in self._cipler.items(): c.aktif = (k == kaynak or (kaynak == 'liste' and k == self._liste_geri()))
        rv = self.root_w.ids.rv_liste
        eylem = self.root_w.ids.liste_eylem; eylem.clear_widgets()

        def ek(ikon, fn):
            w = Ikon(ad=ikon, alan=dp(44), boyut='22sp', alfa=.92); w.bind(on_release=lambda *_: fn()); eylem.add_widget(w)
        bos, veri = None, []
        self._duz_veri = None
        if kaynak == 'kuyruk':
            self.liste_baslik = t('Kuyruk')
            # 1.4.6: yalnız kullanıcının eklediği sıradakiler (öneriler ayrı listede, burada görünmez);
            # satırın 'i' değeri gerçek kuyruk indeksidir: dokun/kaydır/çıkar/geri al aynen çalışır
            ku = self.denetci.kullanici_sirasi(); ks = [s for _, s in ku]
            # 1.5.0: yalnız 'Çalındı · N' (katlanır) / Sıradaki. Öneri ve 'Şimdi çalıyor' bölümü yok.
            g = self.denetci.calindi_goster(); calan = self.denetci.calan
            if g:
                acik = getattr(self, '_calindi_acik', False)
                veri.append({'viewclass': 'CalindiBaslik', 'metin': t('Çalındı · {n}', n=len(g)), 'acik': acik, 'height': dp(44)})
                if acik:
                    veri += [dict(self.kart_verisi(s, 'calindi', j), ikon='tekrar', soluk=True, ekle=True) for j, s in enumerate(g)]
            # 1.5.0b: 'Şimdi çalıyor' kartı yok (mini oynatıcıda zaten görünüyor)
            if ks: veri.append({'viewclass': 'BolumBaslik', 'metin': t('Sıradaki'), 'tur': '', 'height': dp(34)})
            veri += [self.kart_verisi(s, 'kuyruk', i, False) for i, s in ku]
            if (veri or calan) and not ks:
                veri.append({'viewclass': 'BilgiSatiri', 'ikon': 'liste', 'height': dp(120),
                             'metin': t('Kuyruk boş — öneriler çalıyor\nUzun basıp ya da + ile şarkı ekleyin.')})
            if getattr(self, '_kuyruk_geri', None): ek('geri_al', self.kuyruk_geri_al)   # 1.4.5
            if len(ks) > 1: ek('tutamac', self.kuyruk_sayfasi)   # 1.4.5: sürükle-bırak ile sırala
            if ks:
                ek('kaydet', lambda: self.liste_kaydet_sor(list(ks)))
                ek('sil', self.kuyruk_temizle_sor)
            bos = (t('Kuyruk boş — öneriler çalıyor\nUzun basıp ya da + ile şarkı ekleyin.') if self.denetci.calan
                   and not self.denetci.liste_modu() else t('Kuyruk boş.\nArayıp bir şarkıya dokunun ya da uzun basıp ekleyin.'))
        elif kaynak in ('favoriler', 'gecmis'):
            # 1.5.16: bir sanatçının listede 2+ şarkısı varsa TEK sanatçı kartı (satırda iki kart, listenin EN ÜSTÜNDE);
            # tek şarkılı sanatçılar normal satır (dokun = doğrudan çalar). Tek geçişte gruplanır.
            self.liste_baslik = t('Favoriler') if kaynak == 'favoriler' else t('Geçmiş')
            self.gosterilen = self.depo.oku(kaynak, [])
            calan = (self.denetci.calan or {}).get('url')
            tum = [self.kart_verisi(s, kaynak, i, s.get('url') == calan) for i, s in enumerate(self.gosterilen)]
            kartlar, tekler = core.sanatci_grupla(self.gosterilen)
            veri = []
            for j in range(0, len(kartlar), 2):
                d = {'viewclass': 'SanatciKartSirasi', 'height': dp(76)}
                for n in (1, 2):   # her anahtar her zaman yazılır: geri dönüşümlü satırda eski kart kalmasın
                    ad, idx = kartlar[j + n - 1] if j + n - 1 < len(kartlar) else ('', [])
                    d['ad%d' % n] = ad; d['alt%d' % n] = t('{n} şarkı', n=len(idx)) if ad else ''
                    d['deger%d' % n] = ('ks:%s:%s' % (kaynak, ad)) if ad else ''
                veri.append(d)
            veri += [tum[i] for i in tekler]
            self._duz_veri = tum   # arama kutusu: kartların içindeki şarkılar da bulunsun (düz liste)
            if self.gosterilen: ek('karistir', lambda: self._karisik_cal(self.gosterilen))
            bos = t('Henüz favori yok.\nÇalarken menüden kalbe dokunun.') if kaynak == 'favoriler' else t('Henüz bir şey dinlenmedi.')
        elif kaynak == 'yerel':
            self.liste_baslik = t('İndirilenler')
            ek('klasor', self.yerel_tara)
            if self.yerel is None:
                self.yerel_tara()
                rv.data = [{'viewclass': 'BilgiSatiri', 'ikon': 'klasor', 'metin': t('Taranıyor…'), 'height': dp(120)}]
                return
            self.gosterilen = self.yerel
            veri = [self.kart_verisi(s, 'yerel', i) for i, s in enumerate(self.yerel)]
            bos = t('Download ve Music klasörlerinde (alt klasörler dahil)\nses dosyası yok ya da izin verilmedi.')
        elif kaynak == 'listeler':
            self.liste_baslik = t('Listeler')
            l = self.depo.calma_listeleri()
            veri = [{'viewclass': 'Kart', 'baslik': ad, 'alt': t('{n} şarkı', n=len(v)), 'sag': I['sag'], 'sag_ikon': True,
                     'ikon': 'liste', 'vurgu': False, 'kaynak': 'listeler', 'i': i, 'deger': ad, 'height': dp(72)}
                    for i, (ad, v) in enumerate(sorted(l.items()))]   # 1.4.5: yalnız kullanıcı listeleri; sanatçılar Geçmiş'te
            ek('arti', self.yeni_liste_sor)   # 1.4.8: boş liste oluştur
            bos = t('Kayıtlı liste yok.\nYeni liste için + simgesine dokunun.')
        elif kaynak == 'liste' and self.acik_liste:
            self.liste_baslik = (self.acik_liste.split(':', 2)[2] if self.acik_liste.startswith('ks:')
                                 else self.acik_liste[8:] if self.acik_liste.startswith('sanatci:') else self.acik_liste)
            self.gosterilen = self._liste_sarkilari(self.acik_liste)
            veri = [self.kart_verisi(s, 'liste', i) for i, s in enumerate(self.gosterilen)]
            # Favoriler/Geçmiş sanatçı kartında sağ üstteki geri oku yok: '‹ Favoriler'/'‹ Geçmiş' düğmesi ve sağa kaydırma geri götürür
            if not self.sanatci_geri:
                ek('geri', lambda: self.liste_goster(self._liste_geri()))
            if self.gosterilen: ek('karistir', lambda: self._karisik_cal(self.gosterilen))
            bos = t('Liste boş.')
        self._tam_veri = veri; self._bos_metin = bos or ''
        self.liste_suz(self.root_w.ids.liste_ara.text if 'liste_ara' in self.root_w.ids else '')

    def liste_suz(self, q=''):
        """Her listede arama: başlık + sanatçı içinde (Türkçe/aksan duyarsız) süz."""
        veri = getattr(self, '_tam_veri', [])
        n = core._norm(q)
        if n and getattr(self, '_duz_veri', None): veri = self._duz_veri   # 1.5.16: arama kartların içine de bakar
        if n:
            veri = [v for v in veri if all(p in core._norm(v.get('baslik', '') + ' ' + v.get('alt', '')) for p in n.split())]
            bos = t('Eşleşme yok.')
        else:
            bos = getattr(self, '_bos_metin', '')
        self.root_w.ids.rv_liste.data = veri or [{'viewclass': 'BilgiSatiri', 'ikon': 'ara' if n else 'liste',
                                                   'metin': bos, 'height': dp(150)}]

    def _yenile(self, kaynaklar=None):
        if self.sekme == 'kitaplik' and (kaynaklar is None or self.kaynak in kaynaklar):
            self.liste_goster(self.kaynak)

    def _karisik_cal(self, lst):
        """Akıllı karışık: liste bitene dek tekrar yok, aynı sanatçı art arda gelmez; sıra kuyrukta kalıcı."""
        if self.denetci.karisik_cal([dict(x) for x in lst]): self.ekrana('oynatici')

    def _kaynaktan_sil(self, kaynak, i):
        if kaynak in ('favoriler', 'gecmis'):
            l = self.depo.oku(kaynak, [])
            if 0 <= i < len(l): l.pop(i); self.depo.yaz(kaynak, l)
        elif kaynak == 'liste' and (self.acik_liste or '').startswith('ks:'):
            # 1.5.16: sanatçı kartı içindeki satır: şarkı KAYNAK listeden (Favoriler/Geçmiş) url ile çıkarılır
            lst = self.gosterilen
            if 0 <= i < len(lst):
                src = self.acik_liste.split(':', 2)[1]; u = lst[i].get('url')
                self.depo.yaz(src, [x for x in self.depo.oku(src, []) if x.get('url') != u])
        elif kaynak == 'liste' and self.acik_liste and not self.acik_liste.startswith('sanatci:'):
            l = self.depo.calma_listeleri().get(self.acik_liste, [])
            if 0 <= i < len(l): l.pop(i); self.depo.calma_listesi_kaydet(self.acik_liste, l)
        self._yenile()

    def _sanatci_kart_acik(self):
        """1.5.17: Favoriler ya da Geçmiş içindeki sanatçı kartı açık mı."""
        return self.root_w.ids.sm.current == 'kitaplik' and self.kaynak == 'liste' and str(self.acik_liste or '').startswith('ks:')

    def sanatci_kart_geri(self):
        """1.5.17: açılmış sanatçı kartından asıl listeye (Favoriler/Geçmiş) dön."""
        if self.kaynak == 'liste' and str(self.acik_liste or '').startswith('ks:'):
            self.liste_goster(self._liste_geri()); return True
        return False

    def _liste_geri(self):
        """Açık liste/sanatçı sayfasından geri: nereden açıldıysa oraya."""
        a = self.acik_liste or ''
        if a.startswith('ks:'): return a.split(':', 2)[1]
        return 'gecmis' if a.startswith('sanatci:') else 'listeler'

    def _liste_sarkilari(self, ad):
        if ad.startswith('ks:'):
            _, src, sad = ad.split(':', 2)
            lst = self.depo.oku(src, [])
            for n_, idx in core.sanatci_grupla(lst, en_az=1)[0]:
                if n_ == sad: return [dict(lst[i]) for i in idx]
            return []
        if ad.startswith('sanatci:'):
            hedef = core._norm(ad[8:])
            return self.depo.sanatci_sarkilari(ad[8:])
        return self.depo.calma_listeleri().get(ad, [])

    def _liste_ac(self, ad):
        if ad.startswith('sanatci:') or ad.startswith('ks:') or ad in self.depo.calma_listeleri():
            self.acik_liste = ad; self.liste_goster('liste')

    def _liste_islem(self, ad):
        sanatci = ad.startswith('sanatci:')
        lst = self._liste_sarkilari(ad)
        if ad.startswith('ks:'):   # 1.5.16: Favoriler/Geçmiş sanatçı kartı: uzun bas
            self.eylem_sayfasi(None, [('play', t('Çal'), lambda: lst and self.denetci.sec_ve_cal([dict(x) for x in lst], 0)),
                                      ('karistir', t('Karışık'), lambda: self._karisik_cal(lst)),
                                      ('kuyruk_ok', t('Kuyruğa'), lambda: [self.denetci.kuyruga_ekle(dict(x)) for x in lst]),
                                      ('liste', t('Aç'), lambda: self._liste_ac(ad))], baslik=ad.split(':', 2)[2])
            return
        if sanatci:   # uzun basma: kendiliğinden çalma yok, yalnızca seçenek
            self.eylem_sayfasi(None, [('play', t('Çal'), lambda: lst and self.denetci.sec_ve_cal([dict(x) for x in lst], 0)),   # 1.4.8: Geçmiş -> mini oynatıcı
                                      ('liste', t('Aç'), lambda: self._liste_ac(ad))])
            return

        def cal():
            if lst: self.denetci.sec_ve_cal([dict(x) for x in lst], 0); self.ekrana('oynatici')

        def sil():
            self.onay_sor(f'“{ad}” silinsin mi?', lambda: (self.depo.calma_listesi_sil(ad), self._yenile()))
        self.eylem_sayfasi(None, [
            ('play', t('Çal'), cal),
            ('karistir', t('Karışık'), lambda: self._karisik_cal(lst)),
            ('kuyruk_ok', t('Kuyruğa'), lambda: [self.denetci.kuyruga_ekle(dict(x)) for x in lst]),
            ('sil', t('Sil'), sil),
        ], baslik=ad)

    def kuyruk_temizle_sor(self):
        def temizle():
            self.denetci.kullanici_kuyrugunu_temizle(); self._yenile()   # 1.4.6: öneriler sürer
        self.onay_sor(t('Kuyruk temizlensin mi?\nÇalan şarkı kalır.'), temizle)

    def onay_sor(self, metin, evet):
        sayfa = Sayfa(konum='alt', yukseklik=dp(190))
        l = Label(text=metin, color=hx(TEMA['beyaz']), font_size='15sp', size_hint_y=None, height=dp(64), halign='center')
        sayfa.panel.add_widget(l)
        satir = BoxLayout(size_hint=(None, None), height=dp(64), spacing=dp(56), pos_hint={'center_x': .5})
        satir.bind(minimum_width=satir.setter('width'))
        for ad, fn in (('kapat', lambda: None), ('tamam', evet)):
            ic = Ikon(ad=ad, alan=dp(56), boyut='28sp')
            ic.bind(on_release=lambda w, fn=fn: (sayfa.kapat(), fn()))
            satir.add_widget(ic)
        sayfa.panel.add_widget(satir)
        sayfa.open()
        return sayfa

    def metin_sor(self, baslik, onay, ipucu=t('Liste adı')):
        sayfa = Sayfa(konum='alt', yukseklik=dp(170))
        sayfa.panel.add_widget(baslik_lbl(baslik, '15sp', 'beyaz', dp(30)))
        kutu = BoxLayout(size_hint_y=None, height=dp(52), padding=(dp(14), 0, dp(6), 0))
        with kutu.canvas.before:
            Color(*hx(TEMA['kart'])); rr = RoundedRectangle(radius=[dp(16)])
        kutu.bind(pos=lambda w, v: setattr(rr, 'pos', v), size=lambda w, v: setattr(rr, 'size', v))
        ti = TextInput(hint_text=ipucu, multiline=False, background_normal='', background_active='',
                       background_color=(0, 0, 0, 0), foreground_color=hx(TEMA['beyaz']),
                       hint_text_color=hx(TEMA['gumus_soluk']), cursor_color=hx(TEMA['gumus']), font_size='16sp',
                       padding=(dp(6), dp(14)))
        ic = Ikon(ad='tamam', alan=dp(44), boyut='24sp', pos_hint={'center_y': .5})

        def tamam(*_):
            if ti.text.strip():
                sayfa.kapat(); onay(ti.text.strip())
        ic.bind(on_release=tamam); ti.bind(on_text_validate=tamam)
        kutu.add_widget(ti); kutu.add_widget(ic)
        sayfa.panel.add_widget(kutu)
        sayfa.panel.add_widget(Widget())
        sayfa.open()
        Clock.schedule_once(lambda dt: setattr(ti, 'focus', True), .3)
        return ti

    def liste_kaydet_sor(self, sarkilar):
        def kaydet(ad):
            self.depo.calma_listesi_kaydet(ad, [dict(x) for x in sarkilar]); self.toast(f'“{ad}” kaydedildi')
        self.metin_sor(t('Yeni liste'), kaydet)

    def yeni_liste_olustur(self, ad):
        """1.4.8: boş liste; aynı adlı liste varsa üzerine yazılmaz."""
        ad = (ad or '').strip()
        if not ad: return False
        if ad in self.depo.calma_listeleri():
            self.toast(f'“{ad}” zaten var'); return False
        self.depo.calma_listesi_kaydet(ad, []); self.toast(t('“{ad}” oluşturuldu', ad=ad))
        if getattr(self, 'kaynak', None) == 'listeler': self.liste_goster('listeler')
        return True

    def yeni_liste_sor(self):
        self.metin_sor(t('Yeni liste'), self.yeni_liste_olustur)

    def listeye_ekle_sor(self, sarkilar):
        sarkilar = [s for s in sarkilar if s]
        if not sarkilar: return
        listeler = self.depo.calma_listeleri()

        def ekle(ad):
            l = self.depo.calma_listeleri().get(ad, [])
            urller = {x.get('url') for x in l}
            l += [dict(x) for x in sarkilar if x.get('url') not in urller]
            self.depo.calma_listesi_kaydet(ad, l)
            try: gb.liste_hap(ad, self.tk, sarkilar[0].get('kapak') if sarkilar else None)   # 1.5.0: hap
            except Exception: traceback.print_exc(); self.toast(t('“{ad}” listesine eklendi', ad=ad))
        secenek = [('arti', t('Yeni liste'), '', lambda: self.metin_sor(t('Yeni liste'), ekle))]
        secenek += [('liste', ad, t('{n} şarkı', n=len(v)), lambda ad=ad: ekle(ad)) for ad, v in sorted(listeler.items())]
        self._satir_sayfasi(t('Listeye ekle'), secenek)

    def _satir_sayfasi(self, baslik, secenekler):
        """secenekler: [(ikon, başlık, alt, fn[, sag_widget, ikon_renk])]"""
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.gridlayout import GridLayout
        sayfa = Sayfa(konum='alt', yukseklik=min(Window.height * .75, dp(70 + 72 * len(secenekler))))
        sayfa.panel.add_widget(baslik_lbl(baslik, '16sp', 'beyaz', dp(30)))
        sv = ScrollView(bar_width=0, do_scroll_x=False)
        g = GridLayout(cols=1, size_hint_y=None); g.bind(minimum_height=g.setter('height'))
        for sec in secenekler:
            ikon, b, alt, fn = sec[:4]
            r = AyarSatiri(ikon=ikon, baslik=b, alt=alt, sag=sec[4] if len(sec) > 4 else None)
            if len(sec) > 5 and sec[5]: r.ikon_renk = sec[5]
            r.eylem = lambda fn=fn: (sayfa.kapat(), Clock.schedule_once(lambda dt: fn(), .05))
            g.add_widget(r)
        sv.add_widget(g); sayfa.panel.add_widget(sv)
        sayfa.open()
        return sayfa

    def yerel_tara(self):
        def is_():
            try: l = core.yerel_dosyalar(ab.muzik_klasorleri())
            except Exception: l = []
            self._yerel_geldi(l)
        threading.Thread(target=is_, daemon=True).start()

    @mainthread
    def _yerel_geldi(self, l):
        self.yerel = l
        if self.kaynak == 'yerel': self.liste_goster('yerel')
        self.ayarlari_ciz()

    # ---------- menü (oynatıcı) ----------
    def menu_ac(self):
        s = self.denetci.calan
        fav = bool(s) and self.depo.favori_mi(s.get('url'))
        a = self.ayar
        return self.eylem_sayfasi(s, [
            ('kalp' if fav else 'kalp_bos', t('Favori'), self.favori_degis),
            ('indir', t('İndir'), self.indir),
            ('liste_cal', t('Kuyruk'), self.kuyruk_sayfasi),
            ('kaydet', t('Listeye'), lambda: self.listeye_ekle_sor([s])),
        ] + ([('gizle', t('Bunu önerme'), lambda: self.onerme_sor(s))] if s else []), baslik=t('Menü'))   # yalnızca şarkıya özgü eylemler; ses/eq/hız/renk/yazı/radyo Ayarlar'da

    # ---------- kuyruk sayfası (sürükle-bırak) ----------
    def kuyruk_sayfasi(self):
        sayfa = Sayfa(konum='alt', yukseklik=Window.height * .78)
        ust = BoxLayout(size_hint_y=None, height=dp(40))
        k = self.denetci.kuyruk
        ust.add_widget(baslik_lbl(t('Kuyruk'), '16sp', 'beyaz', dp(40)))
        kr = Ikon(ad='karistir', alan=dp(36), boyut='18sp', size_hint_x=None, width=dp(40))   # 1.4.6b: karıştır yalnız burada
        self.kuyruk_karistir_ikon = kr
        kr.bind(pos=lambda *_: self._kr_boya(), size=lambda *_: self._kr_boya())
        kr.bind(on_release=lambda w: self.siradakileri_karistir()); ust.add_widget(kr)
        ic = Ikon(ad='sil', alan=dp(40), boyut='20sp', alfa=.92, size_hint_x=None, width=dp(44))
        ic.bind(on_release=lambda w: self.kuyruk_temizle_sor()); ust.add_widget(ic)
        sayfa.panel.add_widget(ust)
        self.sira_gorunum = SiraGorunumu(self)
        sayfa.panel.add_widget(self.sira_gorunum)
        sayfa.bind(on_dismiss=lambda *_: setattr(self, 'sira_gorunum', None))
        sayfa.open(); self.sira_sayfa = sayfa
        return sayfa

    def _sira_yenile(self):
        if self.kuyruk_karisik and len(self.denetci.kullanici_sirasi()) < 2:   # karışacak şey kalmadı -> vurgu söner
            self.kuyruk_karisik = False; self._kr_boya()
        g = getattr(self, 'sira_gorunum', None)
        if g is not None: g.yenile()

    kuyruk_karisik = False

    def _kr_boya(self):
        """1.4.6b: Kuyruk başlığındaki karıştır: etkinken tema rengi + yumuşak zemin."""
        kr = getattr(self, 'kuyruk_karistir_ikon', None)
        if kr is None: return
        ak = self.kuyruk_karisik
        kr.alfa = 1 if ak else .6; kr.color = hx(self.tk['sure'] if ak else self.tk['gumus'], kr.alfa)
        kr.canvas.before.clear()
        if ak:
            from kivy.graphics import Color, RoundedRectangle
            with kr.canvas.before:
                Color(*hx(self.tk['sure'], .18)); RoundedRectangle(pos=(kr.x + dp(2), kr.center_y - dp(16)), size=(dp(36), dp(32)), radius=[dp(16)])

    def siradakileri_karistir(self):
        if self.denetci.siradakileri_karistir():
            self.kuyruk_karisik = True; self._kr_boya(); self.toast(t('Sıradakiler karıştırıldı'))

    def sira_eylem(self, qi):
        k = self.denetci.kuyruk
        if not 0 <= qi < len(k.sarkilar): return
        s = k.sarkilar[qi]
        self.eylem_sayfasi(s, [
            ('siradaki', t('Sıradaki'), lambda: self.denetci.kuyruk_siradaki(qi)),
            ('liste_ekle', t('Sona'), lambda: self.denetci.kuyruk_tasi(qi, max([j for j, _ in self.denetci.kullanici_sirasi()] or [qi]))),
            ('liste_eksi', t('Çıkar'), lambda: self.denetci.kuyruktan_kaldir(qi)),
            ('gizle', t('Önerme'), lambda: self.onerme_sor(s)),
        ])

    # ---------- 'Bunu önerme' ----------
    def onerme_sor(self, s):
        if not s: return
        sn = core.baslik_ayir(s.get('baslik', ''), s.get('kanal', ''))[0]
        e = [('nota', t('Şarkı'), lambda: self.onerme(s, False))]
        if sn: e.append(('sanatci', t('Sanatçı'), lambda: self.onerme(s, True)))
        return self.eylem_sayfasi(None, e, baslik=t('Bunu önerme'))

    def onerme(self, s, sanatci=False):
        self.depo.onerme_ekle(s, sanatci)
        a = self.depo.ayarlar(); self.ayar['onerme'] = a['onerme']; self.ayar['onerme_sanatci'] = a['onerme_sanatci']
        self._oneri_onbellek = {}
        self.toast(t('Artık önerilmeyecek') + (t(' · sanatçı') if sanatci else '')); self._onerme_karo()

    def onerme_geri(self, url=None, sanatci=None):
        self.depo.onerme_kaldir(url, sanatci)
        a = self.depo.ayarlar(); self.ayar['onerme'] = a['onerme']; self.ayar['onerme_sanatci'] = a['onerme_sanatci']
        self._onerme_karo()

    def _onerme_yazi(self):
        n = len(self.ayar.get('onerme') or []) + len(self.ayar.get('onerme_sanatci') or [])
        return t('{n} gizli', n=n) if n else t('Yok')

    def _onerme_karo(self):
        u = getattr(self, '_karolar', {}).get('onerme')
        if u: u.deger_lbl.text = self._onerme_yazi(); u.aktif_yap(False)

    def onerme_sayfasi(self):
        """Ayarlar > Önerme: gizlenen şarkı/sanatçılar; ↶ ile geri al."""
        from kivy.uix.scrollview import ScrollView
        sayfa = Sayfa(konum='alt', yukseklik=Window.height * .6)
        sayfa.panel.add_widget(baslik_lbl(t('Önerilmeyenler'), '16sp', 'beyaz', dp(34)))
        sv = ScrollView(do_scroll_x=False); kol = BoxLayout(orientation='vertical', size_hint_y=None)
        kol.bind(minimum_height=kol.setter('height')); sv.add_widget(kol)
        def doldur():
            kol.clear_widgets()
            ogeler = [('sanatci', x, '', (None, x)) for x in self.ayar.get('onerme_sanatci') or []] + \
                     [('nota',) + tuple(core.baslik_ayir(x['baslik'], x['kanal'])[::-1]) + ((x['url'], None),)
                      for x in self.ayar.get('onerme') or []]
            for ikon, b, alt, (u, sn) in ogeler:
                r = AyarCizgi(ikon, b or (alt or ''), alt if b else '', None,
                              sag=Ikon(ad='geri_al', alan=dp(40), boyut='20sp', alfa=.92, size_hint_x=None, width=dp(44)))
                r.sag_w = r.children[0] if r.children else None
                def geri(*_, u=u, sn=sn): self.onerme_geri(u, sn); doldur()
                for w in r.walk():
                    if isinstance(w, Ikon) and w.ad == 'geri_al': w.bind(on_release=geri)
                kol.add_widget(r)
            if not ogeler:
                l = baslik_lbl(t('Gizlenen yok · Menü ▸ Bunu önerme'), '12sp', 'gumus_soluk', dp(60)); l.halign = 'center'; kol.add_widget(l)
        doldur(); sayfa.panel.add_widget(sv); sayfa.open(); self._onerme_sayfa = sayfa
        return sayfa

    # ---------- ses dengeleme ----------
    def normalize_ayarla(self, v):
        self._ayar_kaydet(normalize=bool(v))
        try: self.denetci.oynatici.normalize_uygula(bool(v))
        except Exception: pass
        n = getattr(self, '_karolar', {}).get('dengele')
        if n: n.deger_lbl.text = t('Açık') if v else t('Kapalı'); n.aktif_yap(bool(v))
        self.toast(t('Ses dengeleme ') + (t('açık') if v else t('kapalı')))

    def tekrar_degis(self):
        if not self.denetci.calan: return   # 1.5.1b: şarkı yokken tekrar düğmesi işlemez
        self.tekrar = not self.tekrar
        self._ayar_kaydet(tekrar=self.tekrar)
        self.toast(t('Tekrar: bu şarkı') if self.tekrar else t('Tekrar kapalı'))

    def favori_degis(self):
        s = self.denetci.calan
        if not s: return
        on = self.depo.favori_degistir(s); self.favoride = bool(on)
        if on:   # 1.5.0: metin yerine kalp animasyonu (yükselir + altınla dolar + nokta patlaması + titreşim)
            try: gb.kalp(self.root_w.ids.get('kalp_ikon'), self.tk)
            except Exception: traceback.print_exc()
        self._yenile()

    INDIR_MIME = {'m4a': 'audio/mp4', 'mp4': 'audio/mp4', 'webm': 'audio/webm', 'opus': 'audio/ogg', 'mp3': 'audio/mpeg'}

    def indir(self):
        """Çalan şarkıyı indir: akış adresi (çalma ile aynı istemci) -> uygulama klasörüne parça parça
        (izin gerekmez, ilerleme gösterilir) -> MediaStore ile Music/Muzik'e (Android 10+ izinsiz)."""
        s = self.denetci.calan
        if not s or s.get('yerel'):
            self.toast(t('İndirilecek çevrimiçi şarkı yok')); return
        if getattr(self, '_indiriliyor', False):
            self.toast(t('İndirme sürüyor…')); return
        self._indiriliyor = True
        self.toast(t('İndiriliyor…'))
        url = s['url']

        def ilerleme(n, toplam):
            m = (t('İndiriliyor %%%d') % int(n * 100 / toplam)) if toplam else (t('İndiriliyor %.1f MB') % (n / 1048576.))
            Clock.schedule_once(lambda dt: setattr(self, 'durum', m), 0)

        def sec():
            akis = core.akis_url(url)
            ad = [x for x in core.akis_secenekleri(url) if str(x[3]) != '18'] or core.akis_secenekleri(url)
            for x in ad:
                if x[0] == akis: return x
            return ad[0] if ad else (akis, core.akis_ua(url, akis), 'm4a', '')

        def is_():
            yol = None
            try:
                for deneme in range(2):
                    akis, ua, ext, _f = sec()
                    ext = ext or 'm4a'
                    ad = core.guvenli_ad(core.temiz_baslik(s.get('baslik', '')) or s.get('baslik', ''))
                    yol = os.path.join(ab.indirme_klasoru(), ad + '.' + ext)
                    try:
                        core.indir_akis(akis, yol, ua, ilerleme); break
                    except urllib.error.HTTPError as e:
                        if e.code in (403, 410) and deneme == 0:
                            core.akis_unut(url); continue   # adres süresi doldu: yeniden çöz, bir kez daha
                        raise
                son = ab.medyaya_kaydet(yol, os.path.basename(yol), self.INDIR_MIME.get(ext, 'audio/mp4'))
                self.toast(t('İndirildi: Music/') + ab.MEDYA_ALT + '/' + os.path.basename(yol) if ab.ANDROID
                           else t('İndirildi: ') + os.path.basename(son or yol))
                self.yerel = None
                Clock.schedule_once(lambda dt: self.ayarlari_ciz(), 0)
            except Exception as e:
                traceback.print_exc(); core.gunluk('indir hata:', e)
                self.toast(core.indir_hata_metni(e))
            finally:
                self._indiriliyor = False
                Clock.schedule_once(lambda dt: setattr(self, 'durum', ''), 0)
        threading.Thread(target=is_, daemon=True).start()

    # ---------- ayarlar ----------
    def _ayar_kaydet(self, **kw):
        self.ayar.update(kw); self.depo.ayar_yaz(**kw)

    def ayarlari_ciz(self):
        v = os.environ.get('MUZIK_AYAR')
        if v in ('X', 'Y', 'Z'): return self._ayar_varyant(v)
        if v != 'eski': return self._ayar_varsayilan()
        g = self.root_w.ids.ayarlar
        g.clear_widgets()
        a = self.ayar
        sw = Anahtar(acik=bool(a['radyo'])); sw.kay = 1 if sw.acik else 0
        sw.bind(on_release=lambda w: self.radyo_ayarla(not self.ayar['radyo']))
        self._radyo_sw = sw
        r = AyarSatiri(ikon='radyo', baslik=t('Radyo modu'), alt=t('Kuyruk bitince benzer şarkılarla sürer'), sag=sw)
        r.eylem = lambda: self.radyo_ayarla(not self.ayar['radyo'])
        g.add_widget(r)
        g.add_widget(TemaSecici(secili=self.tema_adi, kayitli=self.ayar.get('tema', 'M'), sec=self.tema_sec))
        satirlar = [
            ('eq', t('Ekolayzer'), a['eq'], self.eq_sayfasi),
            ('palet', t('Söz rengi'), t('Tema rengi' if a['soz_rengi'] == 'Tema' else a['soz_rengi']), self.renk_sayfasi),
            ('soz', t('Söz yazı tipi'), t(a.get('soz_yazi', VARSAYILAN_SOZ_YAZI)), self.yazi_sayfasi),
            ('istat', t('İstatistikler'), self._istat_ozet(), self.istatistik_sayfasi),
            ('bilgi', t('İpuçlarını göster'), t('7 kart'), self.ipuclari_goster),
            ('gecmis', t('Geçmişi temizle'), t('{n} şarkı', n=len(self.depo.oku('gecmis', []))),
             lambda: self.onay_sor(t('Dinleme geçmişi silinsin mi?'), lambda: (self.depo.yaz('gecmis', []), self.ayarlari_ciz()))),
            ('bilgi', t('Hakkında'), t('F-Music ') + core.__version__ + t(' · YouTube araması · LRCLIB sözleri'), None),
        ]
        for ikon, b, alt, fn in satirlar:
            r = AyarSatiri(ikon=ikon, baslik=b, alt=alt, sag=None if fn else Widget())
            r.eylem = fn
            g.add_widget(r)

    # ---------- Ayarlar yerleşim önizlemeleri (MUZIK_AYAR=X|Y|Z; varsayılanı değiştirmez) ----------
    def _ayar_ogeleri(self):
        a = self.ayar
        return {
            'eq': ('eq', t('Ekolayzer'), a['eq'], self.eq_sayfasi),
            'ses': ('ses_kapali' if a['sessiz'] else 'ses', t('Ses'), t('Kapalı') if a['sessiz'] else f"%{a['ses']}", self.ses_sayfasi),
            'hiz': ('saat', t('Hız'), self.hiz_yazi, self.hiz_sayfasi),
            'renk': ('palet', t('Söz rengi'), t('Tema rengi' if a['soz_rengi'] == 'Tema' else a['soz_rengi']), self.renk_sayfasi),
            'yazi': ('soz', t('Yazı tipi'), t(a.get('soz_yazi', VARSAYILAN_SOZ_YAZI)), self.yazi_sayfasi),
            'uyku': ('uyku', t('Uyku'), self._uyku_yazi(), self.uyku_sayfasi),
            'istat': ('istat', t('İstatistik'), self._istat_ozet(), self.istatistik_sayfasi),
            'ipucu': ('bilgi', t('İpuçları'), t('7 kart'), self.ipuclari_goster),
            'cihaz': ('klasor', t('Cihazdaki müzikler'), t('Download, Music'), self._cihaz_ac),
            'gecmis': ('gecmis', t('Geçmişi temizle'), t('{n} şarkı', n=len(self.depo.oku('gecmis', []))), None),
        }

    def _radyo_anahtar(self):
        sw = Anahtar(acik=bool(self.ayar['radyo'])); sw.kay = 1 if sw.acik else 0
        sw.bind(on_release=lambda w: self.radyo_ayarla(not self.ayar['radyo'])); self._radyo_sw = sw
        return sw

    def _ayar_varsayilan(self):
        """1.4.0: Ayarlar = dolgusuz liste satırları (ikon, ad, küçük soluk alt yazı, sağda ok/anahtar, ince çizgi).
        Özet kartı ve karo ızgarası yok; İstatistikler de sıradan bir satır."""
        g = self.root_w.ids.ayarlar; g.clear_widgets(); g.spacing = 0; g.padding = (0, dp(4))
        o = self._ayar_ogeleri(); a = self.ayar
        self._karolar = {}
        def satir(anahtar, ikon, baslik, deger, eylem, sag=None, aktif=False, cizgi=True):
            r = AyarCizgi(ikon, baslik, deger, eylem, sag=sag, cizgi=cizgi)
            r.aktif_yap(aktif); self._karolar[anahtar] = r; g.add_widget(r); return r
        def anahtar_w(acik, fn):
            sw = Anahtar(acik=bool(acik)); sw.kay = 1 if sw.acik else 0
            sw.bind(on_release=lambda w: fn()); return sw
        import tema as _tm
        isimler = {k: v.get('ad', k) for k, v in _tm.TEMA_VARYANT.items()}
        g.add_widget(AyarBaslik(text=t('GÖRÜNÜM')))
        satir('tema', 'palet', t('Tema'), t(isimler.get(self.tema_adi, self.tema_adi)), self.tema_sayfasi)
        satir('renk', *o['renk'])
        satir('yazi', *o['yazi'])
        g.add_widget(AyarBaslik(text=t('OYNATMA')))
        satir('eq', *o['eq'])   # 1.5.16: Ses / Hız satırları kaldırıldı (hız oynatıcıdaki düğmeden; ses cihaz tuşlarından)
        na = bool(a.get('normalize', True))
        satir('dengele', 'dengele', t('Ses dengesi'), t('Açık') if na else t('Kapalı'),
              lambda: self.normalize_ayarla(not self.ayar.get('normalize', True)),
              sag=anahtar_w(na, lambda: self.normalize_ayarla(not self.ayar.get('normalize', True))), aktif=na)
        r = satir('radyo', 'radyo', t('Radyo'), t('Açık') if a['radyo'] else t('Kapalı'), lambda: self.radyo_ayarla(not self.ayar['radyo']),
                  sag=anahtar_w(a['radyo'], lambda: self.radyo_ayarla(not self.ayar['radyo'])), aktif=a['radyo'])
        self._radyo_sw = r
        satir('uyku', 'uyku', t('Uyku zamanlayıcı'), self._uyku_yazi(), self.uyku_sayfasi, aktif=self.denetci.oynatici.uyku_aktif())
        g.add_widget(AyarBaslik(text=t('DİĞER')))
        satir('istat', 'istat', t('İstatistikler'), self._istat_ozet(), self.istatistik_sayfasi)
        satir('onerme', 'gizle', t('Önerme'), self._onerme_yazi(), self.onerme_sayfasi)
        satir('ipucu', *o['ipucu'])   # 1.5.16: 'Cihazdaki müzikler' satırı kaldırıldı
        satir('gecmis', 'gecmis', t('Geçmişi temizle'), o['gecmis'][2],
              lambda: self.onay_sor(t('Dinleme geçmişi silinsin mi?'), lambda: (self.depo.yaz('gecmis', []), self.ayarlari_ciz())))
        satir('hakkinda', 'bilgi', t('Hakkında'), t('F-Music ') + core.__version__, None, sag=Widget(size_hint_x=None, width=dp(24)), cizgi=False)

    def tema_sayfasi(self):
        """Tema satırı: alt sayfada üç tema örneği; dokununca canlı geçiş (yeniden açma yok)."""
        sayfa = Sayfa(konum='alt', yukseklik=dp(200))
        sayfa.panel.add_widget(baslik_lbl(t('Tema'), '16sp', 'beyaz', dp(30)))
        def sec(ad):
            self.tema_sec(ad)
            for k, w in ts.karolar.items():
                w._ok.text = I['tamam'] if k == ad else ''; w._c1.a = .9 if k == ad else 0
        ts = TemaSecici(secili=self.tema_adi, kayitli=self.ayar.get('tema', 'M'), sec=sec)
        sayfa.panel.add_widget(ts); sayfa.panel.add_widget(Widget())
        sayfa.open(); self._tema_sayfa = sayfa
        return sayfa

    def _radyo_karo(self):
        r = getattr(self, '_karolar', {}).get('radyo')
        if r: r.deger_lbl.text = t('Açık') if self.ayar['radyo'] else t('Kapalı'); r.aktif_yap(self.ayar['radyo'])

    # ---------- uyku zamanlayıcısı ----------
    def _uyku_yazi(self):
        o = self.denetci.oynatici
        if not o.uyku_aktif(): return t('Kapalı')
        k = o.uyku_kalan()
        if o.uyku_sarki_sonu(): return t('Şarkı sonu') + (f' · {core.uyku_yazi(k)}' if k is not None else '')
        return core.uyku_yazi(k) + t(' kaldı')

    def uyku_kur(self, dk):
        self.denetci.oynatici.uyku_kur(dk)
        self.toast(t('Şarkı bitince durur') if dk == 0 else t('{n} dk sonra durur', n=dk)); self._uyku_karo()

    def uyku_iptal(self):
        self.denetci.oynatici.uyku_iptal(); self.toast(t('Uyku kapatıldı')); self._uyku_karo()

    def _uyku_karo(self):
        u = getattr(self, '_karolar', {}).get('uyku')
        if u: u.deger_lbl.text = self._uyku_yazi(); u.aktif_yap(self.denetci.oynatici.uyku_aktif())

    def uyku_sayfasi(self):
        aktif = self.denetci.oynatici.uyku_aktif()
        sayfa = Sayfa(konum='alt', yukseklik=dp(200 if aktif else 150))
        sayfa.panel.add_widget(baslik_lbl(t('Uyku'), '16sp', 'beyaz', dp(30)))
        satir = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(6), padding=(dp(6), 0))
        for dk in core.UYKU_SECENEK + (0,):
            c = HizCip(metin=t('{n} dk', n=dk) if dk else t('Şarkı sonu'))
            if dk == 0: c.size_hint_x = 1.8
            c.bind(on_release=lambda w, dk=dk: (self.uyku_kur(dk), sayfa.kapat()))
            satir.add_widget(c)
        sayfa.panel.add_widget(satir)
        if aktif:
            sayfa.panel.add_widget(AyarCizgi('kapat', t('Zamanlayıcıyı iptal et'), self._uyku_yazi(),
                                             lambda: (self.uyku_iptal(), sayfa.kapat()), cizgi=False))
        sayfa.panel.add_widget(Widget())
        sayfa.open(); self._uyku_sayfa = sayfa
        return sayfa

    def _ayar_varyant(self, v):
        g = self.root_w.ids.ayarlar; g.clear_widgets(); g.spacing = 0
        o = self._ayar_ogeleri()
        tema_sec = lambda: TemaSecici(secili=self.tema_adi, kayitli=self.ayar.get('tema', 'M'), sec=self.tema_sec)
        if v == 'X':
            for bas, ks in ((t('SES'), ('eq',)), (t('GÖRÜNÜM'), ('tema', 'renk', 'yazi')),
                            (t('ÇALMA'), ('radyo', 'uyku')), (t('DİĞER'), ('istat', 'ipucu', 'gecmis'))):
                g.add_widget(AyarBaslik(text=bas))
                for k in ks:
                    if k == 'tema': g.add_widget(tema_sec())
                    elif k == 'radyo': g.add_widget(AyarCizgi(ikon='radyo', baslik=t('Radyo modu'), deger=t('Kuyruk bitince sürer'), sag=self._radyo_anahtar()))
                    else: g.add_widget(AyarCizgi(*o[k]))
        elif v == 'Y':
            g.add_widget(AyarCizgi(ikon='radyo', baslik=t('Radyo modu'), deger='', sag=self._radyo_anahtar(), cizgi=False))
            g.add_widget(tema_sec())
            from kivy.uix.gridlayout import GridLayout
            iz = GridLayout(cols=2, spacing=dp(10), padding=(dp(6), dp(6)), size_hint_y=None)
            iz.bind(minimum_height=iz.setter('height'))
            for k in ('eq', 'renk', 'yazi', 'uyku', 'istat', 'ipucu'): iz.add_widget(AyarKaro(*o[k]))
            g.add_widget(iz)
            for k in ('gecmis',): g.add_widget(AyarCizgi(*o[k]))
        else:
            st = self.depo.istatistik()
            g.add_widget(AyarHero(sure=t(core.sure_kisa(st['bugun_sn'])), seri=st['seri'], sanatci=st['en_sanatci'] or '—',
                                  hafta=t(core.sure_kisa(st['hafta_sn'])), eylem=self.istatistik_sayfasi))
            hz = BoxLayout(size_hint_y=None, height=dp(92), padding=(dp(6), dp(8)), spacing=dp(6))
            for k in ('eq', 'uyku'): hz.add_widget(AyarYuvarlak(*o[k]))
            r = AyarYuvarlak('radyo', t('Radyo'), t('Açık') if self.ayar['radyo'] else t('Kapalı'), lambda: (self.radyo_ayarla(not self.ayar['radyo']), self.ayarlari_ciz()), aktif=self.ayar['radyo'])
            hz.add_widget(r); g.add_widget(hz)
            g.add_widget(tema_sec())
            for k in ('renk', 'yazi', 'ipucu', 'gecmis'): g.add_widget(AyarCizgi(*o[k]))

    def _istat_ozet(self):
        try:
            st = self.depo.istatistik()
            return t('Bugün {a} · {n} gün seri', a=t(core.sure_kisa(st['bugun_sn'])), n=st['seri'])
        except Exception:
            return t('Dinleme özeti')

    def istatistik_sayfasi(self):
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.gridlayout import GridLayout
        self._dinleme_bosalt()
        st = self.depo.istatistik()
        sayfa = Sayfa(konum='alt', yukseklik=Window.height * .9)
        sayfa.panel.add_widget(baslik_lbl(t('İstatistikler'), '16sp', 'beyaz', dp(30)))
        sv = ScrollView(bar_width=0, do_scroll_x=False)
        kutu = BoxLayout(orientation='vertical', size_hint_y=None, spacing=dp(10), padding=(0, dp(4), 0, dp(16)))
        kartlar = []
        g = type('G', (), {'add_widget': lambda _s, w: kartlar.append(w)})()
        bos = '—'
        sira = lambda *ks: kutu.add_widget(self._istat_sira(ks))
        sira(IstatKart(ikon='saat', sayi=t(core.sure_kisa(st['bugun_sn'])), yazi=t('Bugün dinleme süresi')),
             IstatKart(ikon='takvim', sayi=t(core.sure_kisa(st['hafta_sn'])), yazi=t('Bu hafta toplam')))
        sira(IstatKart(ikon='ates', sayi=t('{n} gün', n=st['seri']), yazi=t('Dinleme serisi · üst üste gün'), vurgu=st['seri'] >= 3),
             IstatKart(ikon='gunes', sayi=core.saat_araligi(st['zirve_saat']), yazi=t('En çok dinlediğin saat')))
        sira(IstatKart(ikon='mikrofon', sayi=st['en_sanatci'] or bos, yazi=t('En çok dinlenen sanatçı'),
                       ek=f"{st['en_sanatci_n']} dinleme" if st['en_sanatci_n'] else ''))
        sira(IstatKart(ikon='nota', sayi=st['en_sarki'] or bos, yazi=t('En çok dinlenen şarkı'),
                       ek=' · '.join(x for x in (st['en_sarki_sanatci'], t('{n} dinleme', n=st['en_sarki_n']) if st['en_sarki_n'] else '') if x)))
        sira(IstatKart(ikon='istat', sayi=str(st['toplam']), yazi=t('Toplam çalınan şarkı')),
             IstatKart(ikon='kesif', sayi=str(st['sanatci_sayisi']), yazi=t('Keşfedilen sanatçı')))
        dk = [v / 60 for v in st['gun7']]
        kutu.add_widget(IstatKart(ikon='istat', sayi=t(core.sure_kisa(sum(st['gun7']))), yazi=t('Son 7 gün (dakika)'), genis=True,
                                  cubuk=Cubuklar(degerler=dk, etiketler=[t(core.GUN_KISA[i]) for i in st['gun7_etiket']],
                                                 deger_yazi=[str(int(round(v))) if v >= .5 else '' for v in dk])))
        kutu.add_widget(IstatKart(ikon='saat', sayi='', yazi=t('Saatlere göre dinleme'), genis=True,
                                  cubuk=Cubuklar(degerler=st['saatler'], etiketler=['00', '', '', '', '', '', '06', '', '', '', '', '',
                                                                                   '12', '', '', '', '', '', '18', '', '', '', '', ''],
                                                 isi=True)))
        kutu.height = sum(c.height for c in kutu.children) + dp(10) * (len(kutu.children) - 1) + dp(20)
        sv.add_widget(kutu); sv.scroll_y = 1
        sayfa.panel.add_widget(sv)
        # kartlar sırayla (üstten alta, soldan sağa) solup yukarı kayarak gelir; yalnız bir kez
        kartlar = [w for sat in reversed(kutu.children) for w in (reversed(sat.children) if not isinstance(sat, IstatKart) else [sat])
                   if isinstance(w, IstatKart)]
        for k in kartlar: k.giris = 0.
        sayfa.istat_kartlar = kartlar
        def basla(*_):
            if getattr(sayfa, '_giris_oldu', False): return
            sayfa._giris_oldu = True
            for n, k in enumerate(kartlar):
                k.giris_n += 1
                Clock.schedule_once(lambda dt, k=k: Animation(giris=1., d=self.ISTAT_GIRIS, t=EGRI['yavasla']).start(k),
                                    SURE['ac'] * .4 + n * self.ISTAT_ARA)
        sayfa.open(); basla()
        self._istat_sayfa = sayfa
        return sayfa

    ISTAT_GIRIS = .42     # sn: tek kart girişi
    ISTAT_ARA = .055      # sn: kartlar arası gecikme

    def _istat_sira(self, ks):
        r = BoxLayout(size_hint_y=None, height=max(k.height for k in ks), spacing=dp(10))
        for k in ks: r.add_widget(k)
        return r

    def _cihaz_ac(self):
        self.yerel = None; self.ekrana('kitaplik'); self.liste_goster('yerel')

    def radyo_ayarla(self, v):
        self._ayar_kaydet(radyo=bool(v))
        try: self._radyo_sw.acik = bool(v); self._radyo_karo()
        except Exception: pass
        self.toast(t('Radyo modu ') + (t('açık') if v else t('kapalı')))

    def _isaret(self, secili):
        return Label(font_name='mdi', text=I['tamam'] if secili else '', font_size='20sp', color=hx(TEMA['beyaz']))

    def eq_sayfasi(self):
        """1.4.2: dolgusuz EQ satırları; seçim yerinde yumuşakça değişir ve hemen uygulanır (sayfa açık kalır)."""
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.gridlayout import GridLayout
        sira = list(core.EQ_SIRA)
        sayfa = Sayfa(konum='alt', yukseklik=min(Window.height * .75, dp(70 + 72 * len(sira))))
        sayfa.panel.add_widget(baslik_lbl(t('Ekolayzer'), '16sp', 'beyaz', dp(30)))
        sv = ScrollView(bar_width=0, do_scroll_x=False)
        g = GridLayout(cols=1, size_hint_y=None); g.bind(minimum_height=g.setter('height'))
        satirlar = []
        def sec(ad):
            for r in satirlar: r.secili_yap(r.ad == ad)
            self.eq_sec(ad)   # 1.4.5: sayfa açık kalır; dışarı dokunma/geri ile kapanır
        for i, ad in enumerate(sira):
            r = EqSatiri(ad=ad, secili=(ad == self.ayar['eq']), cizgi=i < len(sira) - 1)
            r.eylem = lambda ad=ad: sec(ad)
            satirlar.append(r); g.add_widget(r)
        sv.add_widget(g); sayfa.panel.add_widget(sv)
        sayfa.eq_satirlar = satirlar
        sayfa.open()
        return sayfa

    def eq_sec(self, ad):
        self._ayar_kaydet(eq=ad)
        ok = self.denetci.oynatici.eq_uygula(ad)
        self.toast('EQ: ' + t(ad) + ('' if ok else t(' (çalınca uygulanır)')))
        self.ayarlari_ciz()

    def _onizleme(self):
        """Canlı önizleme: seçili renk + yazı tipiyle örnek söz satırı."""
        l = Label(markup=True, size_hint_y=None, height=dp(64), halign='center', valign='middle',
                  font_size=TEMA['soz_aktif_boyut'])
        l.bind(width=lambda w, v: setattr(w, 'text_size', (v, None)))
        def ciz(*_):
            l.font_name = yazi_tipi(self.ayar.get('soz_yazi', VARSAYILAN_SOZ_YAZI))
            l.text = self.soz_satiri(t('Gece boyunca şarkımız çalsın'), self.ayar['soz_rengi'], True)
        ciz(); l.ciz = ciz
        return l

    def yazi_sayfasi(self):
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.gridlayout import GridLayout
        sayfa = Sayfa(konum='alt', yukseklik=min(Window.height * .8, dp(130 + 64 * len(YAZI_TIPLERI))))
        sayfa.panel.add_widget(baslik_lbl(t('Yazı'), '16sp', 'beyaz', dp(30)))
        on = self._onizleme(); sayfa.panel.add_widget(on)
        sv = ScrollView(bar_width=0, do_scroll_x=False)
        g = GridLayout(cols=1, size_hint_y=None, spacing=dp(6)); g.bind(minimum_height=g.setter('height'))
        isaretler = {}
        for ad in YAZI_TIPLERI:
            r = AyarSatiri(ikon='soz', baslik=t(ad), alt='', sag=self._isaret(ad == self.ayar.get('soz_yazi')))
            r.ids_baslik_font = yazi_tipi(ad)
            try:
                for w in r.walk():
                    if isinstance(w, Label) and w.text == t(ad): w.font_name = yazi_tipi(ad)
            except Exception: pass
            isaretler[ad] = r
            def sec(ad=ad):
                self.soz_yazi_sec(ad); on.ciz()
                for a2, r2 in isaretler.items():
                    for w in r2.walk():
                        if isinstance(w, Label) and w.font_name == 'mdi' and w.text in ('', I['tamam']):
                            w.text = I['tamam'] if a2 == ad else ''
            r.eylem = sec
            g.add_widget(r)
        sv.add_widget(g); sayfa.panel.add_widget(sv)
        sayfa.open()
        return sayfa

    def soz_yazi_sec(self, ad):
        if ad not in YAZI_TIPLERI: return
        self._ayar_kaydet(soz_yazi=ad); self.soz_font = yazi_tipi(ad); self._soz_i = -2
        try: self.ayarlari_ciz()
        except Exception: pass

    def soz_sar(self, t, en=None):
        """Aktif satırı kelime sınırlarından önceden sar: harf harf renkli (gradyan) markup'ta
        Kivy kelimeyi ortadan bölüyordu ('lon' / 'g enough')."""
        try:
            lbl = self.root_w.ids.soz
            en = en or (lbl.width - dp(16)) * .94
            boyut = sp(float(str(TEMA['soz_aktif_boyut']).rstrip('sp')))
            return soz_sar(t, en, boyut, self.soz_font)
        except Exception:
            return t

    def soz_satiri(self, t, tema_adi, aktif, boyut=None):
        if tema_adi == 'Tema':
            pas, akt = soz_2d()
            if aktif: return '[b][size=' + (boyut or TEMA['soz_aktif_boyut']) + '][color=' + akt + ']' + esc(t) + '[/color][/size][/b]'
            return '[color=' + pas + ']' + esc(t) + '[/color]'
        pal = SOZ_TEMALARI.get(tema_adi, SOZ_TEMALARI['Altın Gümüş'])
        if aktif:
            ic = gradyan_metin(t, pal) if tema_adi in GRADYAN else '[color=' + pal[0].lstrip('#') + ']' + esc(t) + '[/color]'
            return '[b][size=' + (boyut or TEMA['soz_aktif_boyut']) + ']' + ic + '[/size][/b]'
        r = _karis(pal[0], pal[-1], .5) if tema_adi in GRADYAN else pal[0].lstrip('#')
        return '[color=' + r + '73]' + esc(t) + '[/color]'

    def renk_sayfasi(self):
        return self._renk_sayfasi_ic()

    def _renk_sayfasi_ic(self):
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.gridlayout import GridLayout
        sayfa = Sayfa(konum='alt', yukseklik=Window.height * .8)
        sayfa.panel.add_widget(baslik_lbl(t('Söz rengi'), '16sp', 'beyaz', dp(30)))
        on = self._onizleme(); sayfa.panel.add_widget(on)
        sv = ScrollView(bar_width=0, do_scroll_x=False)
        g = GridLayout(cols=1, size_hint_y=None, spacing=dp(6)); g.bind(minimum_height=g.setter('height'))
        isaretler = {}
        for ad, pal in [('Tema', [TEMA['vurgu_altin']])] + list(SOZ_TEMALARI.items()):
            isr = self._isaret(ad == self.ayar['soz_rengi']); isaretler[ad] = isr
            r = AyarSatiri(ikon='palet', baslik=t('Tema rengi' if ad == 'Tema' else ad), alt='', sag=isr)
            r.ikon_renk = hx(pal[0])
            def sec(ad=ad):
                self.soz_rengi_sec(ad); on.ciz()
                for a2, w in isaretler.items(): w.text = I['tamam'] if a2 == ad else ''
            r.eylem = sec
            g.add_widget(r)
        sv.add_widget(g); sayfa.panel.add_widget(sv)
        sayfa.open()
        return sayfa

    def _eski_renk_sayfasi(self):
        return self._satir_sayfasi(t('Söz rengi'), [
            ('palet', t(ad), '', lambda ad=ad: self.soz_rengi_sec(ad), self._isaret(ad == self.ayar['soz_rengi']), hx(pal[0]))
            for ad, pal in SOZ_TEMALARI.items()])

    def soz_rengi_sec(self, ad):
        self._ayar_kaydet(soz_rengi=ad); self._soz_i = -2; self.ayarlari_ciz()

    def ses_sayfasi(self):
        sayfa = Sayfa(konum='alt', yukseklik=dp(150))
        sayfa.panel.add_widget(baslik_lbl(t('Ses'), '16sp', 'beyaz', dp(30)))
        satir = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(8), padding=(dp(6), 0))
        sessiz = Ikon(ad='ses_kapali' if self.ayar['sessiz'] else 'ses', alan=dp(48), boyut='24sp', pos_hint={'center_y': .5})
        cubuk = Ilerleme(sure=100, deger=self.ayar['ses'], height=dp(56))
        yuzde = Label(text=f"%{self.ayar['ses']}", size_hint_x=None, width=dp(48), color=hx(TEMA['gumus_soluk']), font_size='13sp')

        def ses_ayarla(w, v):
            v = int(round(v)); yuzde.text = f'%{v}'
            self._ayar_kaydet(ses=v, sessiz=False); sessiz.ad = 'ses'
            self.denetci.oynatici.ses_ayarla(v, False); self.ayarlari_ciz()

        def sessiz_deg(*_):
            on = not self.ayar['sessiz']; self._ayar_kaydet(sessiz=on)
            sessiz.ad = 'ses_kapali' if on else 'ses'
            self.denetci.oynatici.ses_ayarla(self.ayar['ses'], on); self.ayarlari_ciz()
        cubuk.bind(on_birak=ses_ayarla, oran=lambda w, o: setattr(yuzde, 'text', f'%{int(round(o * 100))}'))
        sessiz.bind(on_release=sessiz_deg)
        satir.add_widget(sessiz); satir.add_widget(cubuk); satir.add_widget(yuzde)
        sayfa.panel.add_widget(satir)
        sayfa.panel.add_widget(Widget())
        sayfa.open()
        return sayfa

    # ---------- arama / ses ----------
    def ara(self, sorgu):
        """Ara sekmesinde ara (testler ve sesli arama için)."""
        self.ekrana('ara')
        p = self.ara_paneli
        p._son_metin = sorgu; p.girdi.text = sorgu; p.ara(sorgu)

    def sesli_ara(self, panel=None):
        """Mikrofon izni yalnızca burada istenir (açılışta değil).
        1.4.3: önce diyalogsuz canlı tanıma (arama çubuğunda tema renginde efekt); olmazsa eski diyalog."""
        panel = panel or self.ara_paneli

        def sonuc(metin):
            Clock.schedule_once(lambda dt: self._ses_sonuc(panel, metin), 0)
        if not ab.ANDROID:
            ab.sesli_arama_baslat(sonuc); return
        eski = getattr(self, '_canli_ses', None)
        if eski is not None: eski.durdur()
        kutu = panel.kutu

        def olay(tur, deger):
            Clock.schedule_once(lambda dt: self._ses_olay(cs, panel, kutu, tur, deger, sonuc), 0)
        cs = ab.CanliSes(olay); self._canli_ses = cs
        kutu.dinle_bas(); cs.baslat()

    def sesli_durdur(self):
        cs = getattr(self, '_canli_ses', None)
        if cs is not None: cs.kullanici = True; cs.durdur()

    def _ses_olay(self, cs, panel, kutu, tur, deger, sonuc):
        if tur == 'rms':
            if not cs.bitti: kutu.ses_seviye(deger)
            return
        if tur == 'kismi':
            if not cs.bitti:
                panel._son_metin = deger; panel.girdi.text = deger   # öneri tetiklemez
            return
        kutu.dinle_bitir()
        if getattr(self, '_canli_ses', None) is cs: self._canli_ses = None
        if tur == 'yedek':
            panel._son_metin = ''; panel.girdi.text = ''
            ab.sesli_arama_baslat(sonuc)               # eski diyalog akışı, değişmeden
        elif deger:
            self._ses_sonuc(panel, deger)
        else:
            panel._son_metin = ''; panel.girdi.text = ''
            if tur == 'son' and not getattr(cs, 'kullanici', False): self._ses_sonuc(panel, None)

    def _ses_sonuc(self, panel, metin):
        if not metin:
            self.toast(t('Ses tanınamadı ya da ses tanıma hizmeti yok')); return
        panel._son_metin = metin; panel.girdi.text = metin; panel.ara(metin)

    # ---------- oynatma ----------
    def oynat_duraklat(self):
        self.denetci.oynat_duraklat()

    def sonraki(self):
        threading.Thread(target=self.denetci.sonraki, daemon=True).start()

    def onceki(self):
        threading.Thread(target=self.denetci.onceki, daemon=True).start()

    def atla(self, sn):
        o = self.denetci.oynatici
        if not o.hazir and not o.yukleniyor():
            return self.git(max(0.0, self.konum + sn))
        # 1.4.6: tek taban. Süren sarma varsa onun hedefi (art arda dokunuşlar birikir), yoksa oynatıcının
        # gerçek konumu (arayüzün tik ile güncellenen, gecikmeli self.konum'u değil); oynatıcıya mutlak hedef gider.
        tut = getattr(self, '_git_tut', None)
        k = o.konum()
        taban = tut[0] if tut and time.monotonic() - tut[1] <= self.GIT_TUT_SN else (k if k == k else self.konum)
        hedef = max(0.0, min(taban + sn, (self.sure or 1e9) - .5))
        self._git_tut = (hedef, time.monotonic())
        o.git(hedef); self.konum = hedef; self.konum_yazi = core.sure_metni(hedef, '0:00'); self.soz_esitle()

    def git(self, sn):
        o = self.denetci.oynatici
        if not o.hazir and not o.yukleniyor():   # geri yüklenmiş, henüz hazırlanmamış: sonraki çalış buradan
            self.denetci.son_konum = max(0.0, float(sn)); self.konum = sn
            self.konum_yazi = core.sure_metni(sn, '0:00'); self.denetci.kaydet(); return
        # Arama birleştirme Java tarafında (MuzikMotor.git: süren aramada yalnız SON hedef saklanır,
        # onSeekComplete'te uygulanır); burada anında iletilir ki sözler hemen hedefe eşitlensin.
        self._git_tut = (float(sn), time.monotonic())
        o.git(sn); self.konum = sn; self.soz_esitle()

    def soz_esitle(self, *a):
        """Sarma / hız / duraklat / sürdür sonrası sözü hemen gerçek konuma eşitle."""
        self._soz_i = -2; self._tik(0)
        Clock.schedule_once(lambda dt: (setattr(self, '_soz_i', -2), self._tik(0)), .25)

    def tema_sec(self, ad):
        """1.4.0: canlı tema geçişi (yeniden açmadan). Eski kare dokuya alınır, renkler bir kez yeniden
        bağlanır, eski kare ~200 ms'de solar. Kare başına maliyet yok (yalnız geçiş anında iş)."""
        if ad == self.tema_adi and ad == self.ayar.get('tema'): return
        t0 = time.perf_counter()
        self._ayar_kaydet(tema=ad); self._tema_parca = [('kaydet', time.perf_counter() - t0)]
        self.tema_uygula_canli(ad)
        self.son_tema_gecis_ms = (time.perf_counter() - t0) * 1000

    # ---- 1.4.0: canlı tema geçişi = yerinde renk ara değerlemesi (anlık görüntü/örtü YOK) ----
    TEMA_SURE = .35

    @staticmethod
    def _renk_agaci():
        """Tüm pencere ağacındaki Color talimatları ve Label'lar; anahtar = sınıf yolu + kardeş sırası
        (yeniden çizilen ayar satırları aynı yapıda olduğundan eşleşir)."""
        from kivy.graphics import Color as _C, Rectangle as _R
        renk, etiket = {}, {}
        def gez(w, yol):
            lbl = isinstance(w, Label)
            from kivy.graphics import InstructionGroup as _IG
            def grup(cv, ci, onek):
                ilk = True
                ch = cv.children
                for ii, ins in enumerate(ch):
                    if isinstance(ins, _C):
                        if lbl and ci == 1 and ilk and not onek:   # Label'ın metin dokusunu boyayan beyaz Color
                            r = next((x for x in ch[ii:] if isinstance(x, _R)), None)
                            etiket[yol] = (w, ins, r, tuple(w.color), w.text, w.texture)
                        else:
                            renk[yol + (ci,) + onek + (ii,)] = (ins, tuple(ins.rgba))
                        if ci == 1: ilk = False
                    elif isinstance(ins, _IG) and getattr(ins, 'children', None):
                        grup(ins, ci, onek + (ii,))
            for ci, cv in enumerate((w.canvas.before, w.canvas, w.canvas.after) if w.canvas else ()):
                if cv is not None: grup(cv, ci, ())
            for k, c in enumerate(reversed(w.children)):
                gez(c, yol + ((type(c).__name__, k),))
        for k, w in enumerate(reversed(Window.children)): gez(w, ((type(w).__name__, k),))
        return renk, etiket

    def tema_uygula_canli(self, ad, solma=None):
        import tema as _tm
        from kivy.graphics import Color as _C, Rectangle as _R
        P = getattr(self, '_tema_parca', None); _t = time.perf_counter()
        def _p(n):
            nonlocal _t
            if P is not None: P.append((n, time.perf_counter() - _t))
            _t = time.perf_counter()
        sure = self.TEMA_SURE if solma is None else solma
        self._tema_bitir()                                    # süren geçiş varsa son karesine atla
        eski_renk, eski_et = self._renk_agaci() if sure else ({}, {})
        eski_cc = tuple(Window.clearcolor)
        eski_grad = getattr(self, '_grad', None)
        _p('kare')
        self.tema_adi = _tm.tema_uygula(ad)
        Window.clearcolor = hx(TEMA['obsidyen'])
        for _e, _s in getattr(self, '_sekmeler', {}).items(): _s.renk = sekme_renk(_e)   # 1.5.5
        self.tk = dict(TEMA)                       # kv bağlı tüm renkler bir kez yeniden değerlenir
        _p('kv')
        if hasattr(self, '_grad'): del self._grad  # gradyan dokusu bir kez yeniden üretilir
        for w in list(getattr(self, '_grad_w', [])):
            try:
                self.derinlik(w)
                if w._grad_rect is not None:
                    w._grad_rect.texture = self._grad   # aynı talimat, yeni doku
                    self._kapla(w._grad_rect, w.size)
            except Exception: pass
        if getattr(self, '_arka_w', None) is not None: self.arka_resim(self._arka_w)
        for w in list(Avatar._canli): w._ciz()
        for rv in (getattr(self.ara_paneli, 'rv', None), getattr(self, 'oneri_rv', None)):
            try: rv and rv.refresh_from_data()
            except Exception: pass
        _p('doku')
        try: self.ayarlari_ciz(); self.root_w.ids.ayarlar.do_layout()
        except Exception as e: core.gunluk('tema ayar ciz', e)
        try:   # 1.5.7: söz renkleri yeni temanın vurgusuyla hemen yeniden çizilsin
            if self.sozler:
                _i = self._soz_i if self._soz_i >= 0 else getattr(self, '_soz_son_m', None)
                if _i is not None and _i >= 0: self._soz_ciz(_i)
        except Exception: pass
        _p('ayar')
        if not sure: return
        yeni_renk, yeni_et = self._renk_agaci()
        R = []                                     # (talimat, eski, yeni) — önceden hesaplı
        for k, (ins, yn) in yeni_renk.items():
            e = eski_renk.get(k)
            if e and e[1] != yn: R.append((ins, e[1], yn)); ins.rgba = e[1]
        E = []                                     # Label: dokuya yeni renk işlenir; Color = eski/yeni oranı (çarpımsal)
        for k, (w, ins, rect, yc, ytx, _) in yeni_et.items():
            e = eski_et.get(k)
            if not e: continue
            ec, etx, edoku = e[3], e[4], e[5]
            degisti = etx != ytx and edoku is not None
            if ec == yc and not degisti: continue
            try: w.texture_update()
            except Exception: pass
            E.append((w, ins, rect, ec, yc, edoku if degisti else None))
        G = []                                     # gradyan: eski doku katmanı aynı geometride solar
        if eski_grad is not None:
            for w in getattr(self, '_grad_w', []):
                r = getattr(w, '_grad_rect', None)
                if r is None: continue
                cv = w.canvas.before; i = cv.indexof(r)
                c2 = _C(1, 1, 1, 1); r2 = _R(texture=eski_grad, pos=r.pos, size=r.size)
                cv.insert(i + 1, c2); cv.insert(i + 2, r2); G.append((cv, c2, r2))
        Window.clearcolor = eski_cc
        self._tema_tw = {'R': R, 'E': E, 'G': G, 'cc': (eski_cc, hx(TEMA['obsidyen'])), 't0': time.perf_counter(),
                         'sure': sure, 'egri': EGRI['standart'], 'ms': []}
        self._tema_kare(0)
        Clock.schedule_interval(self._tema_kare, 0)
        _p('tween')

    def _tema_kare(self, dt, son=False):
        tw = getattr(self, '_tema_tw', None)
        if tw is None: return False
        t0 = time.perf_counter()
        x = 1. if son else min(1., (t0 - tw['t0']) / tw['sure'])
        u = tw['egri'](x); tw['u'] = u
        L = lambda a, b: tuple(a[i] + (b[i] - a[i]) * u for i in range(4))
        for ins, a, b in tw['R']: ins.rgba = L(a, b)
        for w, ins, rect, ec, yc, edoku in tw['E']:
            c = L(ec, yc)
            if edoku is not None and rect is not None:   # değişen metin: içerik karışmaz — yarıda değiş
                if x < .5:
                    rect.texture = edoku; rect.size = edoku.size
                    rect.pos = (int(w.center_x - edoku.width / 2.), int(w.center_y - edoku.height / 2.))
                    ins.rgba = (1, 1, 1, 1 - x * 2)
                    continue
                if rect.texture is not w.texture:
                    rect.texture = w.texture; rect.size = w.texture_size
                    rect.pos = (int(w.center_x - w.texture_size[0] / 2.), int(w.center_y - w.texture_size[1] / 2.))
                ins.rgba = tuple(c[i] / max(yc[i], 1e-3) for i in range(3)) + ((x - .5) * 2 * c[3] / max(yc[3], 1e-3),)
                continue
            ins.rgba = tuple(c[i] / max(yc[i], 1e-3) for i in range(4))
        for cv, c2, r2 in tw['G']: c2.a = 1 - u
        Window.clearcolor = L(*tw['cc'])
        tw['ms'].append((time.perf_counter() - t0) * 1000)
        if x >= 1.:
            for w, ins, rect, ec, yc, edoku in tw['E']:
                ins.rgba = (1, 1, 1, 1)
                if rect is not None and rect.texture is not w.texture:
                    rect.texture = w.texture; rect.size = w.texture_size
            for cv, c2, r2 in tw['G']: cv.remove(c2); cv.remove(r2)
            self.son_tema_kare_ms = tw['ms']; self._tema_tw = None
            Clock.unschedule(self._tema_kare)
            return False

    def _tema_bitir(self):
        if getattr(self, '_tema_tw', None) is not None: self._tema_kare(0, son=True)

    def toast(self, m):
        m = t(m)   # 1.4.8: oynatma/core mesajları da cihaz dilinde
        if ab.ANDROID: ab.toast(m)
        self._durum_yaz(m)

    @mainthread
    def _durum_yaz(self, m):
        self.durum = m
        Clock.unschedule(self._durum_sil)
        Clock.schedule_once(self._durum_sil, 4)

    def _durum_sil(self, *_):
        self.durum = ''

    # ---------- zamanlayıcı (yalnızca arayüz; oynatma mantığı Denetci/Java'da) ----------
    # ---------- dinleme süresi kaydı ----------
    def _dinleme_tik(self, caliyor):
        simdi = time.monotonic()
        son = getattr(self, '_dn_son', None); self._dn_son = simdi
        s = self.denetci.calan
        url = s.get('url') if isinstance(s, dict) else None
        if url != getattr(self, '_dn_url', None):
            self._dinleme_bosalt()
            self._dn_url = url; self._dn_sarki = s
            self._dn_oturum = '%s@%d' % (url, time.time()) if url else None
            return
        if caliyor and url and son is not None:
            self._dn_biriken = getattr(self, '_dn_biriken', 0.0) + min(max(simdi - son, 0), 2.0)
            if self._dn_biriken >= 15: self._dinleme_bosalt()

    def _dinleme_bosalt(self):
        b = getattr(self, '_dn_biriken', 0.0); self._dn_biriken = 0.0
        if b > 0 and getattr(self, '_dn_sarki', None):
            try: self.depo.dinleme_kaydet(self._dn_sarki, b, self._dn_oturum)
            except Exception: traceback.print_exc()

    def _tik(self, dt):
        self._tik_n += 1
        gorunur = self.sekme == 'oynatici' and self.arama_sayfasi is None
        if not gorunur and self._tik_n % 10: return
        o = self.denetci.oynatici
        if self._tik_n % 10 == 0 and o.uyku_aktif():
            o.uyku_tik(); self._uyku_karo()
        if not o.hazir:
            # 1.5.11: hazırlanmamış (geri yüklenmiş, duraklatılmış) oynatıcıda da sözler kayıtlı konuma göre çizilir
            if self.sozler and gorunur and self._soz_zamanli and getattr(self, '_soz_ofs', None) is None:
                i = core.aktif_satir(self.sozler, self.konum + core.SOZ_ONDE * (self.hiz or 1.0))
                if i != self._soz_i: self._soz_i = i; self._soz_ciz(i)
            return
        c = o.caliyor()
        if c != self.caliyor: self.caliyor = c
        self._dinleme_tik(c)
        if c and self.yukleniyor: self.yukleniyor = False
        sure = o.sure()
        if sure > 0 and sure != self.sure:
            self.sure = sure; self.sure_yazi = core.sure_metni(sure, '0:00')
        k = o.konum()   # Android: MediaPlayer.getCurrentPosition() (her çağrıda gerçek; tahmini sayaç yok)
        tut = getattr(self, '_git_tut', None)
        if tut and k == k:
            # Sarma sonrası arama/tamponlama sürerken oynatıcı eski konumu (ya da hedeften önceki anahtar
            # kareyi) bildirebilir: çubuk geri sıçramasın, hedef konumda kalsın.
            if abs(k - tut[0]) < .75 or time.monotonic() - tut[1] > self.GIT_TUT_SN:
                self._git_tut = None
            else:
                k = tut[0]
        if not self.root_w.ids.seek.surukleniyor:
            if k == k and abs(k - self.konum) >= .005:
                self.konum = k
                y = core.sure_metni(k, '0:00')
                if y != self.konum_yazi: self.konum_yazi = y
        if self._tik_n % 3 == 0:
            try: self._nabiz_guncelle(o.tamponda())
            except Exception: pass
        seek = self.root_w.ids.seek
        if seek.surukleniyor and seek.sure:      # sürüklerken sözler hedef konumu önizler (yumuşak kayar)
            k = seek.oran * seek.sure
        if self.sozler and gorunur and self._soz_zamanli and getattr(self, '_soz_ofs', None) is None:
            i = core.aktif_satir(self.sozler, (k if k == k else self.konum) + core.SOZ_ONDE * (self.hiz or 1.0))
            if i != self._soz_i:
                self._soz_i = i
                self._soz_ciz(i)

    @staticmethod
    def _soz_satir_rengi(pal, ad, d):
        """1.5.2: çok renkli paletler satır satır renk değiştiriyordu (Okyanus: mavi/camgöbeği/turkuaz karışık).
        Artık tüm satırlar tek ton (paletin vurgu rengi); soluk satırlar yalnız alfa ile ayrılır.
        'Renkli' bilerek gökkuşağı kalır."""
        if ad == 'Renkli' and len(pal) > 1: return pal[(d + 2) % len(pal)].lstrip('#')
        return pal[2 % len(pal)].lstrip('#')

    def _soz_ciz(self, i, odak=None):
        """Sözleri çiz. odak: kaydırırken ortadaki satır (soluk altın, gösterge ile); her satır [ref=j] ile dokunulabilir."""
        ad = self.ayar['soz_rengi']
        _odak_r = TEMA['vurgu_altin'].lstrip('#')   # 1.5.6: kaydırma odağı tema vurgusunda
        pal = SOZ_TEMALARI.get(ad, SOZ_TEMALARI['Altın Gümüş'])
        _2d = ad == 'Tema'
        if _2d: _pas, _akt = soz_2d(); _odak_r = _akt
        m = i if odak is None else odak
        onceki_m = getattr(self, '_soz_son_m', None)
        self._soz_son_m = m
        parca = []
        for j in range(max(0, m - 3), min(len(self.sozler), m + 6)):
            t = core.soz_temizle(self.sozler[j][1]) or ' '
            if odak is not None and j == odak:   # tek vurgu: ortadaki satır, büyük + soluk altın
                t, boyut = self.soz_sigdir(t)
                parca.append(f'[ref={j}][b][color={_odak_r}][size={boyut}]' + esc(t) + '[/size][/color][/b][/ref]'); continue
            if _2d:
                if odak is None and j == i:
                    t, boyut = self.soz_sigdir(t)
                    parca.append(f'[ref={j}][b][color={_akt}][size={boyut}]' + esc(t) + '[/size][/color][/b][/ref]')
                else:
                    parca.append(f'[ref={j}][color={_pas}]' + esc(t) + '[/color][/ref]')
                continue
            if odak is not None:   # kaydırırken çalan satır dahil diğerleri normal (vurgusuz)
                r = self._soz_satir_rengi(pal, ad, j - i)
                parca.append(f'[ref={j}][color=' + r + ('80' if len(pal) > 1 else TEMA['soz_soluk']) + ']' + esc(t) + '[/color][/ref]'); continue
            boyut = TEMA['soz_aktif_boyut']
            if j == i: t, boyut = self.soz_sigdir(t)
            if False:   # 1.5.5 (1.5.7: yerini 'Tema' / 2d aldı; elle seçilen renk artık uygulanır) temaları: tek renk söz, çalan satır vurgu renginde
                if j == i:
                    parca.append(f'[ref={j}][b][color=' + TEMA['vurgu_altin'].lstrip('#') + '][size=' + boyut + ']' + esc(t) + '[/size][/color][/b][/ref]')
                else:
                    parca.append(f'[ref={j}][color=' + TEMA['beyaz'].lstrip('#') + TEMA['soz_soluk'] + ']' + esc(t) + '[/color][/ref]')
                continue
            if ad in GRADYAN:
                parca.append(f'[ref={j}]' + self.soz_satiri(t, ad, j == i, boyut) + '[/ref]')
                continue
            r = self._soz_satir_rengi(pal, ad, j - i)
            if j == i:
                parca.append(f'[ref={j}][b][color=' + r + '][size=' + boyut + ']' + esc(t) + '[/size][/color][/b][/ref]')
            else:
                parca.append(f'[ref={j}][color=' + r + ('80' if len(pal) > 1 else TEMA['soz_soluk']) + ']' + esc(t) + '[/color][/ref]')
        self.soz_metni = '\n'.join(parca)
        self._soz_odak = odak
        self._soz_anim(onceki_m, m, odak is None)
        Clock.schedule_once(lambda dt: self._gosterge_yerles(), 0)

    def soz_hizala(self, *_):
        """1.5.11 kök neden düzeltmesi: söz bloğu alanın ortasına göre ortalanıyordu; sarılan satırlarla blok
        alandan uzun olunca ÜST satırlar başlığın altında kırpılıyordu (ilk satır görünmüyordu).
        Artık: zamanlı sözde aktif (ya da odak) satır alanın ortasında; şarkı başında (ilk satır öncesi/ilk satırlar)
        ve düz sözde blok ÜSTTEN başlar, ilk satır daima görünür."""
        try: l = self.root_w.ids.soz; a = self.root_w.ids.soz_alani
        except Exception: return
        th = l.texture_size[1]; ah = a.height
        if th <= 0 or ah <= 0: self.soz_hiza = 0; return
        pay = dp(8)
        ust_hiza = (ah - th) / 2 - pay           # bu değerde blok üstü = alan üstü - pay (daha büyüğü üstü kırpar)
        if not self.sozler or not self._soz_zamanli:
            self.soz_hiza = min(0, ust_hiza); return          # düz söz / yer tutucu: sığmıyorsa üstten başla
        m = getattr(self, '_soz_son_m', None)
        kutu = (l.refs.get(str(m)) or [None])[0] if m is not None and m >= 0 else None
        if kutu is None:                                      # ilk satırdan önce: üstten başla
            self.soz_hiza = min(0, ust_hiza); return
        yer = (kutu[1] + kutu[3]) / 2                         # dokuda satır merkezi (üstten)
        self.soz_hiza = min(yer - th / 2, ust_hiza)           # aktif satır ortada; üst kenar asla kırpılmaz

    SOZ_ANIM = .32     # sn: satır geçişi
    def soz_satir_yuksekligi(self):
        return sp(float(str(TEMA['soz_boyut']).rstrip('sp'))) * 1.55

    def _soz_anim(self, onceki, m, takip=True):
        """Pencere 1-2 satır kaydıysa: yeni metin eski yerinden başlayıp yukarı kayar (sıçrama yok);
        büyük atlamada (sarma) kısa bir solma + küçük kayma."""
        Animation.cancel_all(self, 'soz_kayma', 'soz_saydam')
        if onceki is None or onceki == m or not takip or self.ara_acik or self.ara_k > 0:
            self.soz_kayma = 0; self.soz_saydam = 1.; return
        fark = m - onceki
        h = self.soz_satir_yuksekligi()
        if abs(fark) <= 2:
            self.soz_kayma = -fark * h
            Animation(soz_kayma=0, d=self.SOZ_ANIM, t='out_cubic').start(self)
        else:
            self.soz_kayma = -(1 if fark > 0 else -1) * h * .6; self.soz_saydam = .25
            Animation(soz_kayma=0, soz_saydam=1., d=self.SOZ_ANIM * .9, t='out_cubic').start(self)

    SOZ_AKTIF_MIN = 17     # sp: aktif satır tek satıra sığsın diye en fazla bu kadar küçülür
    def soz_sigdir(self, t):
        """Aktif satır -> (metin, boyut). Önce yazı küçültülerek TEK satıra sığdırılır (ayrı bir 'büyük satır'
        gibi görünmesin); yine sığmıyorsa kelime sınırından sarılır."""
        try:
            lbl = self.root_w.ids.soz
            en = (lbl.width - dp(16)) * .94
            if en <= 0: return t, TEMA['soz_aktif_boyut']
            from kivy.core.text import Label as _CL
            b0 = int(float(str(TEMA['soz_aktif_boyut']).rstrip('sp')))
            for b in range(b0, self.SOZ_AKTIF_MIN - 1, -1):
                cl = _CL(font_size=sp(b), font_name=self.soz_font, bold=True)
                if cl.get_extents(t)[0] <= en: return t, '%dsp' % b
            return soz_sar(t, en, sp(self.SOZ_AKTIF_MIN), self.soz_font), '%dsp' % self.SOZ_AKTIF_MIN
        except Exception:
            return t, TEMA['soz_aktif_boyut']

    # ---------- söz kaydırma + satıra dokunarak sarma ----------
    SOZ_SATIR_DP = 44     # bu kadar sürükleme = 1 satır
    _soz_ofs = None; _soz_odak = None; _soz_ham = 0.0
    SOZ_BEKLE = 3.0       # sn: kaydırma bitince otomatik takibe dönüş

    _soz_zamanli = True; _duz_bas = 0

    def soz_kaydirilabilir(self):
        return bool(self.sozler) and len(self.sozler) > 1

    def _duz_ciz(self):
        """Senkronsuz söz: vurgusuz, sabit gösterim (yanlış zamanlamadan iyidir); kaydırılarak okunur."""
        b = max(0, min(len(self.sozler) - 1, int(self._duz_bas)))
        self.soz_metni = '[color=' + TEMA['gumus'].lstrip('#') + 'C0]' + '\n'.join(
            esc(self.soz_sar(core.soz_temizle(t) or ' ')) for _, t in self.sozler[b:b + 9]) + '[/color]'

    def soz_kaydir(self, dy):
        if self.sozler and not self._soz_zamanli:
            self._duz_bas = max(0, min(len(self.sozler) - 1, self._duz_bas + dy / dp(self.SOZ_SATIR_DP)))
            self._duz_ciz(); return
        """dy>0 parmak yukarı: sonraki satırlar. Otomatik takip durur; ortadaki satır göstergeyle vurgulanır."""
        if not self.soz_kaydirilabilir(): return
        Clock.unschedule(self._soz_devam)
        i = max(0, core.aktif_satir(self.sozler, self.konum + core.SOZ_ONDE * (self.hiz or 1.0)))
        if getattr(self, '_soz_ofs', None) is None: self._soz_ofs = 0.0; self._soz_ham = 0.0
        self._soz_ham += dy / dp(self.SOZ_SATIR_DP)
        self._soz_ofs = max(-i, min(len(self.sozler) - 1 - i, self._soz_ham))
        self._soz_ham = self._soz_ofs
        odak = int(round(i + self._soz_ofs))
        if odak != getattr(self, '_soz_odak', None): self._soz_ciz(i, odak)

    def soz_kaydir_bitti(self):
        if getattr(self, '_soz_ofs', None) is None: return
        Clock.unschedule(self._soz_devam)
        Clock.schedule_once(self._soz_devam, self.SOZ_BEKLE)

    def _soz_devam(self, *_):
        self._soz_ofs = None; self._soz_odak = None; self._gosterge_yerles(); self.soz_esitle()

    tut_ses = NumericProperty(1.)   # sözlerde tutma: ses yumuşak kısılır/açılır (çarpan)
    TUT_SONUK = .15; TUT_ACIL = .25
    _soz_tutuyor = False; _tut_caliyordu = False

    def on_tut_ses(self, *_):
        try: self.denetci.oynatici.ses_ayarla(self.ayar['ses'] * self.tut_ses, self.ayar['sessiz'])
        except Exception: pass

    def soz_tut_bas(self):
        """Sözlere basılı tut: ~150 ms'de sesi kısıp duraklat; sözler serbestçe kaydırılır."""
        if self._soz_tutuyor: return
        self._soz_tutuyor = True; self._tut_caliyordu = bool(self.caliyor)
        Clock.unschedule(self._soz_devam)
        if self._soz_ofs is None: self.soz_kaydir(0)   # takibi durdur, ortadaki satır vurgulu
        # 1.4.6: basıldığı anki odak çalan satırsa ve sürüklenmezse bırakınca SARILMAZ (satır başına geri gitmez)
        try: cal_i = core.aktif_satir(self.sozler, self.konum + core.SOZ_ONDE * (self.hiz or 1.0)) if self.sozler else None
        except Exception: cal_i = None
        self._tut_bas_odak = self._soz_odak if self._soz_odak == cal_i else None
        Animation.cancel_all(self, 'tut_ses')
        if self._tut_caliyordu:
            a = Animation(tut_ses=0., d=self.TUT_SONUK, t='out_quad')
            a.bind(on_complete=lambda *_: self._soz_tutuyor and self.denetci.oynatici.duraklat())
            a.start(self)

    def soz_tut_birak(self):
        """Bırak: ortadaki satırın zamanına sar, oradan ~250 ms yumuşak açılışla sürdür."""
        if not self._soz_tutuyor: return
        self._soz_tutuyor = False
        Animation.cancel_all(self, 'tut_ses')
        odak = self._soz_odak
        o = self.denetci.oynatici
        bas_odak, self._tut_bas_odak = getattr(self, '_tut_bas_odak', None), None
        if odak is not None and odak == bas_odak:   # gerçek sürükleme yok: kaldığı yerden sürer
            self._soz_ofs = None; self._soz_odak = None
        elif odak is not None and self.sozler and 0 <= odak < len(self.sozler):
            self._soz_ofs = None; self._soz_odak = None
            self.git(max(0.0, float(self.sozler[odak][0])))
        else:
            self._soz_ofs = None; self._soz_odak = None
        if self._tut_caliyordu:
            self.tut_ses = 0.; o.oynat()
            Animation(tut_ses=1., d=self.TUT_ACIL, t='in_out_quad').start(self)
        else:
            self.tut_ses = 1.
        self._gosterge_yerles(); self.soz_esitle()

    def soz_satira_git(self, j):
        """Satırın zaman damgasına sar; sözler hemen yeniden eşitlenir."""
        if not self.sozler or not self._soz_zamanli or not 0 <= j < len(self.sozler): return False
        Clock.unschedule(self._soz_devam)
        self._soz_ofs = None; self._soz_odak = None
        self.git(max(0.0, float(self.sozler[j][0])))
        self._gosterge_yerles(); self.soz_esitle()
        return True

    def soz_satir_bul(self, x, y):
        """Pencere/ebeveyn koordinatındaki dokunuşun altındaki söz satırı (Label.refs ile) ya da None."""
        try: l = self.root_w.ids.soz
        except Exception: return None
        tw, th = l.texture_size
        tx = x - (l.center_x - tw / 2); ty = th - (y - (l.center_y - th / 2))
        for ref, kutular in l.refs.items():
            for x1, y1, x2, y2 in kutular:
                if y1 - dp(4) <= ty <= y2 + dp(4):
                    try: return int(ref)
                    except Exception: return None
        return None

    def _gosterge_yerles(self):
        """Kaydırırken ortadaki satırın sağında soluk altın ▶ zaman göstergesi."""
        try: g = self.root_w.ids.soz_gosterge; l = self.root_w.ids.soz
        except Exception: return
        odak = getattr(self, '_soz_odak', None)
        if True:   # v1.3.9: hap/▶/zaman göstergesi kaldırıldı (yalnız ortadaki satır soluk altın)
            g.opacity = 0; g.disabled = True; return
        g.zaman = core.sure_metni(self.sozler[odak][0], '0:00')
        tw, th = l.texture_size
        kutu = (l.refs.get(str(odak)) or [None])[0]
        cy = (l.center_y + th / 2 - (kutu[1] + kutu[3]) / 2) if kutu else l.center_y
        g.center_y = cy; g.right = l.parent.right - dp(2)
        g.disabled = False; g.opacity = 1

    def _tus(self, win, key, *a):
        """Geri tuşu (27): açık sayfayı kapat > oynatıcıya dön > uygulamayı arka plana al (müzik sürer)."""
        if key != 27: return False
        from kivy.uix.modalview import ModalView
        for w in list(Window.children):
            if isinstance(w, ModalView):
                (w.kapat if hasattr(w, 'kapat') else w.dismiss)(); return True
        if self.ara_acik:
            self.satir_ara_kapat(); return True
        if self.oneri_k > .5:
            self.oneri_kapat(); return True
        if self.sekme == 'kitaplik' and self.kaynak == 'liste':
            self.liste_goster(self._liste_geri()); return True
        if self.sekme != 'oynatici':
            self.ekrana('oynatici'); return True
        ab.arka_plana_al()
        return True

    def bolum_kaydir(self, yon):
        sira = [k for k, _, _ in KAYNAKLAR]
        k = self._liste_geri() if self.kaynak == 'liste' else self.kaynak
        i = sira.index(k) + yon if k in sira else 0
        if 0 <= i < len(sira):
            self.liste_goster(sira[i])
            try:
                c = self._cipler[sira[i]]; sv = c.parent.parent
                sv.scroll_to(c, padding=dp(20), animate=False)
            except Exception: pass

    def on_pause(self):
        self._dinleme_bosalt()
        self.denetci.kaydet()
        return True  # müzik Java servisinde sürer

    def on_resume(self):
        try:
            o = self.denetci.oynatici
            self.caliyor = o.caliyor()
            if self.denetci.calan: self._sarki_bilgisi(self.denetci.calan)
            self._soz_i = -2; self._tik(0); self._yenile()
        except Exception:
            traceback.print_exc()

    def on_stop(self):
        self.sesli_durdur()
        self._dinleme_bosalt()
        self.denetci.kaydet()
        o = self.denetci.oynatici
        try:
            # Etkinlik kapanırken çalıyorsa servis sürer; çalmıyorsa her şeyi kapat.
            if not (o.caliyor() or o.cozuluyor): o.kapat()
        except Exception: pass


if __name__ == '__main__':
    MuzikApp().run()
