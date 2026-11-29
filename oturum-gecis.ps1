# Kumanda: sürekli açık süreç. stdin'den "1" (alt) / "-1" (üst) okur; kenar çubuğundaki oturumu UI Automation Invoke ile açar.
# Fare yok, Ctrl+Tab listesi yok. 11-28: her basışta PowerShell açmak gecikme yapıyordu.
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[System.Windows.Automation.AutomationElement]; $P=$A::NameProperty
$CT=$A::ControlTypeProperty; $CTY=[System.Windows.Automation.ControlType]
$hc=New-Object System.Windows.Automation.PropertyCondition($CT,$CTY::Hyperlink)
$bc=New-Object System.Windows.Automation.PropertyCondition($CT,$CTY::Button)
$w=$null; $ec=$null; $son=''; $sonZaman=[datetime]::MinValue
function Pencere { $script:w=$A::RootElement.FindFirst('Children',(New-Object System.Windows.Automation.PropertyCondition($P,'Claude'))) }
function Gec([int]$Yon) {
  $sw=[Diagnostics.Stopwatch]::StartNew()
  $kapali=$null
  $sb=$w.FindFirst('Descendants',(New-Object System.Windows.Automation.PropertyCondition($P,'Show sidebar')))
  if($sb){ try{ $kapali=$sb.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern); $kapali.Expand() }catch{ $kapali=$null }
    for($t=0;$t -lt 20 -and -not $w.FindFirst('Descendants',$hc);$t++){ Start-Sleep -m 15 } }
  $sol=$w.Current.BoundingRectangle.Left+400
  $lst=@($w.FindAll('Descendants',$hc) | ?{ $_.Current.BoundingRectangle.Left -lt $sol } | sort {$_.Current.BoundingRectangle.Top})
  $ad=''; foreach($b in $w.FindAll('Descendants',$bc)){ $n=$b.Current.Name; if($n.EndsWith(', rename session')){ $ad=$n.Substring(0,$n.Length-16); break } }
  if(([datetime]::Now-$script:sonZaman).TotalSeconds -lt 2 -and $script:son){ $ad=$script:son }
  $i=-1; for($k=0;$k -lt $lst.Count;$k++){ $n=$lst[$k].Current.Name; if($n -eq $ad -or $n.StartsWith("$ad ")){ $i=$k; break } }
  $h=$lst[($i+$Yon+$lst.Count)%$lst.Count]; $hn=$h.Current.Name
  $script:son=($hn -split ' (Running|Started by|Unread)')[0]; $script:sonZaman=[datetime]::Now
  $h.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
  if($kapali){ try{ $kapali.Collapse() }catch{} }
  "$i/$($lst.Count) -> $hn ($($sw.ElapsedMilliseconds) ms)"
}
while($true){ $l=[Console]::In.ReadLine(); if($l -eq $null){ break }
  try{ if(-not $w){ Pencere }; Gec ([int]$l) } catch { $w=$null; try{ Pencere; Gec ([int]$l) }catch{ "hata: $_" } }
  [Console]::Out.Flush() }
