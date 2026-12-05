package com.tc15.kumanda;

import android.app.*;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.media.*;
import android.net.wifi.WifiManager;
import android.os.*;
import java.io.*;
import java.net.*;
import java.util.ArrayList;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONObject;

/** 2.0 (2026-11-29): mikrofon sürekli açık, ses PC'ye DOĞRUDAN Wi-Fi'den akar (ADB tüneli 3-7 sn takılıyordu).
 *  Adres sırası: PC'nin ev IP'leri, Tailscale IP'si, en son 127.0.0.1 (adb reverse). Adresler ve anahtar
 *  PC'den /ayar ile (yalnız adb üzerinden) alınır, telefonda saklanır. PC "V" gönderirse kısa titreşim. */
public class Servis extends Service {
    static final int HZ = 48000, PARCA = 1920;  // 20 ms, 48 kHz mono 16 bit
    volatile boolean calis = true;
    final LinkedBlockingQueue<byte[]> giden = new LinkedBlockingQueue<>();
    SharedPreferences ayar; WifiManager.WifiLock wifiKilit;

    @Override public void onCreate() {
        super.onCreate();
        Acilis.adbAc(this);  // kablosuz hata ayıklama hep açık
        ayar = getSharedPreferences("pc", MODE_PRIVATE);
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("k", "PC Kumanda", NotificationManager.IMPORTANCE_LOW));
        Notification n = new Notification.Builder(this, "k").setContentTitle("PC Kumanda")
            .setContentText("Mikrofon PC'ye bağlı").setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, Ana.class), PendingIntent.FLAG_IMMUTABLE))
            .addAction(new Notification.Action.Builder(null, "Son okumayı çal",
                PendingIntent.getService(this, 1, new Intent(this, Servis.class).setAction("CAL"), PendingIntent.FLAG_IMMUTABLE)).build())
            .setOngoing(true).build();
        getExternalFilesDir(null);  // 2.1: PC'nin adb push ile son-okuma.wav koyacağı klasör
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        else startForeground(1, n);
        try {  // Wi-Fi güç tasarrufu paketleri 100-300 ms geciktirir; yüksek performans kilidi
            wifiKilit = ((WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE))
                .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "pckumanda");
            wifiKilit.setReferenceCounted(false); wifiKilit.acquire();
        } catch (Exception ignored) {}
        new Thread(this::mikrofon).start();
        new Thread(this::akis).start();
    }

    void mikrofon() {
        int boy = Math.max(AudioRecord.getMinBufferSize(HZ, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), PARCA);
        while (calis) {
            AudioRecord r = null;
            try {
                r = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, HZ, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, boy * 4);
                r.startRecording();
            } catch (Exception e) {
                if (r != null) try { r.release(); } catch (Exception ignored) {}
                uyu(3000); continue;
            }
            while (calis) {
                byte[] t = new byte[PARCA]; int n = r.read(t, 0, t.length);
                if (n <= 0) break;
                if (n < t.length) t = java.util.Arrays.copyOf(t, n);
                while (giden.size() >= 10) giden.poll();  // ağ takılırsa en eski atılır: gecikme en çok 0,2 sn birikir
                giden.offer(t);
            }
            try { r.stop(); } catch (Exception ignored) {}
            r.release();
            uyu(500);  // mikrofonu başka uygulama tutuyorsa sıkı döngü pil yemesin
        }
    }

    void ayarCek() {  // 127.0.0.1:8790 yalnız adb reverse ile açık; anahtar ağdan alınamaz
        try {
            HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:8790/ayar").openConnection();
            c.setConnectTimeout(2000); c.setReadTimeout(3000);
            if (c.getResponseCode() == 200) {
                JSONObject j = new JSONObject(Ana_oku(c.getInputStream()));
                JSONArray a = j.getJSONArray("pc"); StringBuilder s = new StringBuilder();
                for (int i = 0; i < a.length(); i++) { if (i > 0) s.append(','); s.append(a.getString(i)); }
                ayar.edit().putString("anahtar", j.getString("anahtar")).putString("pc", s.toString()).putInt("port", j.optInt("port", 8791)).apply();
            }
            c.disconnect();
        } catch (Exception ignored) {}
    }

    void akis() {
        long sonAyar = 0;
        while (calis) {
            if (System.currentTimeMillis() - sonAyar > 60000) { ayarCek(); sonAyar = System.currentTimeMillis(); }
            String anahtar = ayar.getString("anahtar", ""); int port = ayar.getInt("port", 8791);
            ArrayList<String> adres = new ArrayList<>();
            if (!anahtar.isEmpty()) for (String p : ayar.getString("pc", "").split(",")) if (!p.isEmpty()) adres.add(p);
            adres.add("127.0.0.1");
            boolean kuruldu = false; String ilk = adres.size() > 1 ? adres.get(0) : null;
            for (String a : adres) {
                if (!calis) break;
                if (gonder(a, port, anahtar, ilk)) { kuruldu = true; break; }  // bağlantı kuruldu ve sonra koptu: baştan dene
            }
            uyu(kuruldu ? 300 : 1000);
        }
    }

    /** PC "N <nonce>" gönderir; telefon "PCK2 <HMAC-SHA256(anahtar, nonce)>" döner, anahtar ağa çıkmaz.
     *  Eski PC ajanı nonce göndermez: yalnız 127.0.0.1'de başlıksız ham sesle devam edilir.
     *  true: bağlantı kurulup ses aktı (sonra koptu). false: bağlanamadı. */
    boolean gonder(String a, int port, String anahtar, String ilkAdres) {
        final boolean yerel = a.equals("127.0.0.1"); final Socket s = new Socket(); boolean akti = false;
        final long[] sonYazma = {System.currentTimeMillis()}; final boolean[] bitti = {false};
        try {
            s.setTcpNoDelay(true);
            s.connect(new InetSocketAddress(a, port), yerel ? 3000 : 1500);
            OutputStream o = s.getOutputStream(); InputStream in = s.getInputStream();
            s.setSoTimeout(yerel ? 1000 : 2000);
            String nonce = null;
            try { String l = satirOku(in); if (l != null && l.startsWith("N ")) nonce = l.substring(2).trim(); } catch (SocketTimeoutException e) { }
            boolean ok = false;
            if (nonce != null) {
                String imza = (yerel || anahtar.isEmpty()) ? "-" : hmac(anahtar, nonce);
                o.write(("PCK2 " + imza + "\n").getBytes("UTF-8")); o.flush();
                try { String l = satirOku(in); ok = "OK".equals(l); } catch (SocketTimeoutException e) { }
            }
            if (!ok && !yerel) return false;   // ağda yanlış makine ya da eski PC ajanı
            s.setSoTimeout(0);
            if (ok) { final InputStream fin = in; new Thread(() -> geriOku(fin)).start(); }
            // Yazma bekçisi: ağ sessizce koparsa write dakikalarca bloklanabilir; 3 sn yazılamazsa soket kapatılır.
            // adb yolundaysak 30 sn'de bir doğrudan adres yoklanır, açıksa doğrudan yola dönülür.
            final String yokla = (yerel && ilkAdres != null) ? ilkAdres : null; final int fport = port;
            new Thread(() -> {
                long sonYoklama = System.currentTimeMillis();
                while (!bitti[0]) {
                    uyu(500);
                    if (System.currentTimeMillis() - sonYazma[0] > 3000) { try { s.close(); } catch (Exception ignored) {} return; }
                    if (yokla != null && System.currentTimeMillis() - sonYoklama > 30000) {
                        sonYoklama = System.currentTimeMillis();
                        try (Socket d = new Socket()) { d.connect(new InetSocketAddress(yokla, fport), 1000); s.close(); return; }
                        catch (Exception ignored) {}
                    }
                }
            }).start();
            giden.clear(); akti = true;
            while (calis) {
                byte[] t = giden.poll(3, TimeUnit.SECONDS);
                if (t == null) break;  // mikrofon durdu
                o.write(t); sonYazma[0] = System.currentTimeMillis();
            }
        } catch (Exception ignored) {
        } finally { bitti[0] = true; try { s.close(); } catch (Exception ignored) {} }
        return akti;
    }

    static String satirOku(InputStream in) throws IOException {  // en çok 120 bayt, '\n' ile biten satır
        StringBuilder b = new StringBuilder(); int c;
        while ((c = in.read()) >= 0 && c != '\n') { b.append((char) c); if (b.length() > 120) return null; }
        return c < 0 && b.length() == 0 ? null : b.toString();
    }
    static String hmac(String anahtar, String nonce) throws Exception {
        javax.crypto.Mac m = javax.crypto.Mac.getInstance("HmacSHA256");
        m.init(new javax.crypto.spec.SecretKeySpec(anahtar.getBytes("UTF-8"), "HmacSHA256"));
        byte[] h = m.doFinal(nonce.getBytes("UTF-8")); StringBuilder s = new StringBuilder();
        for (byte x : h) s.append(String.format("%02x", x & 0xff));
        return s.toString();
    }

    void geriOku(InputStream in) {  // PC -> telefon: "V" = dikte açıldı, kısa titreşim
        try {
            int b;
            while ((b = in.read()) >= 0)
                if (b == 'V') { Oynatici.dur(); ((Vibrator) getSystemService(VIBRATOR_SERVICE)).vibrate(VibrationEffect.createOneShot(80, VibrationEffect.DEFAULT_AMPLITUDE)); }  // dikte açıldı: okuma mikrofona girmesin
        } catch (Exception ignored) {}
    }

    static String Ana_oku(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] t = new byte[4096]; int n;
        while ((n = in.read(t)) > 0) b.write(t, 0, n); return b.toString("UTF-8");
    }
    static void uyu(long ms) { try { Thread.sleep(ms); } catch (InterruptedException ignored) {} }

    @Override public int onStartCommand(Intent i, int f, int id) {
        if (i != null && "CAL".equals(i.getAction())) Oynatici.cal(this);
        return START_STICKY;
    }
    @Override public void onDestroy() {
        calis = false;
        try { if (wifiKilit != null) wifiKilit.release(); } catch (Exception ignored) {}
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent i) { return null; }
}
