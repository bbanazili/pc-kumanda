package com.tc15.kumanda;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.io.File;

/** 2.1 (2026-12-02): PC'nin sesli okumaları (herhangi bir TTS aracının ürettiği WAV) telefon hoparlöründen de çalınır.
 *  PC WAV'ı adb push ile files/son-okuma.wav'a koyar, Cal alıcısına yayın yollar. Yeni okuma eskisini keser.
 *  Bildirimdeki "Son okumayı çal" aynı dosyayı yeniden çalar. Dikte açılınca (PC "V") susar: mikrofon yanında. */
public class Oynatici {
    static final String TAG = "PCK_OYNAT";
    static MediaPlayer mp;
    static final Handler h = new Handler(Looper.getMainLooper());

    static File dosya(Context c) { return new File(c.getExternalFilesDir(null), "son-okuma.wav"); }

    static void cal(Context c) {
        final Context a = c.getApplicationContext();
        h.post(() -> {
            dur0();
            File f = dosya(a);
            if (!f.exists()) { Log.i(TAG, "dosya yok: " + f); return; }
            try {
                final long t0 = System.currentTimeMillis();
                MediaPlayer m = new MediaPlayer();
                m.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
                m.setDataSource(f.getAbsolutePath());
                m.setOnCompletionListener(x -> { Log.i(TAG, "bitti " + (System.currentTimeMillis() - t0) + " ms"); if (mp == x) { x.release(); mp = null; } });
                m.setOnErrorListener((x, w, e) -> { Log.i(TAG, "hata " + w + "/" + e); if (mp == x) { x.release(); mp = null; } return true; });
                m.prepare();
                m.start(); mp = m;
                Log.i(TAG, "basladi " + f.length() + " bayt, sure " + m.getDuration() + " ms");
            } catch (Exception e) { Log.i(TAG, "acilamadi: " + e); }
        });
    }

    static void dur() { h.post(Oynatici::dur0); }
    static void dur0() {
        if (mp != null) { try { mp.stop(); } catch (Exception ignored) {} mp.release(); mp = null; Log.i(TAG, "durduruldu"); }
    }
}
