package org.muzik.oynatici;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.ShortBuffer;
import java.util.HashMap;

/** 1.4.8: Akışın ilk maxSn saniyesini çözüp 20 ms'lik log-RMS enerji zarfı döndürür (söz hizalama için).
 *  Her adımda 3 bant iç içe: alçak (<300 Hz), orta (300-2500), yüksek (>2500); tek kutuplu filtreler
 *  (core.ZARF_BANT = 3; Python doğrulaması aynı filtrelerle yapıldı).
 *  Hata/çözülemeyen biçim: boş dizi. Ağ/CPU: yalnızca arka plan iş parçacığından çağrılır. */
public class SesZarf {
    public static final double ADIM = 0.02;

    public static float[] zarf(String url, String ua, double maxSn) {
        MediaExtractor ex = new MediaExtractor();
        MediaCodec kod = null;
        try {
            HashMap<String, String> b = new HashMap<>();
            if (ua != null && ua.length() > 0) b.put("User-Agent", ua);
            ex.setDataSource(url, b);
            int iz = -1; MediaFormat f = null;
            for (int i = 0; i < ex.getTrackCount(); i++) {
                MediaFormat g = ex.getTrackFormat(i);
                String m = g.getString(MediaFormat.KEY_MIME);
                if (m != null && m.startsWith("audio/")) { iz = i; f = g; break; }
            }
            if (iz < 0) return new float[0];
            ex.selectTrack(iz);
            kod = MediaCodec.createDecoderByType(f.getString(MediaFormat.KEY_MIME));
            kod.configure(f, null, null, 0);
            kod.start();
            int sr = f.getInteger(MediaFormat.KEY_SAMPLE_RATE), ch = f.getInteger(MediaFormat.KEY_CHANNEL_COUNT);
            int pencere = Math.max(1, (int) (sr * ADIM));
            int azami = (int) (maxSn / ADIM) + 1;
            float[] out = new float[azami * 3]; int n = 0;
            double t0 = 0, t1 = 0, t2 = 0; int say = 0;
            double a1 = Math.exp(-2 * Math.PI * 300.0 / sr), a2 = Math.exp(-2 * Math.PI * 2500.0 / sr), y1 = 0, y2 = 0;
            MediaCodec.BufferInfo bi = new MediaCodec.BufferInfo();
            boolean girdiBitti = false;
            long sinir = System.currentTimeMillis() + (long) Math.max(25000, maxSn * 300);   // 140 sn -> 42 sn; kısa kalırsa eldeki döner
            while (n < azami && System.currentTimeMillis() < sinir) {
                if (!girdiBitti) {
                    int gi = kod.dequeueInputBuffer(10000);
                    if (gi >= 0) {
                        ByteBuffer gb = kod.getInputBuffer(gi);
                        int boy = ex.readSampleData(gb, 0);
                        if (boy < 0 || ex.getSampleTime() > (long) (maxSn * 1e6)) {
                            kod.queueInputBuffer(gi, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); girdiBitti = true;
                        } else { kod.queueInputBuffer(gi, 0, boy, ex.getSampleTime(), 0); ex.advance(); }
                    }
                }
                int ci = kod.dequeueOutputBuffer(bi, 10000);
                if (ci >= 0) {
                    ByteBuffer cb = kod.getOutputBuffer(ci);
                    if (cb != null && bi.size > 0) {
                        cb.position(bi.offset); cb.limit(bi.offset + bi.size);
                        ShortBuffer s = cb.order(ByteOrder.LITTLE_ENDIAN).asShortBuffer();
                        while (s.remaining() >= ch && n < azami) {
                            double v = 0;
                            for (int k = 0; k < ch; k++) v += s.get();
                            v /= ch;
                            y1 = (1 - a1) * v + a1 * y1; y2 = (1 - a2) * v + a2 * y2;
                            double lo = y1, mi = y2 - y1, hi = v - y2;
                            t0 += lo * lo; t1 += mi * mi; t2 += hi * hi; say++;
                            if (say >= pencere) {
                                out[3 * n] = (float) Math.log1p(Math.sqrt(t0 / say));
                                out[3 * n + 1] = (float) Math.log1p(Math.sqrt(t1 / say));
                                out[3 * n + 2] = (float) Math.log1p(Math.sqrt(t2 / say));
                                n++; t0 = t1 = t2 = 0; say = 0;
                            }
                        }
                    }
                    kod.releaseOutputBuffer(ci, false);
                    if ((bi.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break;
                }
            }
            float[] r = new float[3 * n]; System.arraycopy(out, 0, r, 0, 3 * n); return r;
        } catch (Exception e) {
            return new float[0];
        } finally {
            try { if (kod != null) { kod.stop(); kod.release(); } } catch (Exception e) { }
            try { ex.release(); } catch (Exception e) { }
        }
    }
}
