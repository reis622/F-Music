# -*- coding: utf-8 -*-
"""1.5.0: alt metin bildirimleri yerine küçük animasyonlar (beğen / kuyruğa ekle / listeye ekle).
Sistem animasyon ölçeği 0 ise animasyon yok, yalnızca son durum gösterilir. Hata mesajları metin kalır."""
import math, os
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import (Color, Rectangle, RoundedRectangle, Ellipse, PushMatrix, PopMatrix,
                           Translate, Scale, Rotate, InstructionGroup)
from kivy.metrics import dp, sp
from kivy.event import EventDispatcher


from kivy.properties import NumericProperty


class _D(EventDispatcher):
    dy = NumericProperty(0.); olc = NumericProperty(1.); f = NumericProperty(0.); p = NumericProperty(0.); aci = NumericProperty(0.)
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.image import Image
import android_bridge as ab
from tema import hx, I

# kuyruk düğmesi renkleri: kullanıcı seçene kadar None = tema altını (onizleme/kuyruk_renk_*.png)
KUYRUK_RENK = {'dinlen': 'gumus', 'tik': 'altin'}   # 1.5.0: kullanıcı seçimi 1 — gümüş dinlenme, altın tik (tema anahtarları)
SON = []   # testler için: (tür, ayrıntı)


def _kayit(*a):
    SON.append(a); del SON[:-20]


def anim_kapali():
    """Android: Settings.Global ANIMATOR_DURATION_SCALE == 0; masaüstü: MUZIK_ANIM_KAPALI=1."""
    if os.environ.get('MUZIK_ANIM_KAPALI') == '1': return True
    if not ab.ANDROID: return False
    try:
        from jnius import autoclass
        G = autoclass('android.provider.Settings$Global')
        return G.getFloat(ab.aktivite().getContentResolver(), G.ANIMATOR_DURATION_SCALE, 1.0) == 0
    except Exception:
        return False


def haptik():
    """CONFIRM (API 30+), daha eskide VIRTUAL_KEY; masaüstünde sessizce hiçbir şey."""
    if not ab.ANDROID: return False
    try:
        from jnius import autoclass
        HF = autoclass('android.view.HapticFeedbackConstants')
        sabit = HF.CONFIRM if ab._sdk() >= 30 else HF.VIRTUAL_KEY

        @ab.run_on_ui_thread
        def f():
            try: ab.aktivite().getWindow().getDecorView().performHapticFeedback(sabit)
            except Exception: pass
        f(); return True
    except Exception:
        return False


def _altin(tk, a=1.):
    return hx(tk.get('altin', '#C4A46B'), a)


def _acik(rgba, k):
    return tuple(min(1., c + (1 - c) * k) for c in rgba[:3]) + (rgba[3],)


# ---------------- beğen: kalp anında altın dolar + hızla yükselir + yerine oturur (nokta yok) ----------------
def kalp(w, tk, dolu_ad='kalp_dolu', bos_ad='kalp_bos', sure=.27):
    """w: Ikon (font 'mdi'). 1.5.0c: dokunulduğu an tam dolu tema altını; ~0.11 sn'de birkaç dp
    yükselip büyür, ~0.16 sn'de yerine oturur. Kademeli dolum yok."""
    haptik()
    _kayit('kalp', w)
    if anim_kapali() or w is None:
        if w is not None: w.ad = dolu_ad
        return None
    Animation.cancel_all(w)
    eski = getattr(w, '_gb', None)
    if eski: _kalp_temizle(w)
    w.ad = dolu_ad   # 1.5.0c: dolum yok, anında dolu (altın kaplama üstte)
    tex = CoreLabel(text=I.get(dolu_ad, I.get('kalp', '')), font_name='mdi', font_size=w.font_size)
    tex.refresh(); tex = tex.texture
    altin = _altin(tk)
    st = {'dy': 0., 's': 1., 'f': 1.}
    on = InstructionGroup(); on.add(PushMatrix()); tr = Translate(0, 0); on.add(tr)
    sc = Scale(1, 1, 1, origin=w.center); on.add(sc)
    son = InstructionGroup(); dolgu_r = Color(*altin); son.add(dolgu_r)
    rect = Rectangle(size=(0, 0)); son.add(rect); son.add(PopMatrix())
    w.canvas.before.add(on); w.canvas.after.add(son)
    w._gb = (on, son)   # 1.5.0b: altın nokta saçılması kaldırıldı

    def ciz(*_):
        cx, cy = w.center
        tr.xy = (0, st['dy']); sc.origin = (cx, cy); sc.x = sc.y = st['s']
        tw, th = tex.size; f = max(0., min(1., st['f']))
        x0, y0 = cx - tw / 2., cy - th / 2.
        # doku dikey çevrik (Label): alt kısım = v yüksek bölge
        rect.texture = tex.get_region(0, 0, tw, max(1, int(th * f))) if f > 0 else None
        rect.pos = (x0, y0); rect.size = (tw, th * f) if f > 0 else (0, 0)
    ev = Clock.schedule_interval(ciz, 0)

    d = _D(); d.dy = 0.; d.olc = .85; d.f = 1.   # 1.5.0c: ilk karede tam dolu altın; 0.85 -> 1.35 -> 1

    def guncelle(*_):
        st['dy'], st['s'], st['f'] = d.dy, d.olc, d.f
    d.bind(dy=guncelle, olc=guncelle, f=guncelle); guncelle()
    yuk = .11   # 1.5.0c: hızlı yükselme ~110 ms, oturma ~160 ms (toplam 270 ms < 300 ms)
    a = Animation(dy=dp(8), olc=1.35, d=yuk, t='out_quad') + Animation(dy=0, olc=1., d=max(.08, sure - yuk), t='out_back')

    def bitti(*_):
        ev.cancel(); _kalp_temizle(w); w.ad = dolu_ad
    a.bind(on_complete=bitti)
    a.start(d)
    w._gb_anim = (a, d, ev, st, ciz)
    return d


def _kalp_temizle(w):
    g = getattr(w, '_gb', None)
    if not g: return
    on, son = g[0], g[1]
    for c, x in ((w.canvas.before, on), (w.canvas.after, son)):
        try: c.remove(x)
        except Exception: pass
    w._gb = None


# ---------------- kuyruğa ekle (1.5.0 V2): bükük ok gümüş -> altın (150 ms) + kuyruğunda altın + rozeti (250 ms, out_back) ----------------
def _renk(tk, ad):
    """Tema anahtarı ('altin', 'gumus') ya da '#RRGGBB'; boşsa tema altını."""
    if not ad or ad == 'altin': return _altin(tk)
    return hx((tk or {}).get(ad, ad) if not str(ad).startswith('#') else ad)


ROZET_RENK_SURE, ROZET_POP_SURE = .15, .25


def _rozet_temizle(b):
    g = getattr(b, '_gb_rozet', None)
    if not g: return
    try: b.canvas.after.remove(g[0])
    except Exception: pass
    for a in g[1:]:
        try: b.unbind(pos=a, size=a)
        except Exception: pass
    b._gb_rozet = None


def kuyruk_geri(b, tk):
    """1.5.1b: kuyruktan çıkarıldı: rozet kalkar, ok dinlenme rengine döner."""
    _kayit('kuyruk_geri', b)
    if b is None: return
    _rozet_temizle(b)
    try: b.color = tuple(_renk(tk, KUYRUK_RENK.get('dinlen'))[:3]) + (.95,)
    except Exception: pass


def kuyruk(b, tk, rozet=None):
    _kayit('kuyruk', b, rozet)
    haptik()
    kapali = anim_kapali()
    if b is not None:
        _rozet_temizle(b)
        gumus = _renk(tk, KUYRUK_RENK.get('dinlen')); altin = _renk(tk, KUYRUK_RENK.get('tik'))
        b.text = I.get('kuyruk_ok', b.text)   # simge aynı kalır (bükük ok); yalnız renk + rozet değişir
        fs = b.font_size
        tex = CoreLabel(text=I.get('arti', '+'), font_name='mdi', font_size=fs * .42); tex.refresh(); tex = tex.texture
        g = InstructionGroup()
        zc = Color(*hx((tk or {}).get('kart', '#15141D'))); ze = Ellipse(size=(0, 0))
        pc = Color(*altin); pr = Rectangle(texture=tex, size=(0, 0))
        for x in (zc, ze, pc, pr): g.add(x)
        b.canvas.after.add(g)
        d = _D(); d.p = 0. if not kapali else 1.; d.olc = 0. if not kapali else 1.

        def ciz(*_):
            k = max(0., d.olc); cx, cy = b.center
            bx, by = cx - fs * .36, cy + fs * .39   # okun sol-üst kuyruğu
            r = fs * .25 * k; ze.pos = (bx - r, by - r); ze.size = (2 * r, 2 * r)
            tw, th = tex.size; pr.size = (tw * k, th * k); pr.pos = (bx - tw * k / 2., by - th * k / 2.)
            q = max(0., min(1., d.p))
            b.color = tuple(gumus[i] + (altin[i] - gumus[i]) * q for i in range(3)) + (1.,)
        d.bind(p=ciz, olc=ciz); b.bind(pos=ciz, size=ciz); ciz()
        b._gb_rozet = (g, ciz); b._gb_d = d
        if not kapali:
            Animation(p=1., d=ROZET_RENK_SURE, t='linear').start(d)
            Animation(olc=1., d=ROZET_POP_SURE, t='out_back').start(d)
    if kapali:
        return
    if rozet is not None:
        nabiz(rozet, tk)


def nabiz(w, tk):
    """Mini oynatıcı / Kuyruk sekmesinde küçük altın rozet nabzı."""
    if anim_kapali() or w is None or not w.get_root_window(): return
    with w.canvas.after:
        c = Color(*_altin(tk, .95)); e = Ellipse(size=(dp(8), dp(8)))
    g = (c, e)

    d = _D(); d.p = 0.

    def ciz(_a, o, *x):
        k = math.sin(math.pi * o.p)
        r = dp(8) * (1 + .6 * k)
        e.size = (r, r); e.pos = (w.right - dp(16) - r / 2, w.top - dp(14) - r / 2); c.a = .95 * (1 - o.p * .9)
    d.bind(p=lambda *_: ciz(None, d)); w._gb_nabiz = d
    an = Animation(p=1., d=.6, t='out_quad')

    def bit(*_):
        for x in g:
            try: w.canvas.after.remove(x)
            except Exception: pass
    an.bind(on_complete=bit); an.start(d)


# ---------------- listeye ekle: kapak + liste adı + tik hapı, kayar, ~1.5 sn sonra gizlenir ----------------
class ListeHap(FloatLayout):
    pass


def liste_hap(ad, tk, kapak=None, ust=None):
    _kayit('liste', ad)
    haptik()
    ust = ust or Window
    h = FloatLayout(size_hint=(None, None), size=(dp(260), dp(48)))
    with h.canvas.before:
        Color(*hx('#22222A', .97)); bg = RoundedRectangle(radius=[dp(24)])
        Color(*_altin(tk, .5)); kn = RoundedRectangle(radius=[dp(24)])
        Color(*hx('#22222A', .97)); ic = RoundedRectangle(radius=[dp(23)])

    def yer(*_):
        bg.pos = h.pos; bg.size = h.size
        kn.pos = h.pos; kn.size = h.size
        ic.pos = (h.x + dp(1), h.y + dp(1)); ic.size = (h.width - dp(2), h.height - dp(2))
    h.bind(pos=yer, size=yer)
    k = Image(size_hint=(None, None), size=(dp(34), dp(34)), allow_stretch=True, keep_ratio=False)
    if kapak and (str(kapak).startswith('http') is False and os.path.exists(str(kapak))): k.source = kapak
    else: k.color = (0, 0, 0, 0)
    with k.canvas.before:
        Color(*hx('#33333D')); kr = RoundedRectangle(radius=[dp(8)])
    def kyer(*_): kr.pos = k.pos; kr.size = k.size
    k.bind(pos=kyer, size=kyer); kyer()
    nota = Label(text=I.get('nota', ''), font_name='mdi', font_size='18sp', color=_altin(tk),
                 size_hint=(None, None), size=(dp(34), dp(34)))
    yazi = Label(text=ad, color=hx(tk.get('baslik', '#ECE6D8')), font_size='14sp', shorten=True,
                 halign='left', valign='middle', size_hint=(None, None), size=(dp(160), dp(48)))
    yazi.text_size = yazi.size
    tk_ = Label(text=I.get('tamam', ''), font_name='mdi', font_size='20sp', color=_altin(tk),
                size_hint=(None, None), size=(dp(30), dp(48)))
    for x in (k, nota, yazi, tk_): h.add_widget(x)

    def ic_yer(*_):
        k.pos = nota.pos = (h.x + dp(7), h.y + dp(7)); yazi.pos = (h.x + dp(50), h.y)
        tk_.pos = (h.right - dp(40), h.y)
    h.bind(pos=ic_yer, size=ic_yer)
    W, Hh = ust.size if hasattr(ust, 'size') else Window.size
    hedef_y = dp(140)
    h.pos = (W / 2. - h.width / 2., hedef_y if anim_kapali() else -h.height)
    ust.add_widget(h); yer(); ic_yer()

    def kaldir(*_):
        if h.parent: h.parent.remove_widget(h)
    if anim_kapali():
        h.opacity = 1; Clock.schedule_once(kaldir, 1.5); return h
    h.opacity = 0
    gir = Animation(y=hedef_y, opacity=1., d=.25, t='out_cubic')
    cik = Animation(d=1.5) + Animation(y=hedef_y - dp(16), opacity=0., d=.2, t='in_quad')
    gir.bind(on_complete=lambda *_: (cik.bind(on_complete=kaldir), cik.start(h)))
    gir.start(h)
    return h
