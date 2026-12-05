"""Odak diktesi (2026-12-01): sağ tetik basılıyken konuş, bırakınca metin ODAKTAKİ pencereye yazılır
(Chrome adres çubuğu, Google arama kutusu, herhangi bir metin alanı). Claude'u öne ALMAZ, Enter basmaz
(metin "enter" kelimesiyle bitiyorsa Enter basılır). Claude diktesi (sol tetik, Ctrl+F13) bundan bağımsızdır.
Akış: ajan, telefonun 48 kHz mono int16 PCM parçalarını ekler -> bitince 16 kHz WAV -> Gemini (Türkçe) -> yaz().
"""
import base64, io, json, re, struct, sys, threading, time, urllib.request
from pathlib import Path

import os
def google_key():  # Gemini API anahtarı ortam değişkeninden: GEMINI_API_KEY
    return os.environ.get("GEMINI_API_KEY") or None

MODELLER = ["gemini-3.1-flash-lite"]  # 12-01 ölçüm: 3.5-flash 3,8 sn, 3.1-lite 1,7 sn; 3-flash-preview 429
ISTEM = ("Sen yalnız konuşmayı yazıya döken bir motorsun; soru cevaplamaz, yorum yapmazsın. "
         "Kayıttaki, mikrofona yakın konuşan kişinin Türkçe konuşmasını kelimesi kelimesine, doğru Türkçe yazımla yaz. "
         "Metin bir web adresine ya da arama kutusuna yazılacak: sonuna nokta koyma, gereksiz büyük harf kullanma. "
         "Arka plandaki TV, radyo ve uzaktaki kişilerin sesini yazma. "
         "Anlaşılır yakın konuşma yoksa konusma_var=false ve metin boş olsun.")
SEMA = {"type": "OBJECT", "properties": {"konusma_var": {"type": "BOOLEAN"}, "metin": {"type": "STRING"}},
        "required": ["konusma_var", "metin"]}
UYDURMA = ("yapay zeka", "yapay zekayım", "metin bulunamadı", "ses dosyalarını", "anlaşılır konuşma yok", "konuşma bulunamadı")
KISA_SN = 0.35   # bundan kısa basış dikte sayılmaz (sağ tetik kısa basış = yeni oturum)
EN_COK_SN = 45   # bırakma gelmezse kayıt kendiliğinden biter
SES_ESIK = 1200  # 16-bit tepe; altı sessizlik sayılır


def wav16(pcm48: bytes) -> bytes:
    """48 kHz mono int16 -> tepe %75'e normalize (en çok 8x) -> 16 kHz WAV."""
    import numpy as np
    a = np.frombuffer(pcm48[: len(pcm48) // 6 * 6], dtype="<i2").astype(np.float32)
    a = a.reshape(-1, 3).mean(axis=1)
    tepe = float(np.abs(a).max()) if len(a) else 0.0
    if tepe > 0: a = a * min(8.0, 0.75 * 32767 / tepe)
    p = np.clip(a, -32768, 32767).astype("<i2").tobytes()
    return (b"RIFF" + struct.pack("<I", 36 + len(p)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
            + b"data" + struct.pack("<I", len(p)) + p)


def tepe_ses(pcm48: bytes) -> float:
    import numpy as np
    a = np.frombuffer(pcm48[: len(pcm48) // 2 * 2], dtype="<i2").astype(np.float32)
    return float(np.abs(a).max()) if len(a) else 0.0


def coz(wav: bytes, log=print):
    anahtar = google_key()
    if not anahtar: raise RuntimeError("Gemini anahtarı yok")
    govde = {"contents": [{"parts": [{"text": ISTEM}, {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(wav).decode()}}]}]}
    son = None
    for model in MODELLER:
        g = dict(govde, generationConfig={"temperature": 0, "responseMimeType": "application/json", "responseSchema": SEMA})
        rq = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                                    data=json.dumps(g).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": anahtar})
        try:
            with urllib.request.urlopen(rq, timeout=8) as r: j = json.load(r)
        except Exception as e:
            son = "%s: %s" % (model, repr(e)[:100]); log("odak gemini hata " + son); continue
        ham = "".join(p.get("text", "") for p in j.get("candidates", [{}])[0].get("content", {}).get("parts", [])).strip()
        try: c = json.loads(ham)
        except Exception: c = {"konusma_var": True, "metin": ham}
        metin = (c.get("metin") or "").strip() if c.get("konusma_var") else ""
        if metin.lower().strip(" .!") in UYDURMA: log("odak: uydurma elendi"); metin = ""
        return metin, model
    raise RuntimeError(son)


_WH = {}
def whisper_yukle():
    from faster_whisper import WhisperModel
    with _WH.setdefault("k", threading.Lock()):
        if "m" not in _WH: _WH["m"] = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=2)


def whisper_coz(wav: bytes):
    """Gemini ulaşılamazsa yerel yedek: faster-whisper base (int8, 2 çekirdek; ~1 sn / 5 sn ses, ilk yükleme ~15 sn)."""
    import tempfile, os
    from faster_whisper import WhisperModel
    whisper_yukle()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f: f.write(wav); ad = f.name
    try:
        seg, _ = _WH["m"].transcribe(ad, language="tr", beam_size=1, vad_filter=True)
        return " ".join(x.text for x in seg).strip(), "whisper-base"
    finally: os.unlink(ad)


def temizle(metin: str):
    """Sondaki 'enter' kelimesi Enter isteği; metin tek satıra indirilir. -> (metin, enter_mi)"""
    metin = re.sub(r"\s+", " ", metin).strip()
    m = re.search(r"[\s,.]*\benter\b[\s.!]*$", metin, re.I)
    enter = bool(m)
    if m: metin = metin[: m.start()].strip()
    return metin, enter


class OdakDikte:
    def __init__(self, yaz, enter, log=print, titre=lambda: None, durum=lambda d, m="": None):
        self.yaz, self.enter, self.log, self.titre, self.durum = yaz, enter, log, titre, durum
        self.aktif = False; self.buf = []; self.t0 = 0.0; self.kilit = threading.Lock()

    def ses_ekle(self, k: bytes):
        if self.aktif: self.buf.append(k)

    def basla(self):
        with self.kilit:
            if self.aktif: return
            self.buf = []; self.t0 = time.time(); self.aktif = True
        self.titre(); self.durum("dinliyor"); self.log("odak dikte basladi")
        threading.Thread(target=self._sinir, args=(self.t0,), daemon=True).start()

    def _sinir(self, t0):
        time.sleep(EN_COK_SN)
        if self.aktif and self.t0 == t0: self.bitir(zorla=True)

    def bitir(self, zorla=False):
        """Bırakıldı. Kısa basışsa False döner (çağıran yeni oturum açar); aksi halde True."""
        with self.kilit:
            if not self.aktif: return True
            self.aktif = False; sure = time.time() - self.t0; pcm = b"".join(self.buf); self.buf = []
        if sure < KISA_SN and not zorla:
            self.log("odak: kisa basis (%.2fs), dikte iptal" % sure); self.durum("gizle"); return False
        threading.Thread(target=self._isle, args=(pcm, sure), daemon=True).start(); return True

    def _isle(self, pcm, sure):
        try:
            self.durum("cozuluyor"); tepe = tepe_ses(pcm)
            if tepe < SES_ESIK: self.log("odak: sessiz (tepe %d, %.1fs)" % (tepe, sure)); self.durum("hata", "ses yok"); return
            t = time.time(); w = wav16(pcm)
            try: metin, model = coz(w, self.log)
            except Exception as e:
                self.log("odak: gemini yok, yerel whisper (%s)" % repr(e)[:60]); metin, model = whisper_coz(w)
            metin, ent = temizle(metin)
            self.log("odak dikte %.1fs ses, %.1fs cozum (%s): %d harf%s" % (sure, time.time() - t, model, len(metin), " +enter" if ent else ""))
            if metin: self.yaz(metin); self.durum("yazildi", metin)
            else: self.durum("hata", "anlaşılmadı")
            if ent: time.sleep(0.15); self.enter()
        except Exception as e:
            self.log("odak hata " + repr(e)[:150]); self.durum("hata", "çözülemedi")


def whisper_isit(log=print):  # ajan açılışında arka planda yükle: ilk yedek kullanımda 15 sn beklenmesin
    def _y():
        try: whisper_yukle(); log("odak: whisper-base hazir")
        except Exception as e: log("odak: whisper yuklenemedi " + repr(e)[:80])
    threading.Thread(target=_y, daemon=True).start()
