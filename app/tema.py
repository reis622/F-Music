# -*- coding: utf-8 -*-
"""Renkler, söz temaları ve ikon kod noktaları (tek yerden ayar)."""


# ===== TEMA (kolay ayar) =====
def hx(h, a=1):
    # 1.5.5: 8 haneli '#RRGGBBAA' de kabul edilir (cam kartlar: alfa, verilen a ile çarpılır)
    h = h.lstrip('#'); ek = int(h[6:8], 16) / 255 if len(h) >= 8 else 1
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a * ek,)


TEMA = {
    'obsidyen': '#0B0C0E',      # ana arka plan
    'obsidyen_ust': '#15171B',  # hafif derinlik (üst gradyan)
    'kart': '#1B1E23',          # liste kartları
    'karo': '#23272E',          # kart içi ikon karosu (biraz açık)
    'sayfa': '#17191E',         # alt/üst sayfalar
    'gumus': '#C9CED6',         # ikon rengi
    'beyaz': '#E6E9EE',         # başlıklar
    'gumus_soluk': '#8A919C',   # ikincil yazı
    'vurgu_hap': '#FFFFFF',     # aktif sekme hapı (düşük opaklıkla)
    'kart_yaricap': 20,         # dp
    'soz_aktif_boyut': '22sp', 'soz_boyut': '17sp', 'soz_soluk': '66',  # pasif satır ~%40
    'ikon_boyut': 64,           # dp, oynat düğmesi
    'ikon_kucuk': 40,           # dp, ±10 sn
    'ikon_bosluk': 18,          # dp
    'alt_bosluk': 28,           # dp, sözler ile denetimler arası
    'pasif': '#5A616B',         # pasif ikon
    'iz': '#2C3037',            # ilerleme izi
    'hata': '#D98C8C',
    'ic_cizgi': '#FFFFFF0A',    # gölge yerine 1px üst iç çizgi
    'sayfa_yaricap': 28, 'cip_yaricap': 14, 'kenar': 20,
    'anim_ac': .28, 'anim_kapa': .22, 'anim_sekme': .20, 'anim_ikon': .16, 'anim_soz': .35,
    'yazi': 'Manrope',          # arayüz yazı tipi
    'baslik': '#ECE6D8', 'sanatci': '#9A9AA0', 'sure': '#C4A46B', 'altin': '#C4A46B',  # şarkı satırı yazıları
    'resim': None, 'acik': False, 'vurgu_altin': '#E6C77F', 'calan_baslik': '#F3E3B8', 'sekme_renk': None,  # 1.5.5
    'obsidyen_orta': None, 'parlama': None,  # isteğe bağlı: 3 duraklı gradyan + üst cam parıltısı
}
_TEMA_TABAN = {k: TEMA[k] for k in ('resim', 'acik', 'vurgu_altin', 'calan_baslik', 'sekme_renk', 'vurgu_hap', 'pasif')}
# Önizleme için tema varyantları (varsayılanı DEĞİŞTİRMEZ; MUZIK_TEMA=A/B/C ile denenir)
TEMA_VARYANT = {
    # 1.5.6: yalnız 10 yeni tema (A–G kaldırıldı; kayıtlı eski tema -> Yıldızlı Gece)
    # 1.5.5: net cam (bulanıklıksız) düz renkler + resimli temalar; kartlar yarı saydam '#RRGGBBAA'
    'H': {'ad': 'Mor Cam', 'obsidyen_ust': '#1A162C', 'obsidyen_orta': None, 'obsidyen': '#0A0B14',
          'parlama': None, 'kart': '#FFFFFF0F', 'karo': '#FFFFFF17', 'sayfa': '#1A162C',
          'beyaz': '#FFFFFF', 'baslik': '#FFFFFF', 'sanatci': '#A6A2BE', 'sure': '#A98BFF', 'altin': '#A98BFF',
          'gumus': '#ECEEF3', 'gumus_soluk': '#A6A2BE', 'iz': '#FFFFFF1C', 'pasif': '#A6A2BE', 'yazi': 'Manrope',
          'vurgu_altin': '#A98BFF', 'calan_baslik': '#A98BFF'},
    'I': {'ad': 'Lacivert Cam', 'obsidyen_ust': '#0E203C', 'obsidyen_orta': None, 'obsidyen': '#060C1A',
          'parlama': None, 'kart': '#FFFFFF0F', 'karo': '#FFFFFF17', 'sayfa': '#0E203C',
          'beyaz': '#FFFFFF', 'baslik': '#FFFFFF', 'sanatci': '#93A6C8', 'sure': '#5B9BFF', 'altin': '#5B9BFF',
          'gumus': '#ECEEF3', 'gumus_soluk': '#93A6C8', 'iz': '#FFFFFF1C', 'pasif': '#93A6C8', 'yazi': 'Manrope',
          'vurgu_altin': '#5B9BFF', 'calan_baslik': '#5B9BFF'},
    'J': {'ad': 'Zümrüt Cam', 'obsidyen_ust': '#0A2C26', 'obsidyen_orta': None, 'obsidyen': '#051210',
          'parlama': None, 'kart': '#FFFFFF0F', 'karo': '#FFFFFF17', 'sayfa': '#0A2C26',
          'beyaz': '#FFFFFF', 'baslik': '#FFFFFF', 'sanatci': '#8FB5A8', 'sure': '#4FD1A5', 'altin': '#4FD1A5',
          'gumus': '#ECEEF3', 'gumus_soluk': '#8FB5A8', 'iz': '#FFFFFF1C', 'pasif': '#8FB5A8', 'yazi': 'Manrope',
          'vurgu_altin': '#4FD1A5', 'calan_baslik': '#4FD1A5'},
    'K': {'ad': 'Bordo Cam', 'obsidyen_ust': '#320E1C', 'obsidyen_orta': None, 'obsidyen': '#14060C',
          'parlama': None, 'kart': '#FFFFFF0F', 'karo': '#FFFFFF17', 'sayfa': '#320E1C',
          'beyaz': '#FFFFFF', 'baslik': '#FFFFFF', 'sanatci': '#C29BA5', 'sure': '#FF5C7A', 'altin': '#FF5C7A',
          'gumus': '#ECEEF3', 'gumus_soluk': '#C29BA5', 'iz': '#FFFFFF1C', 'pasif': '#C29BA5', 'yazi': 'Manrope',
          'vurgu_altin': '#FF5C7A', 'calan_baslik': '#FF5C7A'},
    'L': {'ad': 'Grafit Cam', 'obsidyen_ust': '#222226', 'obsidyen_orta': None, 'obsidyen': '#0A0A0C',
          'parlama': None, 'kart': '#FFFFFF0F', 'karo': '#FFFFFF17', 'sayfa': '#222226',
          'beyaz': '#FFFFFF', 'baslik': '#FFFFFF', 'sanatci': '#A3A7AF', 'sure': '#D8DCE3', 'altin': '#D8DCE3',
          'gumus': '#ECEEF3', 'gumus_soluk': '#A3A7AF', 'iz': '#FFFFFF1C', 'pasif': '#A3A7AF', 'yazi': 'Manrope',
          'vurgu_altin': '#D8DCE3', 'calan_baslik': '#D8DCE3'},
    'M': {'ad': 'Yıldızlı Gece', 'resim': 'yildiz.jpg', 'acik': False, 'obsidyen_ust': '#05060B', 'obsidyen_orta': None, 'obsidyen': '#05060B',
          'parlama': None, 'kart': '#FFFFFF0C', 'karo': '#FFFFFF12', 'sayfa': '#0B0D16F2',
          'beyaz': '#F0F2FA', 'baslik': '#F0F2FA', 'sanatci': '#8C91A5', 'sure': '#AABEFF', 'altin': '#AABEFF',
          'gumus': '#B4B9CD', 'gumus_soluk': '#8C91A5', 'iz': '#FFFFFF14', 'pasif': '#8C91A5', 'yazi': 'Manrope',
          'vurgu_altin': '#AABEFF', 'calan_baslik': '#AABEFF', 'sekme_renk': None},
    'N': {'ad': 'Gün Batımı', 'resim': 'gunbatimi.jpg', 'acik': False, 'obsidyen_ust': '#3F184A', 'obsidyen_orta': None, 'obsidyen': '#5A242F',
          'parlama': None, 'kart': '#FFFFFF1A', 'karo': '#FFFFFF1E', 'sayfa': '#2A1230F2',
          'beyaz': '#F6F0F6', 'baslik': '#F6F0F6', 'sanatci': '#D2BECD', 'sure': '#FFC478', 'altin': '#FFC478',
          'gumus': '#E1D2DE', 'gumus_soluk': '#D2BECD', 'iz': '#FFFFFF1E', 'pasif': '#D2BECD', 'yazi': 'Manrope',
          'vurgu_altin': '#FFC478', 'calan_baslik': '#FFC478', 'sekme_renk': None},
    'O': {'ad': 'Sisli Zemin', 'resim': 'sisli.jpg', 'acik': False, 'obsidyen_ust': '#090B0F', 'obsidyen_orta': None, 'obsidyen': '#2B3441',
          'parlama': None, 'kart': '#FFFFFF0E', 'karo': '#FFFFFF14', 'sayfa': '#10141CF2',
          'beyaz': '#ECF0F6', 'baslik': '#ECF0F6', 'sanatci': '#B0B8C6', 'sure': '#9EC4FF', 'altin': '#9EC4FF',
          'gumus': '#AFB9C8', 'gumus_soluk': '#B0B8C6', 'iz': '#FFFFFF16', 'pasif': '#B0B8C6', 'yazi': 'Manrope',
          'vurgu_altin': '#9EC4FF', 'calan_baslik': '#9EC4FF', 'sekme_renk': None, 'soz_pasif_alfa': 'b4'},
    'P': {'ad': 'Kırmızı Mavi Işık', 'resim': 'kirmizimavi.jpg', 'acik': False, 'obsidyen_ust': '#172030', 'obsidyen_orta': None, 'obsidyen': '#040204',
          'parlama': None, 'kart': '#FFFFFF0E', 'karo': '#FFFFFF14', 'sayfa': '#120E18F2',
          'beyaz': '#F0ECF4', 'baslik': '#F0ECF4', 'sanatci': '#968CA0', 'sure': '#F06E96', 'altin': '#F06E96',
          'gumus': '#B9AFC3', 'gumus_soluk': '#968CA0', 'iz': '#FFFFFF16', 'pasif': '#968CA0', 'yazi': 'Manrope',
          'vurgu_altin': '#F06E96', 'calan_baslik': '#F06E96', 'sekme_renk': None},
    'Q': {'ad': 'Gümüş Bokeh', 'resim': 'bokeh.jpg', 'acik': True, 'obsidyen_ust': '#9BA3AE', 'obsidyen_orta': None, 'obsidyen': '#C5CBD5',
          'parlama': None, 'kart': '#FFFFFF5F', 'karo': '#FFFFFF78', 'sayfa': '#F2F1EEF5',
          'beyaz': '#181B24', 'baslik': '#181B24', 'sanatci': '#2A303C', 'sure': '#3A2404', 'altin': '#3A2404',
          'gumus': '#323744', 'gumus_soluk': '#2A303C', 'iz': '#282D3C28', 'pasif': '#2A303C', 'yazi': 'Manrope',
          'vurgu_altin': '#3A2404', 'calan_baslik': '#3A2404', 'sekme_renk': {'oynatici': '#3A2404', 'ara': '#1E222C', 'kitaplik': '#1E222C', 'ayar': '#1E222C'}, 'vurgu_hap': '#000000', 'soz_pasif_alfa': 'e8'},
}
VARSAYILAN_TEMA = 'M'   # Yıldızlı Gece


def sekme_renk(ekran):
    return (TEMA.get('sekme_renk') or SEKME_RENK).get(ekran, TEMA['gumus'])


def tema_uygula(ad):
    """Varyantı TEMA'ya yazar (kv yüklenmeden önce çağrılmalı). Bilinmeyen ad -> varsayılan."""
    ad = ad if ad in TEMA_VARYANT else VARSAYILAN_TEMA
    TEMA.update(_TEMA_TABAN)   # 1.5.5: önceki temanın resim/açık/vurgu anahtarları kalmasın
    TEMA.update({k: v for k, v in TEMA_VARYANT[ad].items() if k != 'ad'}); return ad


import os as _os
tema_uygula(_os.environ.get('MUZIK_TEMA', VARSAYILAN_TEMA))
# Söz rengi temaları: renk listesi satırlara akar; tek renkte aktif satır parlak, diğerleri soluk.
SOZ_TEMALARI = {
    'Altın Gümüş': ['#E6C77F', '#D4D8DF'],   # varsayılan: aktif satır harf harf altından gümüşe akar
    'Gül Altın': ['#F1C6B3', '#D8B4A0'],
    'İnci': ['#F4F1EA', '#D9DEE6'],
    'Antik Altın': ['#D4B26A', '#B8A07A'],
    'Gümüş': ['#C0C0C8'],
    'Düz Beyaz': ['#FFFFFF'],
    'Platin': ['#E5E4E2'],
    'Renkli': ['#FF6B9D', '#C77DFF', '#7B9CFF', '#4CC9F0', '#5EEAD4', '#FFD166', '#FF9E6D'],
    'Şampanya Altın': ['#F7E7CE', '#E8C98A'],
    'Buz Mavisi': ['#BFEFFF', '#A5F2F3'],
    'Neon Mor': ['#B026FF', '#D17BFF'],
    'Zümrüt Yeşil': ['#50C878', '#2ECC71'],
    'Gün Batımı': ['#FF8C42', '#FF6F61', '#FF5E8A', '#F15BB5'],
    'Okyanus': ['#1E90FF', '#00B4D8', '#48CAE4', '#40E0D0'],
    'Lav': ['#FF2E2E', '#FF4D1C', '#FF7A00', '#FFA41B'],
    'Gece Mavisi': ['#3A5BA0', '#4A6FC9', '#6C8EEF'],
}
# Harf harf geçişli (gradyan) temalar; diğerleri satır satır akar.
GRADYAN = {'Altın Gümüş', 'Gül Altın', 'İnci', 'Antik Altın'}
# Söz yazı tipleri (assets/fonts, SIL OFL 1.1) — ad: dosya
# 1.5.2: değişken yazı tipleri Kivy'de varsayılan (ince: Manrope 200 / Quicksand 300) ağırlıkta çiziliyordu = 'buğulu'.
# fontTools ile sabitlenmiş Medium 500 / Bold 700 kopyaları kullanılır.
# 1.5.5: söz yazı tipi seçicisi yalnız 10 yeni yazı tipini listeler (hepsi ticari kullanıma açık, OFL)
YAZI_TIPLERI = {'Montserrat': 'Montserrat-Medium.ttf', 'Raleway': 'Raleway-Medium.ttf', 'Caveat': 'Caveat.ttf',
                'Cormorant': 'Cormorant-Medium.ttf', 'Josefin Sans': 'JosefinSans.ttf', 'Nunito': 'Nunito-Semibold.ttf',
                'Space Mono': 'SpaceMono.ttf', 'Great Vibes': 'GreatVibes.ttf',
                'Playfair Display': 'PlayfairDisplay.ttf'}
VARSAYILAN_SOZ_YAZI = 'Montserrat'
# Arayüz yazı tipi (Roboto adı üzerine kaydedilir; söz seçicisinden bağımsız)
ARAYUZ_YAZI = {'Manrope': 'Manrope-Medium.ttf', 'Quicksand': 'Quicksand-Medium.ttf'}
YAZI_KALIN = {'Manrope-Medium.ttf': 'Manrope-Bold.ttf', 'Quicksand-Medium.ttf': 'Quicksand-Bold.ttf',
              'PlayfairDisplay.ttf': 'PlayfairDisplay-Bold.ttf', 'Montserrat-Medium.ttf': 'Montserrat-Bold.ttf',
              'Raleway-Medium.ttf': 'Raleway-Bold.ttf', 'Caveat.ttf': 'Caveat-Bold.ttf', 'Cormorant-Medium.ttf': 'Cormorant-Bold.ttf',
              'JosefinSans.ttf': 'JosefinSans-Bold.ttf', 'Nunito-Semibold.ttf': 'Nunito-Black.ttf',
              'SpaceMono.ttf': 'SpaceMono-Bold.ttf'}
HIZLAR = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
# 1.4.0: Phosphor Icons (MIT, assets/phosphor.ttf): light; '<ad>_dolu' = fill (yalnız etkin durumlar)
from ikon_kod import HAFIF as _HAFIF
I = {k: chr(v) for k, v in _HAFIF.items()}
I.update({k + '_dolu': chr(0xF0000 + v) for k, v in _HAFIF.items()})
I['kalp'] = I['kalp_dolu']   # dolu kalp = favoride (etkin durum)
SEKMELER = [('oynatici', 'ev', 'Çalan'), ('ara', 'ara', 'Ara'), ('kitaplik', 'liste', 'Kitaplık'),
            ('ayar', 'ayar', 'Ayarlar')]
# Sekme renkleri: işleve göre, obsidyenle uyumlu, göz almayan (düşük doygunluk) tonlar.
SEKME_RENK = {'oynatici': '#B0646E',   # soluk lal / koyu kırmızı (çalan)
              'ara': '#6B9BA3',        # soluk camgöbeği-mavi (arama)
              'kitaplik': '#C4A46B',   # soluk kehribar-altın (listeler)
              'ayar': '#8F88B3'}       # soluk menekşe-arduvaz (ayarlar)
KAYNAKLAR = [('kuyruk', 'sira_no', 'Kuyruk'), ('favoriler', 'kalp_bos', 'Favoriler'),
             ('gecmis', 'gecmis', 'Geçmiş'), ('yerel', 'indir', 'İndirilenler'), ('listeler', 'disk', 'Listeler')]
