"""Odak diktesi göstergesi (2026-12-01): ekranın altında saydam, tıklanmaz, odak ÇALMAZ küçük şerit.
Durumlar: dinliyor (kırmızı nokta + süre) -> çözülüyor -> yazılan metin (2 sn) -> gizlenir.
Tk kendi iş parçacığında çalışır; dışarıdan yalnız göster(durum, metin) çağrılır (kuyruk)."""
import ctypes, queue, threading, time

class Gosterge:
    def __init__(self, log=print):
        self.q = queue.Queue(); self.log = log
        threading.Thread(target=self._dongu, daemon=True).start()

    def goster(self, durum, metin=""): self.q.put((durum, metin))

    def _dongu(self):
        try:
            import tkinter as tk
            r = tk.Tk(); r.overrideredirect(True); r.attributes("-topmost", True); r.attributes("-alpha", 0.82)
            r.configure(bg="#101418"); r.withdraw()
            l = tk.Label(r, text="", fg="#ffffff", bg="#101418", font=("Segoe UI", 14), padx=18, pady=8); l.pack()
            u = ctypes.windll.user32; r.update_idletasks()
            h = u.GetParent(r.winfo_id()) or r.winfo_id()
            st = u.GetWindowLongW(h, -20); u.SetWindowLongW(h, -20, st | 0x80000 | 0x20 | 0x80 | 0x08000000)  # LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE
            S = {"d": "", "t0": 0.0, "gizle": 0.0}
            def konum():
                r.update_idletasks(); w, hh = r.winfo_reqwidth(), r.winfo_reqheight()
                r.geometry("+%d+%d" % ((r.winfo_screenwidth() - w) // 2, r.winfo_screenheight() - hh - 150))
            def tik():
                try:
                    while True:
                        S["d"], m = self.q.get_nowait(); S["t0"] = time.time()
                        if S["d"] == "yazildi": l.config(text="✓ " + (m[:70] + ("…" if len(m) > 70 else "")), fg="#8fe3a0"); S["gizle"] = time.time() + 2.5
                        elif S["d"] == "hata": l.config(text="✗ " + m[:60], fg="#ff9d8f"); S["gizle"] = time.time() + 2.5
                        elif S["d"] == "cozuluyor": l.config(text="… yazıya çevriliyor", fg="#ffd87a"); S["gizle"] = 0
                        elif S["d"] == "gizle": r.withdraw(); S["d"] = ""
                        if S["d"] in ("dinliyor", "cozuluyor", "yazildi", "hata"): r.deiconify(); konum()
                except queue.Empty: pass
                if S["d"] == "dinliyor":
                    l.config(text="● dinliyor  %d sn" % (time.time() - S["t0"]), fg="#ff7b72")
                if S["gizle"] and time.time() > S["gizle"]: r.withdraw(); S["gizle"] = 0; S["d"] = ""
                r.after(200, tik)
            tik(); r.mainloop()
        except Exception as e:
            self.log("gosterge hata " + repr(e)[:100])
