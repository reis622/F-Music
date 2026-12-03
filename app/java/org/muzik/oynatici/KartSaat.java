package org.muzik.oynatici;

/**
 * Medya kartı (bildirim / One UI) ile uygulama içi oynatıcının AYNI saatten beslenmesi için saf mantık.
 * Android bağımlılığı yok: JVM'de test edilir. Değerler android.media.session.PlaybackState sabitleriyle aynı.
 */
public final class KartSaat {
    public static final int DURDU = 1, DURAKLADI = 2, CALIYOR = 3, TAMPON = 6, HATA = 7, BAGLANIYOR = 8;

    private KartSaat() {}

    /** Kartta gösterilecek durum. */
    public static int durum(boolean cozuluyor, boolean hazirlaniyor, boolean tamponda, boolean istenen,
                            boolean caliyor, boolean hazir, boolean hata) {
        if (cozuluyor) return BAGLANIYOR;
        if (hazirlaniyor || (tamponda && istenen)) return TAMPON;
        if (caliyor) return CALIYOR;
        if (hazir) return DURAKLADI;
        if (hata) return HATA;
        return DURDU;
    }

    /** Kartın ilerletme hızı: yalnız gerçekten akarken geçerli çalma hızı, aksi hâlde 0 (kart donar). */
    public static float hiz(int durum, float hiz) { return durum == CALIYOR ? hiz : 0f; }

    /** Karta yazılacak konum: uygulamanın gösterdiği konumla aynı kaynak (MediaPlayer / süren arama hedefi). */
    public static long konum(int durum, long canliKonum) { return durum == BAGLANIYOR ? 0 : Math.max(0, canliKonum); }

    /** METADATA_KEY_DURATION: bilinir bilinmez (ipucu ya da gerçek), bilinmiyorsa -1 (eski şarkınınki ASLA). */
    public static long sureMeta(boolean cozuluyor, long sureMs) { return (!cozuluyor && sureMs > 0) ? sureMs : -1; }

    /** Sistem arayüzünün o anda çizeceği konum (PlaybackState kuralı): poz + (şimdi - güncelleme) * hız, süreyle sınırlı. */
    public static long tahmin(long poz, float hiz, long guncelleme, long simdi, long sureMs) {
        long k = poz + (long) ((simdi - guncelleme) * (double) hiz);
        if (sureMs > 0) k = Math.min(k, sureMs);
        return Math.max(0, k);
    }
}
