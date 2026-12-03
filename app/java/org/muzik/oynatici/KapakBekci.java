package org.muzik.oynatici;

import java.security.MessageDigest;

/**
 * Kapak resmi için eski-şarkı koruması ve disk önbellek adı (saf mantık, JVM'de test edilir).
 * Her yeni şarkı nesli artırır; arka planda inen resim yalnız kendi nesli ve şarkısı hâlâ geçerliyse kabul edilir.
 */
public final class KapakBekci {
    private int nesil = 0;
    private String sarki = null;

    /** Şarkı değişti mi? Değiştiyse nesil artar ve true döner (eski resim hemen düşürülmeli). */
    public synchronized boolean sarkiDegisti(String anahtar) {
        String a = anahtar == null ? "" : anahtar;
        if (a.equals(sarki)) return false;
        sarki = a; nesil++; return true;
    }
    /** Yeni indirme isteği: geçerli neslin numarası. */
    public synchronized int istek(String anahtar) { sarkiDegisti(anahtar); return nesil; }
    /** İnen resim gösterilebilir mi? */
    public synchronized boolean kabul(int n, String anahtar) {
        return n == nesil && sarki != null && sarki.equals(anahtar == null ? "" : anahtar);
    }
    public synchronized int nesil() { return nesil; }

    public static String anahtar(String baslik, String sanatci) {
        return (baslik == null ? "" : baslik) + "\u0001" + (sanatci == null ? "" : sanatci);
    }

    /** Önbellek dosya adı: kaynağın SHA-1'i (aynı kaynak -> aynı dosya, ağ yok). */
    public static String dosyaAdi(String kaynak) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-1");
            byte[] d = md.digest((kaynak == null ? "" : kaynak).getBytes("UTF-8"));
            StringBuilder sb = new StringBuilder();
            for (byte b : d) sb.append(String.format("%02x", b));
            return sb.append(".jpg").toString();
        } catch (Exception e) { return Integer.toHexString(String.valueOf(kaynak).hashCode()) + ".jpg"; }
    }

    /** Kare kırpma + ölçek: kısa kenar hedefe; ölçek ve kırpma kaynağı (x, y, kenar). */
    public static int[] kareKirp(int w, int h) {
        int k = Math.min(w, h);
        return new int[]{(w - k) / 2, (h - k) / 2, k};
    }
    /** 1.4.6b: siyah bant (letterbox) kırpma: satır başına en parlak değer (0-255) -> {üst, alt}; yalnız üst/alt üçte birde. */
    public static int[] bantKirp(int[] satirMaks, int esik) {
        int h = satirMaks.length, t = 0, b = h;
        while (t < h / 3 && satirMaks[t] < esik) t++;
        while (b > h * 2 / 3 && satirMaks[b - 1] < esik) b--;
        return new int[]{t, b};
    }
    /** 1.4.6b: yüz merkezli kare kapak yerleşimi -> {ölçek, x kayması, y kayması}.
     *  Yüz (fx, fy, yükseklik fh) n x n tuvalin tam ortasına gelir; böylece Samsung'un orta bandı (oran ar, ~2.35:1)
     *  da yüzü ortalar. Yüz yoksa (fh <= 0) üst üçte bir ortaya alınır. Boş kalan yer bulanık arka plan. */
    public static double[] yuzYerlesim(int w, int h, double fx, double fy, double fh, int n, double ar) {
        if (fh <= 0) { fx = w / 2.0; fy = h / 3.0; fh = h / 3.0; }
        double bant = n / ar;
        double s = Math.min(Math.max(0.55 * bant / fh, 0.45 * n / w), 3.0 * n / w);
        return new double[]{s, n / 2.0 - fx * s, n / 2.0 - fy * s};
    }
    /** BitmapFactory inSampleSize: hedefin altına düşmeyen en büyük 2'nin kuvveti. */
    public static int ornekleme(int w, int h, int hedef) {
        int s = 1, k = Math.min(w, h);
        while (k / (s * 2) >= hedef) s *= 2;
        return s;
    }
}
