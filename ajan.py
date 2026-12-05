"""PC Kumanda ajanı v2 (2026-11-29 baştan yazıldı; eski sürüm git geçmişinde).

Neden: ölçümde ADB-Wi-Fi tüneli 3-7 sn takılıyordu (p90 2,7-4,4 sn); doğrudan Wi-Fi p90 0,18 sn.
Ses ve tuşlar artık ADB tünelinden geçmez:
- Ses: telefon uygulaması PC:8791'e doğrudan bağlanır (ev IP, sonra Tailscale, en son adb reverse).
  PC "N <nonce>" gönderir, telefon "PCK2 <HMAC-SHA256(anahtar, nonce)>" döner; anahtar ağa hiç çıkmaz,
  telefona yalnız /ayar ile adb üzerinden verilir. 127.0.0.1 (adb reverse) anahtarsız; eski APK ham ses gönderir.
- Tuşlar: adb getevent (kanıtlanmış yol) + telefondaki "nc -L -p 8792 cat /dev/input/event2" (doğrudan Wi-Fi, ham olay).
  Wi-Fi yolu önce gölgede çalışır, iki yol 3 basışta tutarlı eşleşince işlem yapmaya başlar.
- Bas-konuş: sol tetik basılıyken Ctrl+F13 (Claude Ayarlar > Voice shortcut) basılı tutulur; bırakınca Claude yazar,
  Enter zamanlayıcıyla basılır. Ses+/- oturum geçişi, sağ tetik yeni oturum, sol üst tuş oturum kapanışı.
- Panel: http://localhost:8790 (adb reverse): /ws, /sistem, /gecmis, /ayar.

Çalıştır: py -3 ajan.py          (bekçi: çocuk süreç kapanırsa yeniden başlatır)
Test:     py -3 ajan.py --test   (başka portlar, tuşa/mikrofona dokunmaz, yalnız %TEMP%\\uzak-ajan-test.log)
"""
import asyncio, ctypes, ctypes.wintypes as wt, glob, hmac, json, os, queue, re, secrets, socket, subprocess, sys, threading, time
from pathlib import Path

TEST = "--test" in sys.argv
KOK = Path(__file__).parent
PORT = 8890 if TEST else 8790          # panel (yalnız 127.0.0.1, telefona adb reverse ile)
SES_PORT = 8891 if TEST else 8791      # telefon sesi (0.0.0.0, anahtarlı)
TUS_PORT = 8792                        # telefondaki getevent sunucusu
# Telefonun adb adresleri (ev Wi-Fi, sonra Tailscale). Ortam değişkeni: PCK_TELEFON="192.168.1.50:5555,100.x.y.z:5555"
EV_ADRES = [a.strip() for a in os.environ.get("PCK_TELEFON", "192.168.1.50:5555").split(",") if a.strip()]
EV = 0x08000000  # CREATE_NO_WINDOW
LOG = os.path.expandvars(r"%TEMP%\uzak-ajan-test.log" if TEST else r"%TEMP%\uzak-ajan.log")

def log(m):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S") + ".%03d " % (time.time() % 1 * 1000) + m + "\n")

# ---------------- klavye (SendInput) ----------------
u32 = ctypes.windll.user32
class KI(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]
class _U(ctypes.Union):
    _fields_ = [("ki", KI), ("pad", ctypes.c_byte * 32)]
class INP(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]

def _send(i):
    if TEST: return
    u32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INP))
def tus(vk, up=False):
    i = INP(type=1); i.u.ki = KI(vk, 0, 2 if up else 0, 0, None); _send(i)
def kb(vk, sc, up=False):  # keybd_event: Ctrl+F13 basılı tutma ve Enter (eski sürümde çalışan yol)
    if not TEST: u32.keybd_event(vk, sc, 2 if up else 0, 0)
def unicode_yaz(metin):
    for ch in metin:
        for up in (0, 4):
            i = INP(type=1); i.u.ki = KI(0, ord(ch), 4 | (2 if up else 0), 0, None); _send(i)
VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "backspace": 0x08}
def kombinasyon(k):
    vks = [VK.get(p) or ord(p.upper()) for p in k.lower().split("+")]
    for v in vks: tus(v)
    for v in reversed(vks): tus(v, True)

# ---------------- Claude penceresi ----------------
def pencere_adi():
    n = ctypes.create_unicode_buffer(64); u32.GetWindowTextW(u32.GetForegroundWindow(), n, 64); return n.value
def claude_one():
    if TEST: return
    bulunan = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if u32.IsWindowVisible(h):
            n = ctypes.create_unicode_buffer(64); u32.GetWindowTextW(h, n, 64)
            if n.value == "Claude": bulunan.append(h)
        return True
    u32.EnumWindows(cb, 0)
    if not bulunan:
        os.startfile(r"shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude"); time.sleep(4); return
    h = bulunan[0]
    if u32.GetForegroundWindow() != h:
        u32.ShowWindow(h, 3); tus(0x12); u32.SetForegroundWindow(h); tus(0x12, True); time.sleep(0.3)

GECIS = {"p": None, "kilit": threading.Lock()}
def _gecis_oku(p):
    for l in p.stdout: log("gecis: " + l.decode("utf-8", "replace").strip()[-120:])
def oturum_gecis(geri):  # kenar çubuğu, UI Automation; PowerShell süreci sürekli açık (~100 ms)
    if TEST: log("TEST oturum_gecis %s" % geri); return
    with GECIS["kilit"]:
        p = GECIS["p"]
        if p is None or p.poll() is not None:
            p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(KOK / "oturum-gecis.ps1")],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=EV)
            GECIS["p"] = p; threading.Thread(target=_gecis_oku, args=(p,), daemon=True).start()
        try: p.stdin.write(b"-1\n" if geri else b"1\n"); p.stdin.flush()
        except Exception as e: log("gecis hata: %s" % e); GECIS["p"] = None
def yeni_oturum():  # "New session" düğmesi UI Automation ile (fare yok)
    if TEST: log("TEST yeni_oturum"); return
    claude_one()
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(KOK / "yeni-oturum.ps1")], creationflags=EV)
# Kapanış tuşu yalnız komutu yazar (varsayılan /kapat; PCK_KAPANIS ile değiştirilebilir).
KAPANIS = os.environ.get("PCK_KAPANIS", "/kapat")
def dikte_yaz(metin):
    if TEST: log("TEST dikte_yaz " + metin[:40]); return
    if not claude_onde(): log("dikte_yaz atlandi: Claude onde degil"); return
    unicode_yaz(metin); time.sleep(0.25); kombinasyon("enter")

# ---------------- Claude komut düğmeleri (12-02) ----------------
# Panelden yönetici oturumuna komut. Güvenlik: önde TEK oturum ve adı PCK_OTURUM (varsayılan "Ajan yöneticisi") olmalı, yazma kutusu boş olmalı
# (claude-komut.ps1, UI Automation); değilse hiçbir şey yazılmaz, telefona iki kısa titreşim + panelde uyarı.
# (metin, Enter): Enter=False olanlar argüman ister ya da ücretli/kalıcı: yalnız yazılır, kullanıcı tamamlar.
KOMUT = {"compact": ("/compact", True), "konus": ("konuş", True), "durum": ("durum ne?", True), "evet": ("Evet", True),
         "plan": ("/plan ", False), "goal": ("/goal ", False), "loop": ("/loop ", False), "schedule": ("/schedule ", False),
         "ultra": ("/code-review ultra", False),
         "e_low": ("/effort low", True), "e_medium": ("/effort medium", True), "e_high": ("/effort high", True),
         "e_xhigh": ("/effort xhigh", True), "e_max": ("/effort max", True),
         # orkestra: mod = effort; zincir düğmeleri yalnız başlangıç metni yazar
         "k_kalite": ("/effort high", True), "k_tasarruf": ("/effort medium", True),
         "z_arastirma": ("Orkestra · Araştırma/rapor zinciri (Neon → DeepSeek → Opus → denetçi): ", False),
         "z_site": ("Orkestra · Site zinciri (DeepSeek → Sonnet → Opus → Codex sol + claude-seo → denetçi): ", False),
         "z_teklif": ("Orkestra · Teklif/mail zinciri (Claude veri → Sonnet → DeepSeek → denetçi → kullanıcı onayı): ", False),
         "z_sosyal": ("Orkestra · Sosyal gönderi zinciri (Neon → Sonnet → Codex görsel → gemini-lite → denetçi): ", False),
         "z_kod": ("Orkestra · Kod/otomasyon zinciri (Nemotron / Opus → gemini-flash → Codex sol/astra): ", False),
         "z_video": ("Orkestra · Video zinciri (DeepSeek → Opus → Sonnet → hyperframes → gemini-lite → denetçi): ", False),
}
# 12-02: model, Claude'un kendi model menüsünden seçilir (adlar ekrandan doğrulandı; /model yazmak varsayılanı kalıcı değiştirirdi)
MODEL = {"m_fable": "Fable 5.2", "m_opus": "Opus 5.5", "m_sonnet": "Sonnet 5.5", "m_haiku": "Haiku 5.5"}
CK_KILIT = threading.Lock()
def _ck_ps(*a):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(KOK / "claude-komut.ps1"), *a],
                       capture_output=True, timeout=20, creationflags=EV)
    return r.stdout.decode("utf-8", "replace").strip()
def ck_bilgi(m, hata=False):
    yayinla({"ck": m, "hata": hata}); log("ck: " + m)
    if hata:
        titresim(); time.sleep(0.25); titresim()
def claude_komut(k, kuru=False):
    with CK_KILIT:
        if k == "sus":  # telefondaki okumayı ve sıcak servis kuyruğunu durdur (yazı yok)
            # isteğe bağlı: PCK_SUS_KOMUT="betik1.py --dur;betik2.py --dur" (sesli okuma araçlarını durdurur)
            for a in [x.split() for x in os.environ.get("PCK_SUS_KOMUT", "").split(";") if x.strip()]:
                subprocess.run([sys.executable, *a], capture_output=True, timeout=20, creationflags=EV)
            return ck_bilgi("Okuma durduruldu")
        if k == "model":
            return yayinla({"model": _ck_ps("model")})
        if k in MODEL:
            claude_one(); time.sleep(0.2)
            r = _ck_ps("modelsec", "-Hedef", MODEL[k], *(["-Kuru"] if kuru else []))
            if not r.startswith("OK"): return ck_bilgi(r.replace("HATA: ", "") or "model menüsü cevap vermedi", True)
            yayinla({"model": _ck_ps("model")})
            return ck_bilgi(("[kuru] " if kuru else "") + "Model: " + MODEL[k] + ("" if kuru else " seçildi"))
        if k != "dur" and k not in KOMUT: return ck_bilgi("Bilinmeyen komut: " + k, True)
        claude_one(); time.sleep(0.2)
        r = _ck_ps("kontrol", *([] if k == "dur" else ["-Bos"]))
        if r != "OK": return ck_bilgi(r.replace("HATA: ", "") or "denetim cevap vermedi", True)
        if k == "dur":
            if not kuru: kombinasyon("esc")
            return ck_bilgi("Durdur (Esc)" + (" [kuru]" if kuru else ""))
        metin, enter = KOMUT[k]
        unicode_yaz(metin); time.sleep(0.35)
        yazilan = _ck_ps("deger").strip()
        if yazilan != metin.strip():  # başka yere gittiyse ya da eksikse Enter basma
            return ck_bilgi("Yazılan doğrulanamadı: '%s'" % yazilan[:40], True)
        if kuru:
            kombinasyon("ctrl+a"); kombinasyon("backspace")
            return ck_bilgi("[kuru] '%s' yazıldı, doğrulandı, silindi (Enter yok)" % metin.strip())
        if enter:
            # 12-02: "/" komutlarında öneri menüsü açılır; ilk Enter menüden seçer, kutuda komut kalırsa ikinci Enter gönderir
            if metin.startswith("/"): time.sleep(0.4)
            kombinasyon("enter")
            for deneme in range(4):
                time.sleep(0.7); kalan = _ck_ps("deger").strip()
                if not kalan: break
                ilk = metin.strip().split()[0].lstrip("/")  # 12-02 05:53: menü seçimi "/" kaldırıp "compact" bırakır; ikinci Enter gerekir
                if deneme == 3 or not kalan.lstrip("/").startswith(ilk):  # başka metin ya da boşalmadı: dokunma
                    return ck_bilgi("Gönderilemedi, kutuda: '%s'" % kalan[:40], True)
                log("ck: kutuda kaldi '%s', tekrar Enter" % kalan[:40]); kombinasyon("enter")
            time.sleep(0.5); yayinla({"model": _ck_ps("model")})
        ck_bilgi(("Gönderildi: " if enter else "Yazıldı, sen tamamla: ") + metin.strip())

# ---------------- ADB ----------------
ADB = next((a for a in [os.path.expandvars(r"%LOCALAPPDATA%\platform-tools\adb.exe")] +
            glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Google.PlatformTools*\platform-tools\adb.exe"))
            if os.path.exists(a)), "adb")
def adb(*a, t=15):
    try: return subprocess.run([ADB, *a], capture_output=True, text=True, timeout=t, creationflags=EV).stdout
    except Exception: return ""
def cihaz_bul():
    hazir = adb("devices")
    for c in EV_ADRES:
        if re.search(re.escape(c) + r"\s+device", hazir): return c
    for c in EV_ADRES:
        adb("disconnect", c, t=5); adb("connect", c, t=8)
        if re.search(re.escape(c) + r"\s+device", adb("devices")): return c
    return kablosuz_kopru()

# 11-29: telefon yeniden başlayınca 5555 kapanır, kablosuz hata ayıklama rastgele porta geçer. PC eşleşmiş olduğundan
# kod gerekmez: mDNS ya da port taramasıyla TLS portu bulunur, bağlanıp tcpip 5555 açılır. Zayıf PC: en çok 5 dk'da bir.
KOPRU = {"son": 0.0}
def kablosuz_kopru():
    # 12-01: mDNS denemesi ucuz, her turda yapılır (yeniden başlatma sonrası ~4 dk beklemeyi kaldırır);
    # yalnız ağır port taraması 5 dk'da bir.
    ip = EV_ADRES[0].split(":")[0]
    if subprocess.run(["ping", "-n", "1", "-w", "800", ip], capture_output=True, creationflags=EV).returncode: return None
    adaylar = ["%s:%s" % m.groups() for m in re.finditer(r"_adb-tls-connect\._tcp\s+([\d.]+):(\d+)", adb("mdns", "services", t=5))
               if m.group(1) == ip]
    if not adaylar:
        if time.time() - KOPRU["son"] < 300: return None
        KOPRU["son"] = time.time()
        acik = []
        def dene(p):
            try:
                with socket.create_connection((ip, p), 0.4): acik.append(p)
            except OSError: pass
        for bas in range(30000, 50000, 200):
            ts = [threading.Thread(target=dene, args=(p,)) for p in range(bas, bas + 200)]
            for t in ts: t.start()
            for t in ts: t.join()
            if acik: break
        adaylar = ["%s:%d" % (ip, p) for p in acik]
    for a in adaylar:
        adb("connect", a, t=8)
        if re.search(re.escape(a) + r"\s+device", adb("devices")):
            adb("-s", a, "tcpip", "5555", t=10); time.sleep(3); adb("disconnect", a, t=5)
            adb("connect", EV_ADRES[0], t=8); log("kopru: %s -> 5555" % a)
            return EV_ADRES[0] if re.search(re.escape(EV_ADRES[0]) + r"\s+device", adb("devices")) else a
    return None

# ---------------- anahtar ve PC adresleri ----------------
def anahtar_oku():
    f = Path(os.path.expandvars(r"%LOCALAPPDATA%\PC-Kumanda\anahtar.txt"))
    try:
        a = f.read_text(encoding="utf-8").strip()
        if len(a) >= 16: return a
    except OSError: pass
    f.parent.mkdir(parents=True, exist_ok=True); a = secrets.token_hex(16); f.write_text(a, encoding="utf-8"); return a
ANAHTAR = anahtar_oku()
def pc_adresleri():  # ev ağı önce, Tailscale (100.64.0.0/10) sonra
    import psutil
    lan, ts = [], []
    for ad, liste in psutil.net_if_addrs().items():
        if any(x in ad.lower() for x in ("vethernet", "virtualbox", "vmware", "loopback")): continue
        for a in liste:
            if a.family != socket.AF_INET or a.address.startswith(("127.", "169.254.")): continue
            p = [int(x) for x in a.address.split(".")]
            (ts if p[0] == 100 and 64 <= p[1] < 128 else lan).append(a.address)
    return lan + ts

# ---------------- ses: telefon -> Claude Sanal Mikrofon ----------------
YAZ = queue.Queue()
PTT = {"aktif": False}            # Ctrl+F13 basılı: ses atılmaz
SES = {"c": None, "kaynak": "", "yeni": False, "kilit": threading.Lock()}
OLCUM = {"kmax": 0, "atilan": 0, "rms": 0.0}

def _rms(k):
    import numpy as np
    p = np.frombuffer(k, dtype="<i2").astype(np.float32); return float(np.sqrt((p * p).mean())) if len(p) else 0.0
try:  # 11-29 "Dikte doğruluğu" oturumu: kırpmasız otomatik kazanç (sabit 4x gündüz sesi kırpıyordu)
    from ses_isle import Kazanc as _Kazanc
    _KZ = _Kazanc(); _kazanc = _KZ.isle
except Exception:
    def _kazanc(k):
        import numpy as np
        return np.clip(np.frombuffer(k, dtype="<i2").astype(np.float32) * 4.0, -32768, 32767).astype("<i2").tobytes()

def yazici():
    # Sanal mikrofon her an açık. Tuş basılı değilken kuyruk 2 parçayı (40 ms) geçmez: gecikme birikmez.
    # Basılıyken konuşma atılmaz; gerideyse yalnız sessiz parçalar atlanır.
    m = None
    while True:
        k = YAZ.get(); q = YAZ.qsize()
        if q > OLCUM["kmax"]: OLCUM["kmax"] = q
        y = _kazanc(k)  # her parça kazançtan geçer: atılan parçada da zarf güncel kalsın, basışta kazanç doğru başlasın
        if not PTT["aktif"]:  # Claude bu sırada dinlemiyor; atmak konuşma kaybettirmez, yalnız gecikmeyi sıfırlar
            if q > 2: OLCUM["atilan"] += 1; continue
        else:  # 11-29 dikte doğruluğu: kısık heceler atılmasın, yalnız sessizlik (eşikler o oturumun ölçümünden)
            r = _rms(k)
            if q > 60 or (q > 30 and r < 800) or (q > 8 and r < 250): OLCUM["atilan"] += 1; continue
        if TEST: continue
        try:
            if m is None:
                from sanal_mikrofon import SanalMikrofon
                m = SanalMikrofon(); log("mikrofon: Claude Sanal Mikrofon")
            m.yaz(y)
        except Exception as e:
            log("mikrofon hata " + repr(e)[:120]); m = None; time.sleep(0.5)

def ses_sunucu():
    sv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    while True:
        try: sv.bind(("0.0.0.0", SES_PORT)); break
        except OSError as e: log("ses portu bekleniyor: %s" % e); time.sleep(2)
    sv.listen(4)
    while True:
        c, a = sv.accept()
        threading.Thread(target=ses_baglanti, args=(c, a[0]), daemon=True).start()

def ses_baglanti(c, ip):
    import hashlib
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    yerel = ip.startswith("127.")
    try:
        nonce = secrets.token_hex(16).encode(); c.sendall(b"N " + nonce + b"\n")
        c.settimeout(3); ilk = c.recv(4096)
        if not ilk: c.close(); return                       # boş bağlantı (tarama, yoklama): akışı bozmaz
        if ilk.startswith(b"PCK2 "):
            t0 = time.time()
            while b"\n" not in ilk:                          # başlık parçalı gelebilir; süre ve boy sınırlı
                if len(ilk) > 200 or time.time() - t0 > 3: raise OSError("baslik")
                v = c.recv(200)
                if not v: raise OSError("baslikta koptu")
                ilk += v
            satir, _, artik = ilk.partition(b"\n")
            beklenen = hmac.new(ANAHTAR.encode(), nonce, hashlib.sha256).hexdigest().encode()
            if not yerel and not hmac.compare_digest(satir[5:].strip(), beklenen):
                log("ses: yanlis anahtar " + ip); c.close(); return
            c.sendall(b"OK\n"); yeni = True
        elif yerel: artik = ilk; yeni = False              # eski APK: anahtarsız ham ses (adb reverse güvenli)
        else: log("ses: anahtarsiz ag baglantisi reddedildi " + ip); c.close(); return
    except Exception as e:
        log("ses el sikisma hata %s %s" % (ip, repr(e)[:60])); c.close(); return
    kaynak = "adb" if yerel else ("tailscale" if ip.startswith("100.") else "wifi") + " " + ip
    with SES["kilit"]:
        eski = SES["c"]; SES.update(c=c, kaynak=kaynak, yeni=yeni)
    if eski:
        try: eski.close()
        except OSError: pass
    log("ses baglandi: %s%s" % (kaynak, "" if yeni else " (eski APK)"))
    c.settimeout(5)  # telefon sürekli akıtır; 5 sn veri yoksa bağlantı ölü
    try:
        while True:
            while len(artik) >= 1920:
                k, artik = artik[:1920], artik[1920:]; YAZ.put(k); ODAK.ses_ekle(k)
                if PTT["aktif"]:
                    r = _rms(k)
                    if r > OLCUM["rms"]: OLCUM["rms"] = r
            v = c.recv(16384)
            if not v: break
            artik += v
    except Exception as e: log("ses koptu %s: %s" % (kaynak, repr(e)[:80]))
    with SES["kilit"]:
        if SES["c"] is c: SES.update(c=None, kaynak="")
    try: c.close()
    except OSError: pass

def titresim():
    if TEST: return
    c = SES["c"]
    if c and SES["yeni"]:
        try: c.sendall(b"V"); return
        except OSError: pass
    d = CIHAZ.get("c")  # eski APK: adb ile
    if d: subprocess.Popen([ADB, "-s", d, "shell", "cmd", "vibrator_manager", "synced", "-f", "oneshot", "80"], creationflags=EV)

def olcer():  # dakikada bir özet; gereksiz satır yok
    while True:
        time.sleep(60)
        log("olcum: ses %s, tus %s, en yuksek kuyruk %d, atilan %d" % (SES["kaynak"] or "YOK", TUS_KANAL["k"] or "YOK", OLCUM["kmax"], OLCUM["atilan"]))
        OLCUM.update(kmax=0, atilan=0)

# ---------------- bas-konuş (Claude Voice shortcut = Ctrl+F13) ----------------
TUS_OLAY = queue.Queue()
ENTER = {"no": 0, "birak": 0.0, "bekliyor": False}
ENTER_KILIT = threading.Lock()
def claude_onde():  # odak alınamadıysa Enter/metin başka pencereye gitmesin (ör. terminal)
    if TEST or pencere_adi() == "Claude": return True
    claude_one(); time.sleep(0.2)
    return pencere_adi() == "Claude"
def ptt_enter(neden=""):
    if not claude_onde(): log("ptt enter atlandi: on pencere " + pencere_adi()[:30]); return
    kb(0x0D, 0x1c); kb(0x0D, 0x1c, True); log("ptt enter" + neden)
def enter_zamanla(gecikme):
    with ENTER_KILIT:
        ENTER["no"] += 1; no = ENTER["no"]; ENTER["birak"] = time.time(); ENTER["bekliyor"] = True
    def _bekle():
        time.sleep(gecikme)
        with ENTER_KILIT:
            if ENTER["no"] != no or not ENTER["bekliyor"]: return
            ENTER["bekliyor"] = False
        try: ptt_enter()                     # kilit dışında: pencere öne alınırken yeni basış beklemesin
        except Exception as e: log("enter hata " + repr(e)[:100])
    threading.Thread(target=_bekle, daemon=True).start()
def enter_yeni_basis():
    # Bekleyen Enter varken yeni basış: <0,6 sn ise aynı mesajın devamı; değilse önceki yazıyı önce gönder.
    with ENTER_KILIT:
        if not ENTER["bekliyor"]: return
        ENTER["bekliyor"] = False; gecen = time.time() - ENTER["birak"]
    if gecen < 0.6: log("ptt devam (%.2fs): mesaj birlesik" % gecen); return
    try: ptt_enter(" erken (%.2fs, yeni basis)" % gecen); time.sleep(0.12)
    except Exception as e: log("enter hata " + repr(e)[:100])
def tuslari_birak():  # açılışta/kapanışta: önceki süreç basılıyken öldüyse Ctrl/F13/Alt aşağıda kalmasın
    for vk, sc in ((0x7C, 0x64), (0x11, 0x1d), (0x12, 0x38)): kb(vk, sc, True)
PTT_EN_COK = 60  # sn; bırakma hiç gelmezse (kopma, panel kapandı) dikte kendiliğinden kapanır
def ptt_dongu():
    basili = False; bas_t = time.time()
    while True:
        try: olay, zaman = TUS_OLAY.get(timeout=1)
        except queue.Empty:
            if basili and time.time() - bas_t > PTT_EN_COK:
                log("ptt: %d sn sinir, birakiliyor" % PTT_EN_COK); TUS["basili"] = False; TUS_OLAY.put(("birak", time.time()))
            continue
        try:
            if olay == "bas" and not basili:
                enter_yeni_basis()
                if pencere_adi() != "Claude": claude_one()
                PTT["aktif"] = True; OLCUM["rms"] = 0.0
                kb(0x11, 0x1d); kb(0x7C, 0x64); basili = True; bas_t = time.time()
                titresim(); log("ptt bas %.2fs (ses %s)" % (time.time() - zaman, SES["kaynak"] or "YOK"))
            elif olay == "birak" and basili:
                try:  # tuş sekmesi: 0,1 sn içinde yeniden basıldıysa bırakma sayılmaz
                    o2 = TUS_OLAY.get(timeout=0.1)
                    if o2[0] == "bas": continue
                except queue.Empty: pass
                t = time.time()
                while YAZ.qsize() > 2 and time.time() - t < 0.6: time.sleep(0.02)  # kalan ses Claude'a geçsin
                kb(0x7C, 0x64, True); kb(0x11, 0x1d, True); basili = False; PTT["aktif"] = False
                sure = time.time() - bas_t; gecikme = max(1.5, min(3.0, 1.2 + 0.06 * sure))
                log("ptt birak %.2fs (basili %.1fs, ses rms %d, enter %.1fs sonra)" % (time.time() - zaman, sure, OLCUM["rms"], gecikme))
                enter_zamanla(gecikme)
        except Exception as e: log("ptt hata " + repr(e)[:120])

# ---------------- odak diktesi (12-01): sağ tetik basılı = konuş, bırakınca metin ODAKTAKİ pencereye yazılır ----------------
# Claude'u öne almaz, Enter basmaz ("enter" diye bitirirsen basar). Kısa basış (<0,35 sn) eskisi gibi yeni oturum açar.
from odak_dikte import OdakDikte, whisper_isit
try:
    from odak_widget import Gosterge
    _GOST = None if TEST else Gosterge(log)
except Exception as _e: _GOST = None
def _odak_yaz(metin):
    if TEST: log("TEST odak yaz " + metin[:40]); return
    log("odak yaziliyor -> pencere: " + pencere_adi()[:40]); unicode_yaz(metin)
def _odak_enter():
    if not TEST: kb(0x0D, 0x1c); kb(0x0D, 0x1c, True)
ODAK = OdakDikte(_odak_yaz, _odak_enter, log, lambda: threading.Thread(target=titresim, daemon=True).start(),
             lambda d, m="": _GOST.goster(d, m) if _GOST else None)
ODAK_T = {"basili": False}
if not TEST: whisper_isit(log)

def odak_kisayol():  # 12-01: Ctrl+Alt+D = odak diktesi aç/kapa (telefon tetikleri dolu); ses yine telefon mikrofonundan
    if TEST: return
    if not u32.RegisterHotKey(None, 77, 0x1 | 0x2 | 0x4000, 0x44): log("kisayol Ctrl+Alt+D kaydedilemedi"); return
    log("kisayol Ctrl+Alt+D hazir"); m = wt.MSG()
    while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        if m.message == 0x312:
            try:
                if not ODAK.aktif: ODAK_T["basili"] = True; ODAK.basla()
                else: ODAK_T["basili"] = False; ODAK.bitir(zorla=True)
            except Exception as e: log("kisayol hata " + repr(e)[:100])

def odak_fare():  # 12-01: sol+sağ fare tuşu AYNI ANDA basılı = odak diktesi, bırakınca biter. Düşük seviye fare kancası.
    if TEST: return
    LRESULT = ctypes.c_ssize_t
    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
    u32.CallNextHookEx.restype = LRESULT; u32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    u32.SetWindowsHookExW.restype = wt.HHOOK; u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
    S = {"L": False, "R": False, "akor": False, "yutL": False, "yutR": False}
    def kanca(n, w, l):
        try:
            if n == 0:
                if w == 0x201:   # sol bas
                    S["L"] = True
                    if S["R"] and not S["akor"]: S["akor"] = True; S["yutL"] = True; ODAK_T["basili"] = True; ODAK.basla(); return 1
                elif w == 0x204:  # sağ bas
                    S["R"] = True
                    if S["L"] and not S["akor"]: S["akor"] = True; S["yutR"] = True; ODAK_T["basili"] = True; ODAK.basla(); return 1
                elif w in (0x202, 0x205):  # sol / sağ bırak
                    sol = w == 0x202; S["L" if sol else "R"] = False
                    yut = S["yutL" if sol else "yutR"]; S["yutL" if sol else "yutR"] = False
                    if S["akor"]:
                        S["akor"] = False; ODAK_T["basili"] = False; threading.Thread(target=ODAK.bitir, daemon=True).start()
                    if yut: return 1
        except Exception: pass
        return u32.CallNextHookEx(None, n, w, l)
    ref = HOOKPROC(kanca)  # referans tutulmalı
    h = u32.SetWindowsHookExW(14, ref, None, 0)
    if not h: log("fare kancasi kurulamadi"); return
    log("fare akoru (sol+sag) hazir"); m = wt.MSG()
    while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0: pass

# ---------------- tuşlar ----------------
TUS = {"basili": False}
def tus_isle(k, durum):
    yayinla({"tus": k, "durum": durum})
    if k == "BTN_TL2":
        if durum == "DOWN" and not TUS["basili"]: TUS_OLAY.put(("bas", time.time()))
        elif durum == "UP" and TUS["basili"]: TUS_OLAY.put(("birak", time.time()))
        TUS["basili"] = durum == "DOWN"; return
    if k == "BTN_TR":
        if durum == "DOWN" and not ODAK_T["basili"]: ODAK_T["basili"] = True; ODAK.basla()
        elif durum == "UP" and ODAK_T["basili"]:
            ODAK_T["basili"] = False
            if not ODAK.bitir(): yeni_oturum()
        return
    if durum != "DOWN": return
    if k == "KEY_VOLUMEUP": oturum_gecis(True)
    elif k == "KEY_VOLUMEDOWN": oturum_gecis(False)
    elif k == "BTN_TL":
        if TEST: log("TEST kapanis"); return
        if not claude_onde(): log("kapanis atlandi: Claude onde degil"); return
        # "/" komut menüsü açar: ilk Enter menüden seçer, ikinci Enter gönderir (11-30 "ENTER BASMIYOR"). Boş kutuda ikinci Enter zararsız.
        unicode_yaz(KAPANIS); time.sleep(0.8); kombinasyon("enter"); time.sleep(0.6); kombinasyon("enter"); log("kapanis yazildi: /kapat + 2 enter")
# Tuşlar İKİ yoldan birden dinlenir:
#  - adb: "adb shell getevent -lt" (eski ajanın kanıtlanmış yolu; ADB tüneli takılınca gecikir)
#  - wifi/tailscale: telefondaki "nc -L -p 8792 cat /dev/input/event2" sunucusu, ham çekirdek olayı
#    (getevent sokete 4 KB dolana kadar tamponluyordu; cat tamponsuz). arm64 input_event: sn usn tip kod deger = 24 bayt.
# Güvenlik: Wi-Fi yolu önce GÖLGE kipindedir (yalnız günlük). Aynı basışlar iki yoldan gelip 3 kez tutarlı saat farkıyla
# eşleşince doğrulanır ve işlem yapar; o andan sonra hangi yol önce gelirse o işlenir, ikincisi atlanır.
import struct, collections
OLAY = struct.Struct("<qqHHi")
TUS_ADI = {114: "KEY_VOLUMEDOWN", 115: "KEY_VOLUMEUP", 0x136: "BTN_TL", 0x137: "BTN_TR", 0x138: "BTN_TL2"}
TUS_KOD = {v: k for k, v in TUS_ADI.items()}
SON_TS = {}  # tuş başına son işlenen olayın (adb saatiyle) damgası
ESLE = {"kilit": threading.Lock(), "son": collections.deque(maxlen=200), "ofset": None, "ornek": [], "dogru": False}
KANALLAR = set()
TUS_KANAL = {"k": ""}
def _kanal_yaz(): TUS_KANAL["k"] = "+".join(sorted(KANALLAR)) + ("" if ESLE["dogru"] else " (wifi golge)")
def olay_isle(ts_us, kod, deger, kanal):
    """ts_us: çekirdek zaman damgası (mikrosaniye). Kayıtlar: [varis, kanal, ts_us, kod, deger, islendi]"""
    simdi = time.time(); ad = TUS_ADI[kod]; durum = "DOWN" if deger else "UP"; wifi = kanal != "adb"
    with ESLE["kilit"]:
        es = None
        for r in reversed(ESLE["son"]):
            if (r[1] != "adb") == wifi or r[3] != kod or r[4] != deger or r[6]: continue
            if ESLE["dogru"]:
                fark = (ts_us - r[2]) if not wifi else (r[2] - ts_us)  # adb - wifi
                if abs(fark - ESLE["ofset"]) <= 3000: es = r; break
            elif simdi - r[0] < 3: es = r; break
        kayit = [simdi, kanal, ts_us, kod, deger, False, False]
        if es:
            es[6] = kayit[6] = True  # eşleşti
            fark = (ts_us - es[2]) if not wifi else (es[2] - ts_us)
            log("  (%s ayni olay %+.2fs sonra%s)" % (kanal, simdi - es[0], "" if ESLE["dogru"] else ", saat farki %d us" % fark))
            if not ESLE["dogru"]:
                ESLE["ornek"].append(fark); o = ESLE["ornek"][-3:]
                if len(o) == 3 and max(o) - min(o) <= 3000:
                    ESLE.update(dogru=True, ofset=sorted(o)[1]); _kanal_yaz(); log("tus: wifi yolu dogrulandi (saat farki %d us), artik islem yapar" % ESLE["ofset"])
            ESLE["son"].append(kayit)
            if es[5]: return              # ilk gelen zaten işlendi
            if not wifi or ESLE["dogru"]: # gölge wifi önce gelmişti: şimdi adb ile işle
                ts_adb = ts_us + (ESLE["ofset"] if wifi else 0)
                if ts_adb <= SON_TS.get(kod, 0): return
                SON_TS[kod] = ts_adb; kayit[5] = True
        else:
            ESLE["son"].append(kayit)
            if wifi and not ESLE["dogru"]:
                log("%s %s [%s golge]" % (ad, durum, kanal)); return
            ts_adb = ts_us + (ESLE["ofset"] if wifi else 0)  # adb saatine çevrilmiş damga
            if ts_adb <= SON_TS.get(kod, 0):  # wifi DOWN'u kaçırıp UP'u aldıysa geç gelen adb DOWN sahte basış yapmasın
                log("%s %s [%s] eski olay atlandi" % (ad, durum, kanal)); return
            SON_TS[kod] = ts_adb
            kayit[5] = True
    log("%s %s [%s]" % (ad, durum, kanal))
    try: tus_isle(ad, durum)
    except Exception as e: log("tus hata " + repr(e)[:120])
def kanal_kapandi(kanal):
    KANALLAR.discard(kanal); _kanal_yaz()
    etkin = [k for k in KANALLAR if k == "adb" or ESLE["dogru"]]
    if not etkin and TUS["basili"]:  # işlem yapan yol kalmadıysa basılı tuş takılı kalmasın
        TUS["basili"] = False; TUS_OLAY.put(("birak", time.time()))
def ham_oku(okuma, kanal):  # wifi: 24 baytlık ham kayıtlar
    artik = b""
    while True:
        v = okuma(4096)
        if not v: return
        artik += v; n = len(artik) // 24 * 24
        for i in range(0, n, 24):
            sn, usn, tip, kod, deger = OLAY.unpack_from(artik, i)
            if tip == 1 and deger in (0, 1) and kod in TUS_ADI: olay_isle(sn * 1000000 + usn, kod, deger, kanal)
        artik = artik[n:]
GETEVENT = re.compile(r"\[\s*(\d+)\.(\d+)\]\s+EV_KEY\s+(\S+)\s+(DOWN|UP)")

def tus_sunucu_baslat(c):  # telefonda kalıcı tuş sunucusu (shell yetkisi; adb kopsa da yaşar)
    # Eski sunucu kapatılırken çocukları dinleme portunu tutuyordu; onlar ve yetimler (ppid 1) de kapatılır.
    a, b = str(TUS_PORT)[:-1], str(TUS_PORT)[-1]
    adb("-s", c, "shell", 'p=%d; pgrep -f "nc -L -p %s[%s] cat /dev/input/event2" >/dev/null || { '
        'for q in $(pgrep -f "nc -L.*%s[%s]"); do pkill -P $q; kill $q; done; '
        'for q in $(pgrep -f "^(getevent|cat) .*/dev/input/event2"); do [ "$(cut -d" " -f4 /proc/$q/stat)" = 1 ] && kill $q; done; sleep 0.3; '
        '(setsid nohup nc -L -p $p cat /dev/input/event2 </dev/null >/dev/null 2>&1 &); }' % (TUS_PORT, a, b, a, b), t=10)
def tus_wifi_dongu():
    while True:
        ipler = [a.split(":")[0] for a in EV_ADRES]
        c = CIHAZ.get("c")
        if c and re.match(r"[\d.]+:\d+$", c): ipler = list(dict.fromkeys([c.split(":")[0]] + ipler))
        bagli = False
        for ip in ipler:
            try: s = socket.create_connection((ip, TUS_PORT), 2)
            except OSError: continue
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1); s.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 4000, 1000)); s.settimeout(None)
            kanal = "tailscale" if ip.startswith("100.") else "wifi"; KANALLAR.add(kanal); _kanal_yaz(); bagli = True
            log("tus kanali acik: %s %s" % (kanal, ip))
            try: ham_oku(s.recv, kanal)
            except OSError as e: log("tus kanali koptu %s: %s" % (kanal, repr(e)[:80]))
            s.close(); kanal_kapandi(kanal); break
        time.sleep(1 if bagli else 5)
def tus_adb_dongu():
    while True:
        c = CIHAZ.get("c")
        if not c: time.sleep(3); continue
        KANALLAR.add("adb"); _kanal_yaz(); log("tus kanali acik: adb")
        pr = subprocess.Popen([ADB, "-s", c, "shell", "getevent", "-lt", "/dev/input/event2"], stdout=subprocess.PIPE, text=True, creationflags=EV)
        try:
            for satir in pr.stdout:
                m = GETEVENT.search(satir)
                if m and m.group(3) in TUS_KOD:
                    olay_isle(int(m.group(1)) * 1000000 + int(m.group(2).ljust(6, "0")[:6]), TUS_KOD[m.group(3)], 1 if m.group(4) == "DOWN" else 0, "adb")
        except Exception as e: log("adb tus hata " + repr(e)[:80])
        try: pr.kill()
        except Exception: pass
        kanal_kapandi("adb"); log("tus kanali kapandi: adb"); time.sleep(3)

CIHAZ = {"c": None}
def baglanti_dongu():  # adb bağlantısını, port yönlendirmeyi ve telefondaki tuş sunucusunu ayakta tutar
    ilk = True; tur = 0
    while True:
        c = cihaz_bul(); tur += 1
        if c:
            yonlu = TEST or ("tcp:%d" % SES_PORT) in adb("-s", c, "reverse", "--list", t=8)
            if not yonlu:  # adb yeniden bağlandıysa yönlendirmeler silinmiştir
                adb("-s", c, "reverse", "tcp:%d" % PORT, "tcp:%d" % PORT)
                adb("-s", c, "reverse", "tcp:%d" % SES_PORT, "tcp:%d" % SES_PORT)
                log("adb bagli " + c)
            if ilk and not TEST:  # önceki ajanlardan kalan yetim adb getevent'leri kapat (nc sunucusunun çocukları hariç)
                adb("-s", c, "shell", 'a=$(pgrep adbd); for p in $(pgrep -f "^(getevent|cat) .*/dev/input/event2"); do '
                    '[ "$(cut -d" " -f4 /proc/$p/stat)" = "$a" ] && kill $p; done', t=10)
            if ilk or not yonlu or tur % 4 == 0: tus_sunucu_baslat(c)
            ilk = False
        CIHAZ["c"] = c  # yetim temizliğinden sonra: adb tuş kanalı kendi getevent'ini öldürtmesin
        time.sleep(15 if c else 10)

# ---------------- panel (aiohttp) ----------------
from aiohttp import web
ISTEMCI = set(); DONGU = None; SON_DIKTE = []
def yayinla(m):
    if DONGU:
        for c in list(ISTEMCI): asyncio.run_coroutine_threadsafe(c.send_str(json.dumps(m)), DONGU)

async def ws(req):
    s = web.WebSocketResponse(heartbeat=20); await s.prepare(req); ISTEMCI.add(s); panel_tetik = False; odak_basili = False
    async for msg in s:
        try:
            m = json.loads(msg.data); t = m.get("t"); dongu = asyncio.get_running_loop()
            if t == "dikte" and m.get("s"):
                await dongu.run_in_executor(None, dikte_yaz, m["s"])
                SON_DIKTE.insert(0, time.strftime("%H:%M ") + m["s"]); del SON_DIKTE[10:]
            elif t == "log": log("panel: " + str(m.get("s"))[:200])
            elif t == "tetik":  # paneldeki bas-konuş
                panel_tetik = m["durum"] == "DOWN"; await dongu.run_in_executor(None, tus_isle, "BTN_TL2", m["durum"])
            elif t == "odak":  # odak diktesi: panel düğmesi (durum DOWN/UP)
                odak_basili = m["durum"] == "DOWN"; await dongu.run_in_executor(None, tus_isle, "BTN_TR", m["durum"])
            elif t == "claude": await dongu.run_in_executor(None, tus_isle, m["k"], "DOWN")          # oturum düğmeleri
            elif t == "ck": await dongu.run_in_executor(None, claude_komut, m["k"], bool(m.get("kuru")))  # 12-02 komut düğmeleri
            elif t == "kapat":  # bilgisayarı 30 sn sonra kapat; "iptal" geri alır
                if not TEST: subprocess.run(["shutdown", "/a"] if m.get("iptal") else ["shutdown", "/s", "/t", "30"], creationflags=EV)
                log("kapat " + ("iptal" if m.get("iptal") else "30sn"))
        except Exception as e:
            log("ws hata " + repr(e)[:150]); await s.send_str(json.dumps({"hata": str(e)}))
    ISTEMCI.discard(s)
    if odak_basili: tus_isle("BTN_TR", "UP")
    if panel_tetik: tus_isle("BTN_TL2", "UP")  # panel basılıyken kapandı: dikte takılı kalmasın
    return s

async def ayar(req):  # yalnız adb reverse ile (127.0.0.1) erişilir: telefon anahtarı ve PC adreslerini buradan alır
    return web.json_response({"anahtar": ANAHTAR, "pc": pc_adresleri(), "port": SES_PORT})
async def olay(req):  # eski APK'nın yoklaması: artık olay yok
    await asyncio.sleep(30); return web.Response(text="bos")
async def kapali(req):  # eski APK'nın dikte/ses yolları kapalı
    await req.read(); return web.Response(text="kapali")
async def ara(req): yayinla({"ara": await req.text()}); return web.Response(text="ok")
async def gecmis(req): return web.json_response(SON_DIKTE)

async def sistem(req):
    import psutil
    d = asyncio.get_running_loop()
    c = await d.run_in_executor(None, psutil.cpu_percent, 0.5); r = psutil.virtual_memory(); g = await d.run_in_executor(None, gpu_oku)
    lim = limit_oku(); lim.update(codex_oku()); lim.update(GEMINI_DURUM)
    return web.json_response({"cpu": c, "ram": r.percent, "ramg": round(r.used / 2**30, 1), "ramt": round(r.total / 2**30, 1),
                              "gpu": g, "cpuisi": cpu_isi(), "lim": lim, "ses": SES["kaynak"], "tus": TUS_KANAL["k"]})
def cpu_isi():  # LibreHardwareMonitor web (127.0.0.1:8085)
    import urllib.request
    try:
        j = json.load(urllib.request.urlopen("http://127.0.0.1:8085/data.json", timeout=2)); bul = []
        def gez(n):
            sid = str(n.get("SensorId", ""))
            if n.get("Type") == "Temperature" and sid.startswith(("/intelcpu", "/amdcpu")) and "Distance" not in n.get("Text", ""):
                bul.append((n.get("Text") == "CPU Package", float(str(n["Value"]).split()[0].replace(",", "."))))
            for c in n.get("Children", []): gez(c)
        gez(j); return max(bul)[1] if bul else None
    except Exception: return None
GEMINI_DURUM = {}
def gemini_dongu():  # Antigravity (Neon dahil Gemini grubu) kotası: agy /quota, 5 dk'da bir
    import datetime as dt
    agy = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\agy.exe")
    if not os.path.exists(agy): agy = "agy"
    while True:
        o = {}
        try:
            out = subprocess.run([agy, "-p", "/quota", "--output-format", "json", "--print-timeout", "40s"], capture_output=True,
                                 text=True, encoding="utf-8", timeout=60, creationflags=EV, cwd=os.environ.get("TEMP")).stdout
            j = json.loads(out[out.index("{"):])
            for g in j["command"]["data"]["groups"]:
                if not g["name"].startswith("Gemini"): continue
                for bk in g["buckets"]:
                    r = dt.datetime.fromisoformat(bk["reset_time"].replace("Z", "+00:00")).timestamp()
                    o["neon5" if bk["window"] != "weekly" else "neon7"] = {"y": round(100 - bk["remaining_fraction"] * 100), "kalan": max(0, int(r - time.time()))}
        except Exception as e: log("agy kota hata " + repr(e)[:120])
        GEMINI_DURUM.clear(); GEMINI_DURUM.update(o); time.sleep(300)
def gpu_oku():
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5, creationflags=EV).stdout.split(",")
        return {"y": float(o[0]), "isi": float(o[1])}
    except Exception: return {}
def codex_oku():  # ~/.codex/sessions son rate_limits kaydı
    o = {}
    try:
        fs = [f for f in glob.glob(str(Path.home() / ".codex" / "sessions" / "**" / "*.jsonl"), recursive=True) if os.path.getmtime(f) > time.time() - 7 * 86400]
        for f in sorted(fs, key=os.path.getmtime, reverse=True):
            son = None
            for line in open(f, encoding="utf-8", errors="ignore"):
                if '"rate_limits"' in line: son = line
            if son:
                rl = json.loads(son)["payload"]["rate_limits"]
                for k, a in (("codex5", "primary"), ("codex7", "secondary")):
                    x = rl.get(a) or {}; r = x.get("resets_at", 0) or 0
                    o[k] = {"y": 0 if r < time.time() else x.get("used_percent", 0), "kalan": max(0, int(r - time.time()))}
                break
    except Exception: pass
    return o
def limit_oku():  # status line'ın yazdığı ~/.claude/limitler.json
    f = Path.home() / ".claude" / "limitler.json"; o = {}
    try:
        if time.time() - f.stat().st_mtime > 6 * 3600: return o
        j = json.loads(f.read_text(encoding="utf-8-sig"))
        for k in ("five_hour", "seven_day"):
            x = j.get(k) or {}; r = x.get("resets_at", 0) or 0
            if isinstance(r, str):
                import datetime as dt; r = dt.datetime.fromisoformat(r.replace("Z", "+00:00")).timestamp()
            y = x.get("used_percentage", x.get("used_percent", 0)) or 0
            o[k] = {"y": 0 if r and r < time.time() else y, "kalan": max(0, int(r - time.time())) if r else 0}
    except Exception: pass
    return o

@web.middleware
async def koken_denetle(req, handler):  # tarayıcıdaki yabancı sayfa ws/ayar/kapat çağıramasın
    if req.host not in ("localhost:%d" % PORT, "127.0.0.1:%d" % PORT):  # DNS rebinding: /ayar anahtarı okunamasın
        log("reddedildi host " + str(req.host)[:60]); raise web.HTTPForbidden()
    o = req.headers.get("Origin")
    if o and o not in ("http://localhost:%d" % PORT, "http://127.0.0.1:%d" % PORT):
        log("reddedildi origin " + o[:60]); raise web.HTTPForbidden()
    r = await handler(req)
    if req.path in ("/", "/yeni"):  # 12-02: telefon WebView'ı eski paneli önbellekten açıyordu (yeni düğmeler görünmedi)
        try: r.headers["Cache-Control"] = "no-store"
        except Exception: pass
    return r

async def basla(app):
    global DONGU
    DONGU = asyncio.get_running_loop()

def uygulama():
    app = web.Application(client_max_size=64 * 1024**2, middlewares=[koken_denetle])
    app.add_routes([web.get("/", lambda r: web.FileResponse(KOK / "panel.html")),
                    web.get("/ws", ws), web.get("/ayar", ayar),
                    web.get("/olay", olay), web.post("/dikte", kapali), web.post("/ses", kapali), web.post("/ara", ara),
                    web.get("/gecmis", gecmis), web.get("/sistem", sistem)])
    app.on_startup.append(basla)
    return app

if __name__ == "__main__":
    if not TEST and "--cocuk" not in sys.argv:
        # Bekçi: çocuk süreci çalıştır, çıktısını günlüğe yaz, kapanırsa 3 sn sonra yeniden başlat. Bekçi başka iş yapmaz.
        hata = os.path.expandvars(r"%TEMP%\uzak-ajan-hata.log")
        while True:
            try:
                if os.path.getsize(hata) > 2 * 1024**2: os.replace(hata, hata + ".1")
            except OSError: pass
            with open(hata, "a", encoding="utf-8") as f:
                # 11-29: güvenlik duvarında pythonw.exe'ye gelen bağlantı engelli, python.exe'ye izinli (ev ağı Public);
                # çocuk python.exe ile çalışır (CREATE_NO_WINDOW: pencere açılmaz), yoksa telefon sesi Wi-Fi'den gelemez.
                py = os.path.join(os.path.dirname(sys.executable), "python.exe")
                if not os.path.exists(py): py = sys.executable
                kod = subprocess.call([py, "-X", "faulthandler", __file__, "--cocuk"], stdout=f, stderr=f, creationflags=EV)
            tuslari_birak(); log(f"ajan kapandi kod={kod}, yeniden baslatiliyor"); time.sleep(3)
    try:  # günlük 3 MB'ı geçerse bir öncekine taşı
        if os.path.getsize(LOG) > 3 * 1024**2: os.replace(LOG, LOG + ".1")
    except OSError: pass
    u32.SetProcessDPIAware()
    import atexit; tuslari_birak(); atexit.register(tuslari_birak)
    log("ajan v2 basladi%s (panel %d, ses %d)" % (" TEST" if TEST else "", PORT, SES_PORT))
    for f in (odak_kisayol, odak_fare, yazici, ses_sunucu, ptt_dongu, olcer, baglanti_dongu, tus_wifi_dongu, tus_adb_dongu) + (() if TEST else (gemini_dongu,)):
        threading.Thread(target=f, daemon=True).start()
    web.run_app(uygulama(), host="127.0.0.1", port=PORT, print=None)
