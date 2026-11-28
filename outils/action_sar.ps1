# Petites actions sans risque dans la fenêtre SAR : cliquer un bouton (Add), annuler une sous-fenêtre, changer d'onglet.
param([ValidateSet("click","cancel","tab")][string]$Action, [string]$Window = "Synchronous Audio Router", [int]$Id = 0)
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class A {
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindow(string c, string t);
  [DllImport("user32.dll")] public static extern IntPtr GetDlgItem(IntPtr h, int id);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern IntPtr FindWindowEx(IntPtr p, IntPtr a, string c, string t);
}
"@
$top = [A]::FindWindow("#32770", $Window)
if ($top -eq [IntPtr]::Zero) { "Fenêtre « $Window » introuvable."; exit 1 }
switch ($Action) {
  "click" {
    # Le bouton est dans la page active (dialogue enfant #32770) de la feuille.
    $page = [IntPtr]::Zero; $btn = [IntPtr]::Zero
    do { $page = [A]::FindWindowEx($top, $page, "#32770", [NullString]::Value); if ($page -ne [IntPtr]::Zero) { $btn = [A]::GetDlgItem($page, $Id) } } while ($page -ne [IntPtr]::Zero -and $btn -eq [IntPtr]::Zero)
    if ($btn -eq [IntPtr]::Zero) { $btn = [A]::GetDlgItem($top, $Id) }
    if ($btn -eq [IntPtr]::Zero) { "Bouton $Id introuvable."; exit 1 }
    [void][A]::PostMessage($btn, 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero); "Bouton $Id cliqué."
  }
  "cancel" { [void][A]::PostMessage($top, 0x0111, [IntPtr]2, [IntPtr]::Zero); "Annuler envoyé à « $Window »." }
  "tab" { [void][A]::SendMessage($top, 0x0465, [IntPtr]$Id, [IntPtr]::Zero); "Onglet $Id affiché." }
}

