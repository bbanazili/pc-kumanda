# Claude penceresinde "New session" düğmesini UI Automation Invoke ile tetikler (fare kullanmaz)
param([switch]$Liste)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$p = Get-Process claude -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if (-not $p) { exit 2 }
$kok = $A::FromHandle($p.MainWindowHandle)
$kosul = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
$dugmeler = $kok.FindAll([System.Windows.Automation.TreeScope]::Descendants, $kosul)
if ($Liste) { $dugmeler | ForEach-Object { $_.Current.Name } | Select-Object -First 40; exit 0 }
$d = $dugmeler | Where-Object { $_.Current.Name -match '^New( session)?$' } | Select-Object -First 1
if (-not $d) { exit 3 }
$d.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
