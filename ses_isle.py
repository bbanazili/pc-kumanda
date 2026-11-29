r"""Telefon sesi -> sanal mikrofon: kırpmasız otomatik kazanç (2026-11-29).

Sabit 4x kazanç kısık seste uygundu ama yüksek seste (çerçeve rms 20000+) konuşmanın tepelerini kırpıyor,
dikte kelimeleri yanlış yazıyordu.

Kazanc: 20 ms çerçeve tepe zarfı izlenir; kazanç en çok 4x, çerçeve tepesi tam ölçeğin %75'ini geçmez.
Saldırı anında (aynı çerçevede), bırakma yarı ömrü ~0,9 sn. Kazanç değişimi çerçeve boyunca yumuşatılır (çıtırtı yok).
"""
import numpy as np

EN_COK = 4.0       # sessiz/kısık seste eski davranış
HEDEF = 0.75 * 32767
BIRAK = 0.985      # 20 ms başına zarf azalması (~0,9 sn yarı ömür)


class Kazanc:
    def __init__(self):
        self.zarf = 0.0
        self.g = EN_COK

    def isle(self, pcm: bytes) -> bytes:
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        if not len(x):
            return pcm
        tepe = float(np.abs(x).max())
        self.zarf = max(tepe, self.zarf * BIRAK)
        g = min(EN_COK, HEDEF / max(self.zarf, 1.0))
        if g < self.g:  # saldırı: hemen düş (bu çerçevenin tepesi zaten zarfta)
            k = np.full(len(x), g, dtype=np.float32)
        else:           # bırakma: önceki kazançtan yumuşak geçiş
            k = np.linspace(self.g, g, len(x), dtype=np.float32)
        self.g = g
        return np.clip(x * k, -32768, 32767).astype("<i2").tobytes()

    def rms(self, pcm: bytes) -> float:
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        return float(np.sqrt((x * x).mean())) if len(x) else 0.0
