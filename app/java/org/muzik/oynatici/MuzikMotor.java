package org.muzik.oynatici;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.PointF;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Icon;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.FaceDetector;
import android.media.MediaMetadata;
import android.media.MediaPlayer;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;

/**
 * Oynatma motoru: MediaPlayer, MediaSession, ses odağı, "becoming noisy",
 * medya bildirimi ve ön plan servisi. Tümü Android ana iş parçacığında çalışır;
 * Kivy/SDL döngüsü uyurken (ekran kilitli, arka plan) de çalışmaya devam eder.
 * Python'a yalnızca kuyruk kararı gereken olaylar iletilir (bitti, hata, sonraki, onceki...).
 */
public class MuzikMotor {
    /** 1.4.8: cihaz dili tr ise Türkçe, değilse İngilizce bildirim metni. */
    static String m(String tr, String en) {
        String d = java.util.Locale.getDefault().getLanguage();
        return (d != null && d.startsWith("tr")) ? tr : en;
    }
    static final String TAG = "MuzikMotor";
    public static final int NID = 4242;
    static final String KANAL = "muzik_oynatici";
    static final String ONEK = "org.muzik.oynatici.";

    static Context ctx;
    static Handler h;
    static Dinleyici dinleyici;
    static MediaPlayer mp;
    static MediaSession oturum;
    static AudioManager am;
    static Object odakIstegi;
    static NotificationManager nm;
    static Notification sonBildirim;
    static BroadcastReceiver alici;
    static boolean servisBasladi = false;

    static volatile boolean hazir = false, hazirlaniyor = false, istenen = false;
    static volatile long konumMs = 0, sureMs = 0, ipucuSureMs = 0;
    static volatile boolean caliyorV = false;
    static float ses = 1f;
    static volatile float hiz = 1f;
    static boolean kisik = false, odakIleDurdu = false;
    static String baslik = "F-Music", sanatci = "";
    static long hazirlamaBas = 0, sonKonum = -1, takilma = 0, baslangicMs = 0;
    static int nesil = 0;
    static volatile boolean tamponda = false, cozuluyor = false, hataDurumu = false;
    static boolean sonCalma = false;

    // ------------------------------------------------------------ kurulum
    public static void baslat(Context c, Dinleyici d) {
        dinleyici = d;
        if (ctx != null) return;
        ctx = c.getApplicationContext();
        h = new Handler(Looper.getMainLooper());
        h.post(new Runnable() { public void run() { kur(); } });
    }

    /** Python akış adresini çözerken: eski çalanı durdur, bildirimi "Yükleniyor" yap. */
    public static void cozumBasladi(final String b, final String s) {
        h.post(new Runnable() { public void run() {
            birak(); istenen = true; cozuluyor = true; hataDurumu = false;
            baslik = (b == null || b.isEmpty()) ? "F-Music" : b; sanatci = s == null ? "" : s;
            konumMs = 0; sureMs = 0; ipucuSureMs = 0; aramaHedef = -1;
            kapakSarkiyaBak();
            metaYaz(); durumYaz(); bildirimYaz(); servisBaslat();
        } });
    }
    /** Çözüm başarısız. */
    public static void cozumHata() {
        h.post(new Runnable() { public void run() {
            cozuluyor = false; hataDurumu = true; istenen = false; birak(); durumYaz(); bildirimYaz(); arkaPlanaAl();
        } });
    }

    public static void dinleyiciAyarla(Dinleyici d) { dinleyici = d; }

    static void kur() {
        try {
            am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationChannel k = new NotificationChannel(KANAL, m("F-Music", "F-Music"), NotificationManager.IMPORTANCE_LOW);
                k.setShowBadge(false);
                nm.createNotificationChannel(k);
            }
            oturum = new MediaSession(ctx, "MuzikOturum");
            oturum.setCallback(new MediaSession.Callback() {
                @Override public void onPlay() { oynat(); }
                @Override public void onPause() { duraklat(); }
                @Override public void onStop() { duraklat(); }
                @Override public void onSkipToNext() { yay("sonraki", 0); }
                @Override public void onSkipToPrevious() { onceki(); }
                @Override public void onSeekTo(long pos) { git(pos); }
            });
            oturum.setActive(true);
            alici = new BroadcastReceiver() {
                @Override public void onReceive(Context c, Intent i) {
                    String a = i.getAction();
                    if (a == null) return;
                    if (a.equals(AudioManager.ACTION_AUDIO_BECOMING_NOISY)) { duraklat(); return; }
                    if (a.equals(ONEK + "DURAKLAT")) oynatDuraklat();
                    else if (a.equals(ONEK + "SONRAKI")) yay("sonraki", 0);
                    else if (a.equals(ONEK + "ONCEKI")) onceki();
                }
            };
            IntentFilter f = new IntentFilter();
            f.addAction(ONEK + "DURAKLAT"); f.addAction(ONEK + "SONRAKI"); f.addAction(ONEK + "ONCEKI");
            f.addAction(AudioManager.ACTION_AUDIO_BECOMING_NOISY);
            if (Build.VERSION.SDK_INT >= 33) ctx.registerReceiver(alici, f, Context.RECEIVER_NOT_EXPORTED);
            else ctx.registerReceiver(alici, f);
            durumYaz();
            h.postDelayed(bekci, 1000);
        } catch (Throwable t) { Log.e(TAG, "kur", t); }
    }

    static void yay(final String ad, final long deger) {
        Dinleyici d = dinleyici;
        if (d == null) return;
        try { d.olay(ad, deger); } catch (Throwable t) { Log.e(TAG, "dinleyici " + ad, t); }
    }

    // ------------------------------------------------------------ oynatma
    /** Yeni kaynak yükle (asenkron hazırlanır; hazır olunca başlar). */
    public static void yukle(final String url, final String b, final String s, final long ipucuSure, final long bas) {
        yukleUa(url, b, s, ipucuSure, bas, "");
    }
    /** ua: yt-dlp'nin akış için verdiği User-Agent; googlevideo istemciyle eşleşmeyen UA'yı reddedebilir/yavaşlatabilir. */
    public static void yukleUa(final String url, final String b, final String s, final long ipucuSure, final long bas, final String ua) {
        h.post(new Runnable() { public void run() { yukleAna(url, b, s, ipucuSure, bas, ua); } });
    }

    static final long HAZIRLIK_SINIR = 12000;   // ms: hazırlanamayan akış -> "zaman_asimi" (Python yedek akışa geçer)
    static final long TAKILMA_SINIR = 12000;    // ms: çalarken konum ilerlemiyorsa -> "takildi"
    static final long ARAMA_TAKILMA = 6000;     // ms: aramadan sonra bu kadar ilerleme yoksa -> "takildi"
    static final long ARAMA_SINIR = 6000;       // ms: seekComplete gelmezse -> "takildi" (aynı konumdan yeniden yükle)
    static long bekleyenArama = -1, aramaBitis = 0;
    static volatile boolean aramaSuruyor = false;

    static void yukleAna(String url, String b, String s, long ipucuSure, long bas, String ua) {
        birak();
        baslik = (b == null || b.isEmpty()) ? "F-Music" : b;
        sanatci = s == null ? "" : s;
        ipucuSureMs = ipucuSure; sureMs = ipucuSure; konumMs = bas; baslangicMs = bas;
        final int benimNesil = ++nesil;
        istenen = true; hazirlaniyor = true; hazir = false; cozuluyor = false; hataDurumu = false; tamponda = false;
        hazirlamaBas = SystemClock.elapsedRealtime(); takilma = 0; sonKonum = -1; aramaHedef = -1;
        kapakSarkiyaBak();
        metaYaz(); durumYaz(); bildirimYaz();
        try {
            final MediaPlayer m = new MediaPlayer();
            m.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build());
            m.setWakeMode(ctx, PowerManager.PARTIAL_WAKE_LOCK);
            m.setOnPreparedListener(new MediaPlayer.OnPreparedListener() {
                public void onPrepared(MediaPlayer p) {
                    if (benimNesil != nesil) return;
                    hazirlaniyor = false; hazir = true;
                    int d = p.getDuration();
                    if (d > 0) sureMs = d;
                    p.setVolume(ses, ses);
                    if (baslangicMs > 0) { try { p.seekTo((int) baslangicMs); } catch (Throwable t) {} }
                    metaYaz(); durumYaz();
                    yay("hazir", p.getAudioSessionId());
                    if (istenen) oynatAna(); else { durumYaz(); bildirimYaz(); }
                }
            });
            m.setOnSeekCompleteListener(new MediaPlayer.OnSeekCompleteListener() {
                public void onSeekComplete(MediaPlayer p) {
                    if (benimNesil != nesil) return;
                    aramaSuruyor = false;
                    if (bekleyenArama >= 0) {          // arama sırasında gelen son hedef: şimdi uygula (birleştirme)
                        long b2 = bekleyenArama; bekleyenArama = -1; aramaYap(b2); return;
                    }
                    aramaHedef = -1; h.removeCallbacks(aramaZamanAsimi);
                    try { konumMs = p.getCurrentPosition(); } catch (Throwable t) {}
                    aramaBitis = SystemClock.elapsedRealtime(); takilma = 0; sonKonum = -1;
                    // Bazı cihazlarda ağ akışında arama sonrası MediaPlayer kendiliğinden devam etmez
                    if (istenen) { try { if (!p.isPlaying()) { p.start(); caliyorV = true; } } catch (Throwable t) {} }
                    durumYaz(); yay("arandi", konumMs);
                }
            });
            m.setOnInfoListener(new MediaPlayer.OnInfoListener() {
                public boolean onInfo(MediaPlayer p, int what, int extra) {
                    if (benimNesil != nesil) return false;
                    if (what == MediaPlayer.MEDIA_INFO_BUFFERING_START) { tamponda = true; durumYaz(); }
                    else if (what == MediaPlayer.MEDIA_INFO_BUFFERING_END) { tamponda = false; durumYaz(); }
                    return false;
                }
            });
            m.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                public void onCompletion(MediaPlayer p) {
                    if (benimNesil != nesil) return;
                    caliyorV = false; istenen = false;
                    durumYaz(); bildirimYaz();
                    if (uykuSarkiSonu) { uykuIptalAna(); yay("uyku_bitti", 0); return; }
                    yay("bitti", 0);
                }
            });
            m.setOnErrorListener(new MediaPlayer.OnErrorListener() {
                public boolean onError(MediaPlayer p, int what, int extra) {
                    if (benimNesil != nesil) return true;
                    Log.w(TAG, "hata " + what + "/" + extra);
                    long k = konumMs;
                    birak(); hataDurumu = true;
                    durumYaz(); bildirimYaz();
                    yay("hata", k);
                    return true;
                }
            });
            if (url != null && url.startsWith("http")) {
                HashMap<String, String> bas2 = new HashMap<String, String>();
                if (ua != null && ua.length() > 0) bas2.put("User-Agent", ua);
                m.setDataSource(ctx, Uri.parse(url), bas2);
            } else {
                m.setDataSource(url);
            }
            mp = m;
            m.prepareAsync();
        } catch (Throwable t) {
            Log.e(TAG, "yukle", t);
            birak(); hataDurumu = true; durumYaz(); bildirimYaz();
            yay("hata", 0);
        }
    }

    static void birak() {
        nesil++;
        aramaSuruyor = false; bekleyenArama = -1; aramaHedef = -1;
        if (h != null) h.removeCallbacks(aramaZamanAsimi);
        hazir = false; hazirlaniyor = false; caliyorV = false; tamponda = false;
        if (mp != null) {
            try { mp.stop(); } catch (Throwable t) {}
            try { mp.release(); } catch (Throwable t) {}
            mp = null;
        }
    }

    static boolean odakIste() {
        if (am == null) return true;
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                if (odakIstegi == null) {
                    odakIstegi = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                            .setAudioAttributes(new AudioAttributes.Builder()
                                    .setUsage(AudioAttributes.USAGE_MEDIA)
                                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
                            .setOnAudioFocusChangeListener(odakDinle, h)
                            .setWillPauseWhenDucked(false).build();
                }
                int r = am.requestAudioFocus((AudioFocusRequest) odakIstegi);
                if (r == AudioManager.AUDIOFOCUS_REQUEST_DELAYED) { odakIleDurdu = true; return false; }
                return r == AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
            }
            return am.requestAudioFocus(odakDinle, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN)
                    == AudioManager.AUDIOFOCUS_REQUEST_GRANTED;
        } catch (Throwable t) { return true; }
    }

    static final AudioManager.OnAudioFocusChangeListener odakDinle = new AudioManager.OnAudioFocusChangeListener() {
        public void onAudioFocusChange(int f) {
            if (f == AudioManager.AUDIOFOCUS_LOSS) { odakIleDurdu = false; duraklatAna(); }
            else if (f == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) {
                if (caliyorV) { duraklatAna(); odakIleDurdu = true; }
            } else if (f == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) {
                kisik = true; sesUygula();
            } else if (f == AudioManager.AUDIOFOCUS_GAIN) {
                kisik = false; sesUygula();
                if (odakIleDurdu) { odakIleDurdu = false; oynatAna(); }
            }
        }
    };

    static void sesUygula() {
        float v = (kisik ? ses * 0.25f : ses) * uykuCarpan;
        if (mp != null && hazir) { try { mp.setVolume(v, v); } catch (Throwable t) {} }
    }

    static void oynatAna() {
        istenen = true;
        if (!hazir || mp == null) {
            if (!hazirlaniyor) yay("yeniden_yukle", konumMs);
            return;
        }
        if (!odakIste()) {
            istenen = false; caliyorV = false; durumYaz(); bildirimYaz(); yay("odak_yok", 0); yay("durum", 0);
            return;
        }
        try { mp.start(); caliyorV = true; } catch (Throwable t) { Log.e(TAG, "start", t); caliyorV = false; }
        hizUygula();
        try { konumMs = mp.getCurrentPosition(); } catch (Throwable t) {}
        sesUygula();
        takilma = 0;
        durumYaz(); bildirimYaz(); servisBaslat();
        yay("durum", 1);
    }

    static void duraklatAna() {
        istenen = false;
        if (mp != null && hazir) { try { if (mp.isPlaying()) mp.pause(); } catch (Throwable t) {} }
        caliyorV = false;
        try { if (mp != null && hazir) konumMs = mp.getCurrentPosition(); } catch (Throwable t) {}
        durumYaz(); bildirimYaz(); arkaPlanaAl();
        yay("durum", 0);
    }

    public static void oynat() { h.post(new Runnable() { public void run() { oynatAna(); } }); }
    public static void duraklat() { h.post(new Runnable() { public void run() { duraklatAna(); } }); }
    public static void oynatDuraklat() {
        h.post(new Runnable() { public void run() {
            if (caliyorV || ((hazirlaniyor || cozuluyor) && istenen)) duraklatAna(); else oynatAna();
        } });
    }
    static void onceki() {
        if (hazir && konumMs > 4000) git(0); else yay("onceki", 0);
    }
    public static void git(final long ms) {
        if (hazir) { long t = Math.max(0, ms); if (sureMs > 0) t = Math.min(t, sureMs - 500); aramaHedef = t; }
        h.post(new Runnable() { public void run() {
            if (mp == null || !hazir) { aramaHedef = -1; return; }
            long hedef = Math.max(0, ms);
            if (sureMs > 0) hedef = Math.min(hedef, sureMs - 500);
            if (aramaSuruyor) {               // önceki arama bitmedi: yalnızca SON hedefi sakla
                bekleyenArama = hedef; aramaHedef = hedef; konumMs = hedef; durumYaz(); return;
            }
            aramaYap(hedef);
        } });
    }
    static void aramaYap(long hedef) {
        if (mp == null || !hazir) { aramaHedef = -1; aramaSuruyor = false; return; }
        try {
            aramaHedef = hedef; konumMs = hedef; aramaSuruyor = true;
            // 1.4.6: tam konuma sar (varsayılan önceki anahtar kareye gider: ±5 sn 4 ya da 6-7 sn oluyordu)
            if (Build.VERSION.SDK_INT >= 26) mp.seekTo(hedef, MediaPlayer.SEEK_CLOSEST); else mp.seekTo((int) hedef);
        } catch (Throwable t) { aramaHedef = -1; aramaSuruyor = false; }
        h.removeCallbacks(aramaZamanAsimi); h.postDelayed(aramaZamanAsimi, ARAMA_SINIR);
        durumYaz();
    }
    /** Çalma hızı (perde korunur). Duraklatılmışken setPlaybackParams çalmayı başlatabildiği için yalnızca çalarken uygulanır. */
    static final Runnable aramaZamanAsimi = new Runnable() { public void run() {
        if (aramaSuruyor && mp != null) {   // seekComplete hiç gelmedi: oynatıcı kilitlendi -> aynı konumdan yeniden yükle
            long k = aramaHedef >= 0 ? aramaHedef : konumMs;
            aramaSuruyor = false; bekleyenArama = -1; aramaHedef = -1;
            yay("takildi", k);
            return;
        }
        aramaHedef = -1;
    } };

    static void hizUygula() {
        if (mp == null || !hazir || !caliyorV || Build.VERSION.SDK_INT < 23) return;
        try { mp.setPlaybackParams(mp.getPlaybackParams().setSpeed(hiz).setPitch(1f)); }
        catch (Throwable t) { Log.w(TAG, "hiz", t); }
    }
    public static void hizAyarla(float v) {
        hiz = Math.max(0.25f, Math.min(3f, v));
        h.post(new Runnable() { public void run() { hizUygula(); durumYaz(); } });
    }
    // ---------- uyku zamanlayıcısı: arka planda da çalışır (ana Looper + ön plan servisi) ----------
    static volatile long uykuBitis = 0;          // System.currentTimeMillis() hedefi; 0 = yok
    static volatile boolean uykuSarkiSonu = false;
    static volatile float uykuCarpan = 1f;
    static final long UYKU_SOLMA = 30000;
    static final Runnable uykuTik = new Runnable() { public void run() {
        long kalan = uykuKalan();
        if (kalan < 0) { uykuCarpan = 1f; sesUygula(); return; }
        uykuCarpan = Math.max(0f, Math.min(1f, kalan / (float) UYKU_SOLMA));
        sesUygula();
        if (!uykuSarkiSonu && kalan <= 0) {
            duraklatAna(); uykuIptalAna(); yay("uyku_bitti", 0); return;
        }
        h.postDelayed(this, 250);
    } };
    static void uykuIptalAna() {
        h.removeCallbacks(uykuTik); uykuBitis = 0; uykuSarkiSonu = false; uykuCarpan = 1f; sesUygula();
    }
    /** dk > 0: dakika sonra; dk == 0: şarkı bitince. */
    public static void uykuKur(final int dk) {
        h.post(new Runnable() { public void run() {
            h.removeCallbacks(uykuTik);
            uykuSarkiSonu = dk == 0;
            uykuBitis = dk == 0 ? 0 : System.currentTimeMillis() + dk * 60000L;
            h.post(uykuTik);
        } });
    }
    public static void uykuIptal() { h.post(new Runnable() { public void run() { uykuIptalAna(); } }); }
    /** Kalan ms; etkin değilse -1. */
    public static long uykuKalan() {
        if (uykuSarkiSonu) {
            long s = sureMs, k = konum();
            return s > 0 ? Math.max(0, s - k) : UYKU_SOLMA * 10;
        }
        if (uykuBitis == 0) return -1;
        return Math.max(0, uykuBitis - System.currentTimeMillis());
    }

    public static void sesAyarla(float v) { ses = Math.max(0f, Math.min(1f, v)); h.post(new Runnable() { public void run() { sesUygula(); } }); }
    public static void durdur() {
        h.post(new Runnable() { public void run() { istenen = false; birak(); durumYaz(); bildirimYaz(); } });
    }
    /** Sadece metadata/bildirim (ör. başlık bilgisi değişti, kuyruk bitti). */
    public static void bilgi(final String b, final String s) {
        h.post(new Runnable() { public void run() {
            if (b != null) baslik = b; if (s != null) sanatci = s;
            kapakSarkiyaBak();
            metaYaz(); bildirimYaz();
        } });
    }

    /** Gerçek medya konumu: her çağrıda MediaPlayer.getCurrentPosition() (bekçinin 1 sn'lik önbelleği değil).
     *  Sarma sürerken hedef konum döner; böylece sözler eski konuma geri sıçramaz. */
    static volatile long aramaHedef = -1;
    public static long konum() {
        long a = aramaHedef;
        if (a >= 0) return a;
        MediaPlayer m = mp;
        if (m != null && hazir) {
            try { long k = m.getCurrentPosition(); if (k >= 0) { konumMs = k; return k; } } catch (Throwable t) {}
        }
        return konumMs;
    }
    public static long sure() { return sureMs; }
    public static boolean caliyor() { return caliyorV; }
    public static boolean hazirMi() { return hazir; }
    public static boolean yukleniyor() { return hazirlaniyor; }
    public static boolean tampondaMi() { return hazirlaniyor || aramaSuruyor || (tamponda && istenen); }
    public static int oturumId() { try { return mp != null ? mp.getAudioSessionId() : 0; } catch (Throwable t) { return 0; } }

    // ------------------------------------------------------------ bekçi (konum, takılma)
    static int sayac = 0;
    static final Runnable bekci = new Runnable() {
        public void run() {
            try {
                if (mp != null && hazir) {
                    boolean c = false;
                    try { c = mp.isPlaying(); konumMs = mp.getCurrentPosition(); } catch (Throwable t) {}
                    boolean degisti = c != caliyorV;
                    caliyorV = c;
                    if (degisti || (c && (++sayac % 5 == 0))) { durumYaz(); if (degisti) bildirimYaz(); }
                    if (istenen) {
                        if (aramaSuruyor || (c && konumMs != sonKonum)) takilma = 0; else takilma += 1000;
                        sonKonum = konumMs;
                        boolean yeniArama = SystemClock.elapsedRealtime() - aramaBitis < 10000;
                        if (takilma >= (yeniArama ? ARAMA_TAKILMA : TAKILMA_SINIR)) {
                            takilma = 0; aramaBitis = 0; yay("takildi", konumMs);
                        }
                    }
                } else if (hazirlaniyor && SystemClock.elapsedRealtime() - hazirlamaBas > HAZIRLIK_SINIR) {
                    long k = konumMs; birak(); hataDurumu = true; durumYaz(); bildirimYaz(); yay("zaman_asimi", k);
                }
            } catch (Throwable t) { Log.e(TAG, "bekci", t); }
            h.postDelayed(this, 1000);
        }
    };

    // ------------------------------------------------------------ oturum + bildirim
    static void metaYaz() {
        if (oturum == null) return;
        try {
            Bitmap k = kapakVeyaYedek();
            MediaMetadata.Builder mb = new MediaMetadata.Builder()
                    .putString(MediaMetadata.METADATA_KEY_TITLE, baslik)
                    .putString(MediaMetadata.METADATA_KEY_ARTIST, sanatci)
                    .putLong(MediaMetadata.METADATA_KEY_DURATION, KartSaat.sureMeta(cozuluyor, sureMs));
            if (k != null) { mb.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, k); mb.putBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON, k); }
            oturum.setMetadata(mb.build());
            sonMetaSure = KartSaat.sureMeta(cozuluyor, sureMs);
        } catch (Throwable t) { Log.e(TAG, "meta", t); }
    }

    static void durumYaz() {
        if (oturum == null) return;
        try {
            // Süre değiştiyse (ipucu -> gerçek, yeni şarkı) önce metadata: kart asla eski süreyi göstermez
            if (KartSaat.sureMeta(cozuluyor, sureMs) != sonMetaSure) metaYaz();
            // Uygulamanın gösterdiği konumla AYNI kaynak: MediaPlayer.getCurrentPosition() / süren arama hedefi
            int st = KartSaat.durum(cozuluyor, hazirlaniyor, tamponda, istenen, caliyorV, hazir, hataDurumu);
            long poz = KartSaat.konum(st, konum());
            float kh = KartSaat.hiz(st, aramaSuruyor ? 0f : hiz);   // sarma sürerken kart donar; seekComplete yeniden yazar
            PlaybackState.Builder pb = new PlaybackState.Builder()
                    .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_PLAY_PAUSE
                            | PlaybackState.ACTION_SKIP_TO_NEXT | PlaybackState.ACTION_SKIP_TO_PREVIOUS
                            | PlaybackState.ACTION_SEEK_TO | PlaybackState.ACTION_STOP)
                    .setState(st, poz, kh, SystemClock.elapsedRealtime());
            sonPoz = poz; sonHiz = kh; sonDurum = st; durumSayac++;
            if (st == PlaybackState.STATE_ERROR) pb.setErrorMessage(m("Çalınamadı", "Can't play"));
            oturum.setPlaybackState(pb.build());
        } catch (Throwable t) { Log.e(TAG, "durum", t); }
    }

    static PendingIntent pi(String eylem, int kod) {
        Intent i = new Intent(ONEK + eylem);
        i.setPackage(ctx.getPackageName());
        return PendingIntent.getBroadcast(ctx, kod, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    static Notification bildirimOlustur() {
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(ctx, KANAL) : new Notification.Builder(ctx);
        b.setSmallIcon(ik("ic_stat_muzik", android.R.drawable.ic_media_play));
        Bitmap kb = kapakVeyaYedek();
        if (kb != null) b.setLargeIcon(kb);
        b.setContentTitle(baslik);
        if (cozuluyor || hazirlaniyor) b.setContentText(m("Yükleniyor…", "Loading…"));
        else if (hataDurumu) b.setContentText(m("Çalınamadı", "Can't play"));
        else b.setContentText(sanatci);
        b.setShowWhen(false);
        b.setVisibility(Notification.VISIBILITY_PUBLIC);
        b.setOngoing(caliyorV);
        b.setOnlyAlertOnce(true);
        try {
            Intent ac = ctx.getPackageManager().getLaunchIntentForPackage(ctx.getPackageName());
            if (ac != null) b.setContentIntent(PendingIntent.getActivity(ctx, 0, ac, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        } catch (Throwable t) {}
        boolean c = caliyorV || ((hazirlaniyor || cozuluyor) && istenen);
        b.addAction(new Notification.Action.Builder(Icon.createWithResource(ctx, ik("ic_muzik_onceki", android.R.drawable.ic_media_previous)), m("Önceki", "Previous"), pi("ONCEKI", 11)).build());
        b.addAction(new Notification.Action.Builder(Icon.createWithResource(ctx, c ? ik("ic_muzik_duraklat", android.R.drawable.ic_media_pause) : ik("ic_muzik_oynat", android.R.drawable.ic_media_play)),
                c ? m("Duraklat", "Pause") : m("Oynat", "Play"), pi("DURAKLAT", 12)).build());
        b.addAction(new Notification.Action.Builder(Icon.createWithResource(ctx, ik("ic_muzik_sonraki", android.R.drawable.ic_media_next)), m("Sonraki", "Next"), pi("SONRAKI", 13)).build());
        Notification.MediaStyle st = new Notification.MediaStyle();
        if (oturum != null) st.setMediaSession(oturum.getSessionToken());
        st.setShowActionsInCompactView(0, 1, 2);
        b.setStyle(st);
        return b.build();
    }

    /** Paketlenmiş simge (res/drawable, buildozer android.add_resources); yoksa sistem simgesi. */
    static final HashMap<String, Integer> simgeler = new HashMap<String, Integer>();
    static int ik(String ad, int yedek) {
        Integer v = simgeler.get(ad);
        if (v == null) {
            int r = 0;
            try { r = ctx.getResources().getIdentifier(ad, "drawable", ctx.getPackageName()); } catch (Throwable t) {}
            v = r; simgeler.put(ad, v);
        }
        return v != 0 ? v : yedek;
    }

    // ------------------------------------------------------------ kapak resmi
    // Arka planda iner (oynatmayı ASLA bekletmez), ~512 px kareye ölçeklenir, diskte saklanır.
    // KapakBekci: yeni şarkıda eski resim hemen düşer; geç inen eski resim yeni şarkıya yazılmaz.
    static final int KAPAK_PX = 512;
    static final KapakBekci kapakBekci = new KapakBekci();
    static volatile Bitmap kapak = null;
    static Bitmap yedekKapak = null;
    static long sonMetaSure = Long.MIN_VALUE;
    // test/teşhis: son gönderilen kart durumu
    static volatile long sonPoz = 0; static volatile float sonHiz = 0f; static volatile int sonDurum = 0, durumSayac = 0;

    static void kapakSarkiyaBak() {
        if (kapakBekci.sarkiDegisti(KapakBekci.anahtar(baslik, sanatci))) kapak = null;
    }

    static Bitmap kapakVeyaYedek() {
        Bitmap k = kapak;
        if (k != null) return k;
        if (yedekKapak == null) { try { yedekKapak = yedekKapakCiz(KAPAK_PX); } catch (Throwable t) { Log.w(TAG, "yedek kapak", t); } }
        return yedekKapak;
    }

    /** Kaynak yoksa: parlak obsidyen zemin + altın nota. */
    static Bitmap yedekKapakCiz(int n) {
        Bitmap bm = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(bm);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new LinearGradient(0, 0, 0, n, 0xFF1C1A24, 0xFF050507, Shader.TileMode.CLAMP));
        cv.drawRect(0, 0, n, n, p);
        p.setShader(new RadialGradient(n * .3f, n * .18f, n * .75f, 0x38FFFFFF, 0x00FFFFFF, Shader.TileMode.CLAMP));
        cv.drawRect(0, 0, n, n, p);
        p.setShader(new LinearGradient(0, n * .3f, 0, n * .75f, 0xFFE3C68A, 0xFFB8955A, Shader.TileMode.CLAMP));
        p.setTextAlign(Paint.Align.CENTER); p.setTextSize(n * .46f); p.setTypeface(Typeface.DEFAULT);
        Rect r = new Rect(); p.getTextBounds("\u266A", 0, 1, r);
        cv.drawText("\u266A", n / 2f, n / 2f - r.exactCenterY(), p);
        return bm;
    }

    /** Python: şarkının kapak kaynağı (http adresi ya da yerel dosya; boşsa yedek). cozumBasladi/yukle ile aynı sırada. */
    public static void kapakAyarla(final String kaynak, final String b, final String s) {
        h.post(new Runnable() { public void run() {
            final String an = KapakBekci.anahtar((b == null || b.isEmpty()) ? "F-Music" : b, s == null ? "" : s);
            if (kapakBekci.sarkiDegisti(an)) kapak = null;
            final int n = kapakBekci.nesil();
            if (kaynak == null || kaynak.isEmpty()) { metaYaz(); bildirimYaz(); return; }
            new Thread(new Runnable() { public void run() {
                final Bitmap bm = kapakGetir(kaynak);
                if (bm == null) return;
                h.post(new Runnable() { public void run() {
                    if (!kapakBekci.kabul(n, an) || !an.equals(KapakBekci.anahtar(baslik, sanatci))) return;   // eski şarkı
                    kapak = bm; metaYaz(); bildirimYaz();
                } });
            } }, "kapak").start();
        } });
    }

    static Bitmap kapakGetir(String kaynak) {
        try {
            File dz = new File(ctx.getCacheDir(), "kapak");
            if (!dz.exists()) dz.mkdirs();
            File f = new File(dz, KapakBekci.dosyaAdi(kaynak + "#yuz2"));   // 1.4.6b: eski orta kırpım önbelleği kullanılmaz
            if (f.exists() && f.length() > 200) {
                Bitmap b = BitmapFactory.decodeFile(f.getAbsolutePath());
                if (b != null) { f.setLastModified(System.currentTimeMillis()); return b; }
            }
            byte[] veri;
            if (kaynak.startsWith("http")) {
                HttpURLConnection c = (HttpURLConnection) new URL(kaynak).openConnection();
                c.setConnectTimeout(6000); c.setReadTimeout(8000);
                c.setRequestProperty("User-Agent", "Mozilla/5.0");
                InputStream in = c.getInputStream();
                ByteArrayOutputStream o = new ByteArrayOutputStream();
                byte[] tb = new byte[16384]; int k;
                while ((k = in.read(tb)) > 0) { o.write(tb, 0, k); if (o.size() > 6 * 1024 * 1024) break; }
                in.close(); c.disconnect(); veri = o.toByteArray();
            } else {
                File y = new File(kaynak);
                if (!y.exists()) return null;
                java.io.FileInputStream in = new java.io.FileInputStream(y);
                ByteArrayOutputStream o = new ByteArrayOutputStream();
                byte[] tb = new byte[16384]; int k;
                while ((k = in.read(tb)) > 0) o.write(tb, 0, k);
                in.close(); veri = o.toByteArray();
            }
            BitmapFactory.Options op = new BitmapFactory.Options(); op.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(veri, 0, veri.length, op);
            if (op.outWidth <= 0) return null;
            BitmapFactory.Options o2 = new BitmapFactory.Options();
            o2.inSampleSize = KapakBekci.ornekleme(op.outWidth, op.outHeight, KAPAK_PX);
            Bitmap ham = BitmapFactory.decodeByteArray(veri, 0, veri.length, o2);
            if (ham == null) return null;
            Bitmap son = yuzKapak(ham, KAPAK_PX);
            FileOutputStream fo = new FileOutputStream(f);
            son.compress(Bitmap.CompressFormat.JPEG, 88, fo); fo.close();
            kapakBuda(dz);
            return son;
        } catch (Throwable t) { Log.w(TAG, "kapak " + t); return null; }
    }

    /** 1.4.6b: bantları kırp, yüzü bul (android.media.FaceDetector), yüzü merkeze koyan bulanık arka planlı kare kapak. */
    static Bitmap yuzKapak(Bitmap ham, int n) {
        int w = ham.getWidth(), h = ham.getHeight();
        int[] mx = new int[h], sat = new int[w];
        for (int y = 0; y < h; y++) {
            ham.getPixels(sat, 0, w, 0, y, w, 1); int m = 0;
            for (int x = 0; x < w; x += 4) { int c = sat[x]; int l = (((c >> 16) & 255) * 3 + ((c >> 8) & 255) * 6 + (c & 255)) / 10; if (l > m) m = l; }
            mx[y] = m;
        }
        int[] tb = KapakBekci.bantKirp(mx, 28);
        if (tb[1] - tb[0] > h / 3 && (tb[0] > 0 || tb[1] < h)) { ham = Bitmap.createBitmap(ham, 0, tb[0], w, tb[1] - tb[0]); h = ham.getHeight(); }
        double fx = 0, fy = 0, fh = -1;
        try {
            int dw = Math.min(w, 480) & ~1; int dh = Math.max(2, (int) (h * (double) dw / w));
            Bitmap d = Bitmap.createScaledBitmap(ham, dw, dh, true).copy(Bitmap.Config.RGB_565, false);   // FaceDetector: RGB_565 + çift genişlik
            FaceDetector.Face[] yz = new FaceDetector.Face[4];
            int adet = new FaceDetector(dw, dh, yz.length).findFaces(d, yz);
            FaceDetector.Face en = null;
            for (int i = 0; i < adet; i++) if (yz[i] != null && yz[i].confidence() >= 0.3f && (en == null || yz[i].eyesDistance() > en.eyesDistance())) en = yz[i];
            if (en != null) {
                PointF p = new PointF(); en.getMidPoint(p); double k = (double) w / dw, ed = en.eyesDistance() * k;
                fx = p.x * k; fy = p.y * k + 0.4 * ed; fh = 2.4 * ed;   // göz ortası -> yüz merkezi/yüksekliği
            }
            d.recycle();
        } catch (Throwable t) { Log.w(TAG, "yüz " + t); }
        Bitmap son = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(son); Paint pt = new Paint(Paint.FILTER_BITMAP_FLAG);
        int[] kk = KapakBekci.kareKirp(w, h);   // arka plan: orta kare, küçült-büyüt bulanıklık + karartma
        Bitmap kucuk = Bitmap.createScaledBitmap(Bitmap.createBitmap(ham, kk[0], kk[1], kk[2], kk[2]), 12, 12, true);
        cv.drawBitmap(kucuk, null, new Rect(0, 0, n, n), pt); cv.drawColor(0x59000000);
        double[] y = KapakBekci.yuzYerlesim(w, h, fx, fy, fh, n, 446.0 / 190.0);
        Matrix m = new Matrix(); m.setScale((float) y[0], (float) y[0]); m.postTranslate((float) y[1], (float) y[2]);
        cv.drawBitmap(ham, m, pt);
        return son;
    }

    /** Önbellek ~200 dosya / 20 MB: en eskiler silinir. */
    static void kapakBuda(File dz) {
        try {
            File[] l = dz.listFiles(); if (l == null || l.length < 200) return;
            java.util.Arrays.sort(l, new java.util.Comparator<File>() {
                public int compare(File a, File b) { return Long.compare(a.lastModified(), b.lastModified()); } });
            for (int i = 0; i < l.length - 150; i++) l[i].delete();
        } catch (Throwable t) {}
    }

    static void bildirimYaz() {
        if (nm == null) return;
        try {
            sonBildirim = bildirimOlustur();
            nm.notify(NID, sonBildirim);
        } catch (Throwable t) { Log.e(TAG, "bildirim", t); }
    }

    public static Notification sonBildirim() {
        if (sonBildirim == null && ctx != null) { try { sonBildirim = bildirimOlustur(); } catch (Throwable t) {} }
        return sonBildirim;
    }

    /** Duraklatınca servis arka plana: bildirim kalır ama kaydırılabilir. */
    static void arkaPlanaAl() {
        try {
            MuzikServis sv = MuzikServis.ornek;
            if (sv != null) {
                if (Build.VERSION.SDK_INT >= 24) sv.stopForeground(Service.STOP_FOREGROUND_DETACH);
                else sv.stopForeground(false);
                sv.onPlanda = false;
            }
        } catch (Throwable t) { Log.e(TAG, "arkaPlan", t); }
    }

    /** Fallback-safe notification for startForeground. */
    public static Notification yedekBildirim(Context c) {
        try { if (ctx != null) return sonBildirim(); } catch (Throwable t) {}
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, KANAL) : new Notification.Builder(c);
        if (Build.VERSION.SDK_INT >= 26) {
            try {
                NotificationManager n = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
                n.createNotificationChannel(new NotificationChannel(KANAL, m("F-Music", "F-Music"), NotificationManager.IMPORTANCE_LOW));
            } catch (Throwable t) {}
        }
        int ki = c.getResources().getIdentifier("ic_stat_muzik", "drawable", c.getPackageName());
        b.setSmallIcon(ki != 0 ? ki : android.R.drawable.ic_media_play).setContentTitle("F-Music").setShowWhen(false);
        return b.build();
    }

    public static boolean caliyorVeyaYukleniyor() { return caliyorV || ((hazirlaniyor || cozuluyor) && istenen); }

    static void servisBaslat() {
        MuzikServis sv = MuzikServis.ornek;
        if (sv != null) { sv.onPlanaGec(); return; }
        try {
            Intent i = new Intent(ctx, MuzikServis.class);
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i); else ctx.startService(i);
            servisBasladi = true;
        } catch (Throwable t) { Log.e(TAG, "servis", t); }
    }

    public static void kapat() {
        if (h == null) return;
        h.post(new Runnable() { public void run() {
            istenen = false; birak();
            try { if (MuzikServis.ornek != null) { MuzikServis.ornek.stopForeground(true); MuzikServis.ornek.stopSelf(); } } catch (Throwable t) {}
            servisBasladi = false;
            try { if (nm != null) nm.cancel(NID); } catch (Throwable t) {}
            try { if (oturum != null) oturum.setActive(false); } catch (Throwable t) {}
        } });
    }
}
