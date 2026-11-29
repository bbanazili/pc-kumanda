r"""Sanal mikrofon yazıcısı: telefon sesini sanal ses aygıtının hoparlör ucuna yazar.
Sürücü ayrı kurulur (örn. AudioMirror, MIT); sanal hoparlöre çalınan ses aynı aygıtın sanal mikrofonundan kayda düşer.
API: yaz(pcm int16 48 kHz mono), kapat().
Varsayılan aygıt değişince WASAPI akışı geçersiz kalabilir; hata olursa akış yeniden açılır, hata OSError olarak döner.
"""
import sounddevice as sd

ANAHTAR = ("claude sanal", "audiomirror")

def cikis_aygiti():
    """WASAPI çıkış aygıtları içinde kendi sanal hoparlörümüzü bul."""
    wasapi = [i for i, h in enumerate(sd.query_hostapis()) if "WASAPI" in h["name"]]
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0 and d["hostapi"] in wasapi and any(a in d["name"].lower() for a in ANAHTAR):
            return i
    raise OSError("Claude Sanal Mikrofon aygıtı bulunamadı")

class SanalMikrofon:
    def __init__(self, hz=48000):
        self.hz = hz; self.s = None; self._ac()

    def _ac(self):
        self.kapat()
        self.s = sd.RawOutputStream(device=cikis_aygiti(), samplerate=self.hz, channels=1, dtype="int16",
                                    latency="low", extra_settings=sd.WasapiSettings(auto_convert=True))
        self.s.start()

    def yaz(self, pcm: bytes):
        try:
            self.s.write(pcm)
        except Exception as e:
            try: self._ac()
            except Exception: pass
            raise OSError("sanal mikrofon yazma: %s" % e)
        return len(pcm)

    def kapat(self):
        try:
            if self.s: self.s.stop(); self.s.close()
        except Exception: pass
        self.s = None
