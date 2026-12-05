# 12-02: Panel "Claude komut" düğmeleri için güvenlik denetimi (UI Automation, fare/klavye yok).
#  kontrol [-Bos] : önde PCK_OTURUM adlı oturum (varsayılan "Ajan yöneticisi") var mı (-Bos: yazma kutusu boş mu) -> "OK" + kutuya odak, ya da "HATA: neden"
#  deger          : yazma kutusunun metni (kuru test doğrulaması)
#  model          : "Model: Opus 5.5 Medium" düğmesinin adı (panelde model/effort göstergesi)
#  modelsec -Hedef "Fable 5.2" [-Kuru] : kontrol -Bos + model menüsünden o radyo düğmesini seçer (Kuru: bulur, seçmeden kapatır)
param([string]$Eylem = "kontrol", [switch]$Bos, [string]$Oturum = $(if ($env:PCK_OTURUM) { $env:PCK_OTURUM } else { "Ajan yöneticisi" }), [string]$Hedef = "", [switch]$Kuru)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]; $P = $A::NameProperty; $CT = $A::ControlTypeProperty
$CTY = [System.Windows.Automation.ControlType]
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$w = $A::RootElement.FindFirst('Children', (New-Object System.Windows.Automation.PropertyCondition($P, 'Claude')))
if (-not $w) { "HATA: Claude penceresi yok"; exit 1 }
$dugme = @($w.FindAll('Descendants', (New-Object System.Windows.Automation.PropertyCondition($CT, $CTY::Button))))
if ($Eylem -eq 'model') { ($dugme | ? { $_.Current.Name -like 'Model:*' } | select -First 1).Current.Name; exit 0 }
$kutu = @($w.FindAll('Descendants', (New-Object System.Windows.Automation.PropertyCondition($CT, $CTY::Edit))) | ? { $_.Current.Name -eq 'Prompt' })
function Deger($e) { try { $e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value } catch { "" } }
if ($Eylem -eq 'deger') { if ($kutu.Count -eq 1) { Deger $kutu[0] }; exit 0 }
# Önde tek oturum olmalı (bölünmüş görünümde hangi kutuya yazılacağı belirsiz) ve adı tam eşleşmeli
$adlar = @($dugme | % { $_.Current.Name } | ? { $_.EndsWith(', rename session') } | % { $_.Substring(0, $_.Length - 16) })
if ($adlar.Count -ne 1) { "HATA: önde $($adlar.Count) oturum var ($($adlar -join ' / '))"; exit 1 }
if ($adlar[0] -ne $Oturum) { "HATA: önde '$($adlar[0])' oturumu var"; exit 1 }
if ($kutu.Count -ne 1) { "HATA: yazma kutusu bulunamadı ($($kutu.Count))"; exit 1 }
if ($Bos -and (Deger $kutu[0]).Trim().Length -gt 0) { "HATA: yazma kutusu dolu"; exit 1 }
if ($Eylem -eq 'modelsec') {
  if ((Deger $kutu[0]).Trim().Length -gt 0) { "HATA: yazma kutusu dolu"; exit 1 }
  $md = @($dugme | ? { $_.Current.Name -like 'Model:*' })[0]
  if (-not $md) { "HATA: model düğmesi yok"; exit 1 }
  try { $md.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern).Expand() } catch { try { $md.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() } catch { "HATA: model menüsü açılamadı"; exit 1 } }; Start-Sleep -m 700
  $rb = @($w.FindAll('Descendants', (New-Object System.Windows.Automation.PropertyCondition($CT, $CTY::RadioButton))) | ? { $_.Current.Name -eq $Hedef -or $_.Current.Name.StartsWith("$Hedef ") })
  $kapat = { $m = $w.FindFirst('Descendants', (New-Object System.Windows.Automation.PropertyCondition($CT, $CTY::Menu)))
    if ($m) { Add-Type -AssemblyName System.Windows.Forms; $m.SetFocus(); [System.Windows.Forms.SendKeys]::SendWait('{ESC}') } }
  if ($rb.Count -ne 1) { & $kapat; "HATA: menüde '$Hedef' bulunamadı ($($rb.Count))"; exit 1 }
  if ($Kuru) { & $kapat; "OK [kuru] menüde bulundu: $($rb[0].Current.Name)"; exit 0 }
  try { $rb[0].GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select() }
  catch { try { $rb[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() } catch { & $kapat; "HATA: seçilemedi"; exit 1 } }
  Start-Sleep -m 500; & $kapat; Start-Sleep -m 300
  $yeni = @($w.FindAll('Descendants', (New-Object System.Windows.Automation.PropertyCondition($CT, $CTY::Button))) | ? { $_.Current.Name -like 'Model:*' })[0].Current.Name
  "OK $yeni"; exit 0
}
try { $kutu[0].SetFocus() } catch { "HATA: kutuya odaklanılamadı"; exit 1 }
"OK"
