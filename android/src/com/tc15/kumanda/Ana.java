package com.tc15.kumanda;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.RecognitionListener;
import android.view.WindowManager;
import android.webkit.*;
import java.util.ArrayList;
import org.json.JSONObject;

public class Ana extends Activity {
    static final String ADRES = "http://localhost:8790/";
    WebView w; ValueCallback<Uri[]> dosyaCb; SpeechRecognizer sr; String kip = "metin"; Handler h = new Handler();

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        w = new WebView(this);
        WebSettings s = w.getSettings();
        s.setCacheMode(WebSettings.LOAD_NO_CACHE); w.clearCache(true);  // 12-02: panel her açılışta PC'den taze gelsin
        s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setMediaPlaybackRequiresUserGesture(false);
        w.addJavascriptInterface(this, "Android");
        w.setWebViewClient(new WebViewClient() {
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    v.loadData("<body style='background:#111;color:#ccc;font:18px sans-serif;padding:30px'>PC'ye bağlanılamadı.<br>Ajan ve ADB bekleniyor, tekrar deneniyor…</body>", "text/html; charset=utf-8", "utf-8");
                    h.postDelayed(() -> w.loadUrl(ADRES), 3000);
                }
            }
        });
        w.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                dosyaCb = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                startActivityForResult(Intent.createChooser(i, "Dosya seç"), 1);
                return true;
            }
        });
        setContentView(w);
        w.loadUrl(ADRES);
        // Arka plan tetik/ses servisi (uygulama önde olmasa da çalışır)
        startForegroundService(new Intent(this, Servis.class));
    }

    // Diyalogsuz dinleme: kip "dikte" -> sonuc PC'de Claude'a gider, "metin" -> kutuya yazilir
    @JavascriptInterface public void basla(String k) {
        runOnUiThread(() -> {
            kip = k;
            if (sr == null) {
                sr = SpeechRecognizer.createSpeechRecognizer(this);
                sr.setRecognitionListener(new RecognitionListener() {
                    public void onResults(Bundle b) {
                        ArrayList<String> r = b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                        js("sesSonuc(" + JSONObject.quote(r != null && !r.isEmpty() ? r.get(0) : "") + "," + JSONObject.quote(kip) + ")");
                    }
                    public void onPartialResults(Bundle b) {
                        ArrayList<String> r = b.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                        if (r != null && !r.isEmpty()) js("sesAra(" + JSONObject.quote(r.get(0)) + ")");
                    }
                    public void onError(int e) { js("sesHata(" + e + ")"); }
                    public void onReadyForSpeech(Bundle b) { js("sesHazir()"); }
                    public void onBeginningOfSpeech() {} public void onRmsChanged(float f) {}
                    public void onBufferReceived(byte[] x) {} public void onEndOfSpeech() {}
                    public void onEvent(int t, Bundle b) {}
                });
            }
            Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "tr-TR");
            i.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            i.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 10000);
            i.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 10000);
            sr.cancel(); sr.startListening(i);
        });
    }
    @JavascriptInterface public void sonOkuma() { Oynatici.cal(this); }  // 12-02: panel "Son okumayı çal"
    @JavascriptInterface public void okumaDur() { Oynatici.dur(); }
    @JavascriptInterface public void bitir() { runOnUiThread(() -> { if (sr != null) sr.stopListening(); }); }

    @Override protected void onResume() {
        super.onResume();
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO, "android.permission.POST_NOTIFICATIONS"}, 3);
    }

    @JavascriptInterface public void dinle() {
        runOnUiThread(() -> {
            Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "tr-TR");
            i.putExtra(RecognizerIntent.EXTRA_PROMPT, "Konuş");
            try { startActivityForResult(i, 2); } catch (Exception e) { js("sesHata()"); }
        });
    }

    void js(String k) { w.evaluateJavascript(k, null); }

    @Override protected void onActivityResult(int kod, int sonuc, Intent d) {
        if (kod == 1 && dosyaCb != null) {
            Uri[] u = null;
            if (sonuc == RESULT_OK && d != null) {
                if (d.getClipData() != null) {
                    u = new Uri[d.getClipData().getItemCount()];
                    for (int i = 0; i < u.length; i++) u[i] = d.getClipData().getItemAt(i).getUri();
                } else if (d.getData() != null) u = new Uri[]{d.getData()};
            }
            dosyaCb.onReceiveValue(u); dosyaCb = null;
        } else if (kod == 2) {
            ArrayList<String> r = (sonuc == RESULT_OK && d != null) ? d.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS) : null;
            js("sesSonuc(" + JSONObject.quote(r != null && !r.isEmpty() ? r.get(0) : "") + ")");
        }
    }

    @Override public void onBackPressed() { if (w.canGoBack()) w.goBack(); else super.onBackPressed(); }
}
