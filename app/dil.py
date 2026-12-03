# -*- coding: utf-8 -*-
"""1.4.8: Cihaz diline göre arayüz dili (tr / en).

Kaynak metinler Türkçe yazılır; t('Türkçe metin') İngilizce cihazda karşılığını döndürür.
Dil: Android'de Locale.getDefault(); masaüstünde MUZIK_DIL > LANGUAGE/LC_ALL/LC_MESSAGES/LANG > locale.
Türkçe = tr*, diğer her dil = İngilizce. Dil belirtmeyen C/POSIX ortamı (testler) Türkçe kalır.
"""
import os, re


def _kod_coz(kod):
    """'tr_TR.UTF-8' / 'tr-TR' / 'de' -> 'tr' / 'en'; dil bilgisi yoksa None."""
    k = (kod or '').strip().split(':')[0].split('.')[0].replace('-', '_').lower()
    if not k or k in ('c', 'posix'): return None
    return 'tr' if k.startswith('tr') else 'en'


def _android_dili():
    try:
        from jnius import autoclass
        return str(autoclass('java.util.Locale').getDefault().getLanguage())
    except Exception:
        return None


def cihaz_dili():
    zorla = _kod_coz(os.environ.get('MUZIK_DIL'))
    if zorla: return zorla
    if 'ANDROID_ARGUMENT' in os.environ or 'ANDROID_PRIVATE' in os.environ:
        return _kod_coz(_android_dili()) or 'tr'
    for d in ('LANGUAGE', 'LC_ALL', 'LC_MESSAGES', 'LANG'):
        k = _kod_coz(os.environ.get(d))
        if k: return k
    try:
        import locale
        k = _kod_coz((locale.getlocale()[0] or ''))
        if k: return k
    except Exception:
        pass
    return 'tr'


DIL = cihaz_dili()

EN = {
    # sekmeler / kaynaklar
    'Çalan': 'Playing', 'Ara': 'Search', 'Kitaplık': 'Library', 'Ayarlar': 'Settings',
    'Kuyruk': 'Queue', 'Favoriler': 'Favorites', 'Geçmiş': 'History', 'İndirilenler': 'Downloads', 'Listeler': 'Playlists',
    # genel
    'Daha fazla öneri yükleniyor…': 'Loading more picks…', 'İstatistikler': 'Statistics', 'İstatistik': 'Stats',
    '0 dk': '0 min', '{n} dk': '{n} min', '{n} gün': '{n} days', '{n} şarkı': '{n} songs', '{n} dinleme': '{n} plays',
    '{n} gizli': '{n} hidden', '{n} dinleme · {m} şarkı': '{n} plays · {m} songs',
    'Bugün dinleme süresi': 'Listened today', 'Dinleme serisi': 'Streak', 'Bu hafta': 'This week',
    'En çok · {n} dinleme': 'Top · {n} plays', 'En çok dinlenen': 'Most played', 'Açık': 'On', 'Kapalı': 'Off',
    'açık': 'on', 'kapalı': 'off', 'Yok': 'None',
    # ipuçları
    'OYNATICI': 'PLAYER', 'SÖZLER': 'LYRICS', 'KUYRUK': 'QUEUE', 'ÖNERİLER': 'PICKS', 'AYARLAR': 'SETTINGS',
    'GEZİNME': 'NAVIGATION', 'GÖRÜNÜM': 'DISPLAY', 'OYNATMA': 'PLAYBACK', 'ÇALMA': 'PLAYBACK', 'DİĞER': 'OTHER', 'SES': 'SOUND',
    'Büyüteç · sözlerin yerinde arama': 'Magnifier · search in place', 'Parıltı simgesi · Senin için': 'Sparkle · For you',
    'Satıra dokun · o satıra atla': 'Tap a line · jump to it', 'Basılı tut, sürükle · bırakınca o satırdan sürer': 'Hold, drag · release to play from there',
    'Üç nokta › Kuyruk': 'Three dots › Queue', 'Sürükle-bırak · sırala': 'Drag & drop · reorder', 'Satırı kaydır · çıkar': 'Swipe a row · remove',
    'Üç nokta › Bunu önerme': "Three dots › Don't suggest", 'Akıllı karışık': 'Smart shuffle',
    'Ses dengesi': 'Normalize', 'Çalma hızı': 'Speed', 'Uyku zamanlayıcı': 'Sleep timer',
    'Sola/sağa kaydır · sekmeler': 'Swipe left/right · tabs', 'Aramada sanatçıya dokun · sayfası': 'Tap an artist in search · their page',
    'Tema anında değişir · yeniden açmadan': 'Theme changes instantly',
    'Dokun · sonraki': 'Tap · next', 'Dokun · kapat': 'Tap · close',
    # kuyruk / öneri
    ' · öneri': ' · pick', 'öneri': 'pick', 'Sıradaki': 'Up next', 'Kuyruk boş — öneriler çalıyor': 'Queue empty — playing picks',
    'Kuyruk bitince öneriler kaldığı yerden sürer': 'Picks resume when the queue ends',
    'Son aramalar': 'Recent searches', 'Son çalınanlar': 'Recently played', 'Temizle': 'Clear', 'Tema rengi': 'Theme colour',
    'Şarkı ya da sanatçı yazın.\nSonuca dokunun: hemen çalar\nUzun basın ya da kaydırın: kuyruğa ekler':
        'Type a song or artist.\nTap a result: play now\nLong-press or swipe: add to queue',
    'Aranıyor…': 'Searching…', 'Bağlantı yok ya da arama yapılamadı.\nİnternetinizi kontrol edip tekrar deneyin.':
        'No connection or search failed.\nCheck your internet and try again.',
    'Bağlantı yok ya da arama yapılamadı': 'No connection or search failed', 'Sonuç bulunamadı': 'No results',
    'SANATÇILAR': 'ARTISTS', 'ŞARKILAR': 'SONGS', 'Senin için': 'For you', 'Benzer şarkılar aranıyor…': 'Finding similar songs…',
    '{n} şarkı · {sn}, benzer tarzlar ve popülerler': '{n} songs · {sn}, similar styles & hits', ' · aranıyor…': ' · searching…',
    '{n} şarkı · dinlediklerine göre': '{n} songs · based on your listening', 'Öneriler hazırlanıyor…': 'Preparing picks…',
    'Dinledikçe öneriler burada görünür': 'Picks appear here as you listen', 'Hız': 'Speed',
    'Müzik çalmaya devam ediyor · sözler kapatınca döner': 'Music keeps playing · lyrics return on close',
    'Sözler aranıyor…': 'Finding lyrics…', 'Uyku: müzik durduruldu': 'Sleep: music stopped', 'Enstrümantal': 'Instrumental',
    'Sözler yüklenemedi': "Couldn't load lyrics", 'Söz bulunamadı': 'No lyrics found',
    'Ses başka bir uygulamada (ör. arama); çalma bekletildi': 'Audio in use by another app; paused',
    'Kuyruktan çıkarıldı · geri almak için ↶': 'Removed · tap ↶ to undo', 'Geri alındı': 'Undone',
    'Kuyruğa eklendi': 'Added to queue', 'Kuyruk dolu (%d şarkı)': 'Queue full (%d songs)', 'Zaten kuyrukta': 'Already in queue',
    'Çalındı · {n}': 'Played · {n}', 'Şimdi çalıyor': 'Now playing',
    'Kuyruğa': 'Queue', 'Listeye': 'Playlist', 'Çal': 'Play', 'Favori': 'Favorite', 'Çıkar': 'Remove', 'Kaldır': 'Remove',
    'Kuyruk boş — öneriler çalıyor\nUzun basıp ya da + ile şarkı ekleyin.': 'Queue empty — playing picks\nLong-press or + to add songs.',
    'Kuyruk boş.\nArayıp bir şarkıya dokunun ya da uzun basıp ekleyin.': 'Queue is empty.\nSearch and tap a song, or long-press to add.',
    'Henüz bir şey dinlenmedi.': 'Nothing played yet.', 'Henüz favori yok.\nÇalarken menüden kalbe dokunun.': 'No favorites yet.\nTap the heart in the menu while playing.',
    'Taranıyor…': 'Scanning…',
    'Download ve Music klasörlerinde (alt klasörler dahil)\nses dosyası yok ya da izin verilmedi.':
        'No audio in Download and Music folders\n(incl. subfolders) or permission denied.',
    'Kayıtlı liste yok.\nYeni liste için + simgesine dokunun.': 'No playlists.\nTap + to create one.',
    'Liste boş.': 'Playlist is empty.', 'Eşleşme yok.': 'No matches.', 'Aç': 'Open', 'Karışık': 'Shuffle', 'Sil': 'Delete',
    'Kuyruk temizlensin mi?\nÇalan şarkı kalır.': 'Clear the queue?\nThe current song stays.',
    'Liste adı': 'Playlist name', 'Yeni liste': 'New playlist', '“{ad}” oluşturuldu': '“{ad}” created', '“{ad}” listesine eklendi': 'Added to “{ad}”', 'Listeye ekle': 'Add to playlist',
    'İndir': 'Download', 'Bunu önerme': "Don't suggest", 'Menü': 'Menu', 'Sıradakiler karıştırıldı': 'Up next shuffled',
    'Sona': 'To end', 'Önerme': 'Hide', 'Şarkı': 'Song', 'Sanatçı': 'Artist', 'Artık önerilmeyecek': "Won't be suggested",
    ' · sanatçı': ' · artist', 'Önerilmeyenler': 'Hidden', 'Gizlenen yok · Menü ▸ Bunu önerme': "Nothing hidden · Menu ▸ Don't suggest",
    'Ses dengeleme ': 'Normalize ', 'Tekrar: bu şarkı': 'Repeat: this song', 'Tekrar kapalı': 'Repeat off',
    'Favorilere eklendi': 'Added to favorites', 'Favorilerden çıkarıldı': 'Removed from favorites',
    'İndirilecek çevrimiçi şarkı yok': 'No online song to download', 'İndirme sürüyor…': 'Download in progress…',
    'İndiriliyor…': 'Downloading…', 'İndiriliyor %%%d': 'Downloading %%%d', 'İndiriliyor %.1f MB': 'Downloading %.1f MB',
    'İndirildi: Music/': 'Downloaded: Music/', 'İndirildi: ': 'Downloaded: ',
    'Radyo modu': 'Radio mode', 'Radyo modu ': 'Radio mode ', 'Kuyruk bitince benzer şarkılarla sürer': 'Continues with similar songs after the queue',
    'Ekolayzer': 'Equalizer', 'Ses': 'Volume', 'Söz rengi': 'Lyric color', 'Söz yazı tipi': 'Lyric font', 'Yazı tipi': 'Font', 'Yazı': 'Font',
    ' · perde korunur': ' · pitch kept', 'İpuçlarını göster': 'Show tips', 'İpuçları': 'Tips', '7 kart': '7 cards',
    'Cihazdaki müzikler': 'Device music', 'Dokun: tara': 'Tap to scan', ' · Download, Music': ' · Download, Music', 'Download, Music': 'Download, Music',
    'Geçmişi temizle': 'Clear history', 'Dinleme geçmişi silinsin mi?': 'Delete listening history?', 'Hakkında': 'About',
    ' · YouTube araması · LRCLIB sözleri': ' · YouTube search · LRCLIB lyrics', 'F-Music ': 'F-Music ',
    'Uyku': 'Sleep', 'Tema': 'Theme', 'Radyo': 'Radio', 'Şarkı sonu': 'End of song', ' kaldı': ' left',
    'Şarkı bitince durur': 'Stops after this song', '{n} dk sonra durur': 'Stops in {n} min', 'Uyku kapatıldı': 'Sleep timer off',
    'Zamanlayıcıyı iptal et': 'Cancel timer', 'Kuyruk bitince sürer': 'Continues after queue',
    'Bugün {a} · {n} gün seri': 'Today {a} · {n}-day streak', 'Dinleme özeti': 'Listening summary', 'Bu hafta toplam': 'This week',
    'Dinleme serisi · üst üste gün': 'Streak · days in a row', 'En çok dinlediğin saat': 'Your peak hour',
    'En çok dinlenen sanatçı': 'Top artist', 'En çok dinlenen şarkı': 'Top song', 'Toplam çalınan şarkı': 'Songs played',
    'Keşfedilen sanatçı': 'Artists discovered', 'Son 7 gün (dakika)': 'Last 7 days (min)', 'Saatlere göre dinleme': 'Listening by hour',
    ' (çalınca uygulanır)': ' (applies on play)', 'Gece boyunca şarkımız çalsın': 'Let our song play all night',
    'Ses tanınamadı ya da ses tanıma hizmeti yok': 'Speech not recognized or unavailable',
    'Şarkı, sanatçı': 'Song, artist', 'Bu listede ara': 'Search this list', 'Şarkı adını söyleyin': 'Say a song name',
    # günler
    'Pt': 'Mo', 'Sa': 'Tu', 'Ça': 'We', 'Pe': 'Th', 'Cu': 'Fr', 'Ct': 'Sa', 'Pz': 'Su',
    # EQ hazırları
    'Normal': 'Normal', 'Bas Güçlendirme': 'Bass Boost', 'Tiz': 'Treble', 'Vokal': 'Vocal', 'Klasik': 'Classical', 'Elektronik': 'Electronic',
    # temalar / söz renkleri / yazı tipleri
    'Cilalı Obsidyen': 'Polished Obsidian', 'Volkanik Cam': 'Volcanic Glass', 'Gece Altın': 'Night Gold',
    'Altın Gümüş': 'Gold Silver', 'Gül Altın': 'Rose Gold', 'İnci': 'Pearl', 'Antik Altın': 'Antique Gold', 'Gümüş': 'Silver',
    'Düz Beyaz': 'Plain White', 'Platin': 'Platinum', 'Renkli': 'Colorful', 'Şampanya Altın': 'Champagne Gold', 'Buz Mavisi': 'Ice Blue',
    'Neon Mor': 'Neon Purple', 'Zümrüt Yeşil': 'Emerald', 'Gün Batımı': 'Sunset', 'Okyanus': 'Ocean', 'Lav': 'Lava', 'Gece Mavisi': 'Midnight Blue', 'Grafit': 'Graphite', 'Adaçayı': 'Sage', 'Bordo': 'Burgundy',
    'El Yazısı': 'Handwriting', 'Sistem': 'System',
    # oynatma.py / core.py mesajları (toast/durum üzerinden çevrilir)
    'Bu şarkı bulunamadı (arama sonuç vermedi), sonraki': 'Song not found, next', 'Akış alınamadı, yedek deneniyor…': 'Stream failed, trying backup…',
    'Çalınamadı: akış zaman aşımına uğradı': "Can't play: stream timed out", 'Çalınamadı: bağlantı yok ya da video kısıtlı': "Can't play: offline or restricted",
    'Dosya çalınamadı': "Can't play file", 'Yedek akış deneniyor…': 'Trying backup stream…', 'Takıldı, yeniden bağlanılıyor…': 'Stalled, reconnecting…',
    'Bağlantı koptu, yeniden deneniyor…': 'Connection lost, retrying…', 'Çalınamadı: akış açılamadı (zaman aşımı), sonraki şarkı': "Can't play: timed out, next song",
    'Akış sürdürülemedi, sonraki şarkı': 'Stream dropped, next song', 'Çevrimdışı: çalınacak öneri bulunamadı': 'Offline: no picks to play',
    'Çalınacak şarkı seç': 'Pick a song to play', 'İndirme iptal edildi': 'Download canceled',
    'İndirme başarısız: bağlantı süresi doldu, tekrar deneyin': 'Download failed: link expired, try again',
    'İndirme başarısız: depolama izni yok': 'Download failed: no storage permission', 'İndirme başarısız: yer yok': 'Download failed: no space',
    'İndirme başarısız: bağlantı hatası': 'Download failed: connection error', 'İndirme başarısız: YouTube erişimi engelledi': 'Download failed: YouTube blocked access',
}
# biçimli/önekli çalışma zamanı metinleri (tam eşleşme yoksa)
_DESEN = [
    (re.compile(r'^Kuyruk dolu \((\d+) şarkı\)$'), r'Queue full (\1 songs)'),
    (re.compile(r'^İndirme başarısız: (.*)$', re.S), r'Download failed: \1'),
    (re.compile(r'^(\d+) sa (\d+) dk$'), r'\1 h \2 min'),
    (re.compile(r'^(\d+) dk$'), r'\1 min'),
]


def t(metin, **kw):
    """Türkçe kaynak metni cihaz diline çevir; kw verilirse .format(**kw)."""
    s = metin
    if DIL != 'tr' and isinstance(metin, str):
        s = EN.get(metin)
        if s is None:
            s = metin
            for d, y in _DESEN:
                if d.match(metin): s = d.sub(y, metin); break
    return s.format(**kw) if kw else s


def dil_ayarla(kod):
    """Test/önizleme: dili elle değiştir."""
    global DIL
    DIL = _kod_coz(kod) or 'tr'
