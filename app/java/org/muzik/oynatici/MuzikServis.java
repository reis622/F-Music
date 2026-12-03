package org.muzik.oynatici;

import android.app.Notification;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

/** Ön plan servisi (mediaPlayback). startForeground HER durumda çağrılır. */
public class MuzikServis extends Service {
    static MuzikServis ornek;
    volatile boolean onPlanda = false;

    @Override public void onCreate() { super.onCreate(); ornek = this; }

    void onPlanaGec() {
        Notification n = null;
        try { n = MuzikMotor.sonBildirim(); } catch (Throwable t) {}
        if (n == null) n = MuzikMotor.yedekBildirim(this);
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(MuzikMotor.NID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
            else startForeground(MuzikMotor.NID, n);
            onPlanda = true;
        } catch (Throwable e) {
            // Android 12+: arka plandan (ör. BT medya tuşu) devamda izin verilmeyebilir.
            // Servisi KAPATMA; yalnızca günlüğe yaz. MediaSession durumu sürer, sonraki
            // izinli girişte (bildirim/etkinlik) tekrar ön plana geçilir.
            android.util.Log.w("Muzik", "startForeground reddedildi; servis açık kalıyor", e);
            onPlanda = false;
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        onPlanaGec();
        return START_NOT_STICKY;
    }

    @Override public void onTaskRemoved(Intent rootIntent) {
        // Çalarken uygulama son kullanılanlardan kaydırılsa da müzik sürer.
        if (!MuzikMotor.caliyorVeyaYukleniyor()) { MuzikMotor.kapat(); stopSelf(); }
    }

    @Override public void onDestroy() { ornek = null; super.onDestroy(); }

    @Override public IBinder onBind(Intent intent) { return null; }
}
