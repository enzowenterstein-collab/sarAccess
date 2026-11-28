# Relevé en lecture seule des fenêtres SAR ouvertes : ids, classes, textes, tabulation, nom UIA/MSAA.
param([string]$Out = "$PSScriptRoot\releve_sar.txt")
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type @"
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public static class W {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, EnumProc f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetParent(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int i);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  public static List<IntPtr> Tops() { var r = new List<IntPtr>(); EnumWindows((h,l)=>{ r.Add(h); return true; }, IntPtr.Zero); return r; }
  public static List<IntPtr> Kids(IntPtr p) { var r = new List<IntPtr>(); EnumChildWindows(p, (h,l)=>{ r.Add(h); return true; }, IntPtr.Zero); return r; }
  public static string Text(IntPtr h) { var s = new StringBuilder(512); GetWindowText(h, s, 512); return s.ToString(); }
  public static string Cls(IntPtr h) { var s = new StringBuilder(256); GetClassName(h, s, 256); return s.ToString(); }
}
"@
$titles = "Synchronous Audio Router|Endpoint Details|Application Details"
$lines = @()
foreach ($top in [W]::Tops()) {
  $t = [W]::Text($top)
  if (-not [W]::IsWindowVisible($top) -or $t -notmatch $titles) { continue }
  $procId = 0; [void][W]::GetWindowThreadProcessId($top, [ref]$procId)
  $proc = (Get-Process -Id $procId -ErrorAction SilentlyContinue).ProcessName
  $lines += "=== Fenêtre « $t » (processus $proc) ==="
  foreach ($h in [W]::Kids($top)) {
    if (-not [W]::IsWindowVisible($h)) { continue }
    $style = [W]::GetWindowLong($h, -16)
    $tab = if ($style -band 0x00010000) { "tab" } else { "---" }
    $uiaName = ""; $uiaType = ""
    try { $e = [System.Windows.Automation.AutomationElement]::FromHandle($h); $uiaName = $e.Current.Name; $uiaType = $e.Current.ControlType.ProgrammaticName -replace "ControlType\.", "" } catch {}
    $lines += "{0,5} {1} {2,-18} texte=« {3} »  nom lu=« {4} » ({5})" -f [W]::GetDlgCtrlID($h), $tab, [W]::Cls($h), [W]::Text($h), $uiaName, $uiaType
  }
}
if (-not $lines) { $lines = "Aucune fenêtre SAR ouverte." }
$lines | Out-File -Encoding utf8 $Out
$lines
