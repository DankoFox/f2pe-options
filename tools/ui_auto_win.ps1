param(
    [Parameter(Mandatory=$true)][string]$Plan,
    [string]$Exe = ''
)

# Windows UI automation for the original F2PE-Options-V2.2.exe (F2PE attached).
# Controls are matched by UIA AutomationId, which for this Qt app is the Qt
# objectName path (e.g. '...groupBox_3.lineEditBreathDownTime',
# '...groupBox_3.checkBoxBulbs'). Success popups are modal Qt QMessageBox
# windows owned by the main window, so they appear INSIDE MainWindow's UIA
# subtree (ControlType.Window, name 'Success', button 'OK').
# Typing goes through SendKeys -> only after Focus-App + HasKeyboardFocus are
# confirmed, otherwise the keys would land in whatever window is focused.
# The breath field is disabled until the Bulbs Effect checkbox is on.
#
# Plan: semicolon-separated ops:
#   launch                       start the exe if needed, wait for the window
#   click:<aid-regex>            toggle/invoke a control (UIA pattern) or click its centre
#   type:<aid-regex>:<text>      focus the edit, Ctrl+A, type text, Enter (only if focus is confirmed)
#   ok                           dismiss the success popup (invoke its OK button)
#   close                        close the main window
#   sleep:<ms>
#
# Example (toggle Bulbs Effect on, set breath 300, restore 500, toggle off):
#   powershell -File tools/ui_auto_win.ps1 -Plan "launch;click:checkBoxBulbs;ok;sleep:500;type:lineEditBreathDownTime:300;ok;sleep:500;type:lineEditBreathDownTime:500;ok;sleep:500;click:checkBoxBulbs;ok"

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class W32 {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint f, UIntPtr e);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern void SwitchToThisWindow(IntPtr h, bool altTab);
}
"@

$AE = [System.Windows.Automation.AutomationElement]
$TS = [System.Windows.Automation.TreeScope]
if (-not $Exe) { $Exe = Join-Path (Split-Path $PSScriptRoot -Parent) '..\F2PE-Options-V2.2.exe' }
$EXE = $Exe

function AppProc { return Get-Process -Name 'F2PE-Options-V2.2' -ErrorAction SilentlyContinue | Select-Object -First 1 }
function TopWindows {
    $p = AppProc
    if (-not $p) { return @() }
    $cond = New-Object System.Windows.Automation.PropertyCondition($AE::ProcessIdProperty, $p.Id)
    return @($AE::RootElement.FindAll($TS::Children, $cond))
}
function MainWindow {
    foreach ($w in (TopWindows)) { if ($w.Current.ClassName -eq 'MainWindow') { return $w } }
    return $null
}
function ClickAt([double]$x, [double]$y) {
    [W32]::SetCursorPos([int]$x, [int]$y) | Out-Null
    Start-Sleep -Milliseconds 100
    [W32]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
    [W32]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 250
}
function Focus-App {
    $mw = MainWindow
    if (-not $mw) { return $false }
    $h = [IntPtr]$mw.Current.NativeWindowHandle
    [W32]::ShowWindow($h, 9) | Out-Null
    # ALT tap unlocks SetForegroundWindow for a non-foreground caller
    [W32]::keybd_event(0x12, 0, 0, [UIntPtr]::Zero)
    [W32]::keybd_event(0x12, 0, 2, [UIntPtr]::Zero)
    [W32]::SetForegroundWindow($h) | Out-Null
    Start-Sleep -Milliseconds 250
    if ([W32]::GetForegroundWindow() -ne $h) {
        [W32]::SwitchToThisWindow($h, $true)
        Start-Sleep -Milliseconds 300
    }
    $ok = ([W32]::GetForegroundWindow() -eq $h)
    Write-Host "focus: foreground=$ok"
    return $ok
}
function FindControl($root, [string]$rx) {
    $all = $root.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($e in $all) { if ($e.Current.AutomationId -match $rx) { return $e } }
    return $null
}
function DismissPopup {
    for ($i = 0; $i -lt 20; $i++) {
        $mw = MainWindow
        if ($mw) {
            # Qt message boxes are owned windows and appear INSIDE the main window's UIA subtree
            $wins = $mw.FindAll($TS::Descendants, (New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, [System.Windows.Automation.ControlType]::Window)))
            if ($wins.Count -gt 0) {
                $dlg = $wins[0]
                Write-Output ("popup: name='{0}' class='{1}'" -f $dlg.Current.Name, $dlg.Current.ClassName)
                $btns = $dlg.FindAll($TS::Descendants, (New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)))
                if ($btns.Count -gt 0) {
                    try {
                        $btns[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
                        Write-Output 'popup: OK invoked'
                        Start-Sleep -Milliseconds 500
                        return
                    } catch { Write-Output "popup: invoke failed: $($_.Exception.Message)" }
                }
            }
        }
        Start-Sleep -Milliseconds 200
    }
    Write-Output 'popup: none found'
}

foreach ($op in ($Plan -split ';')) {
    $op = $op.Trim()
    if (-not $op) { continue }
    $parts = $op -split ':', 3
    switch ($parts[0]) {
        'sleep' { Start-Sleep -Milliseconds ([int]$parts[1]) }
        'launch' {
            if (-not (AppProc)) { Start-Process -FilePath $EXE | Out-Null }
            $deadline = (Get-Date).AddSeconds(10)
            while (-not (MainWindow) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 300 }
            Start-Sleep -Milliseconds 3000
            $mw = MainWindow
            Write-Output ("launch: window='{0}'" -f $(if ($mw) { $mw.Current.Name } else { 'NOT FOUND' }))
        }
        'click' {
            $mw = MainWindow
            if (-not $mw) { Write-Output 'click: no main window'; continue }
            $el = $null
            if ($parts[1] -eq 'tab' -and $parts.Count -ge 3) {
                # Qt TabItems have no AutomationId; "click:tab:<name-regex>" matches by Name
                $rx = $parts[2]
                $all = $mw.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
                foreach ($e in $all) {
                    if ($e.Current.ControlType.ProgrammaticName -eq 'ControlType.TabItem' -and $e.Current.Name -match $rx) { $el = $e; break }
                }
            } else {
                $el = FindControl $mw $parts[1]
            }
            if (-not $el) { Write-Output "click: NOT FOUND $($parts[1])"; continue }
            $type = $el.Current.ControlType.ProgrammaticName
            $done = $false
            if ($type -match 'CheckBox') {
                try {
                    $tp = $el.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
                    $tp.Toggle()
                    $done = $true
                    Write-Output ("click: toggled {0} -> {1}" -f $el.Current.AutomationId, $tp.Current.ToggleState)
                } catch { Write-Output "click: toggle pattern failed: $($_.Exception.Message)" }
            }
            if (-not $done) {
                [void](Focus-App)
                $r = $el.Current.BoundingRectangle
                Write-Output ("click: {0} at {1},{2}" -f $el.Current.AutomationId, ($r.X + $r.Width / 2), ($r.Y + $r.Height / 2))
                ClickAt ($r.X + $r.Width / 2) ($r.Y + $r.Height / 2)
            }
            Start-Sleep -Milliseconds 400
        }
        'type' {
            $mw = MainWindow
            if (-not $mw) { Write-Output 'type: no main window'; continue }
            $el = FindControl $mw $parts[1]
            if (-not $el) { Write-Output "type: NOT FOUND $($parts[1])"; continue }
            $fg = Focus-App
            if (-not $fg) { Write-Output 'type: ABORT (app not foreground)'; continue }
            try { $el.SetFocus() } catch { }
            Start-Sleep -Milliseconds 250
            $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
            $faid = ''
            try { $faid = $focused.Current.AutomationId } catch { }
            Write-Output ("type: hasKeyboardFocus={0} focusedAid='{1}'" -f $el.Current.HasKeyboardFocus, $faid)
            if (-not ($el.Current.HasKeyboardFocus -or ($faid -match $parts[1]))) { Write-Output 'type: ABORT (edit has no keyboard focus)'; continue }
            Write-Output ("type: {0} -> '{1}'" -f $el.Current.AutomationId, $parts[2])
            [System.Windows.Forms.SendKeys]::SendWait('^a')
            Start-Sleep -Milliseconds 120
            [System.Windows.Forms.SendKeys]::SendWait($parts[2])
            Start-Sleep -Milliseconds 150
            [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
            Start-Sleep -Milliseconds 500
        }
        'ok' { DismissPopup }
        'close' {
            $mw = MainWindow
            if ($mw) {
                try { $mw.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close() } catch { }
            }
            Start-Sleep -Milliseconds 500
        }
        default { Write-Output "unknown op: $op" }
    }
}
Write-Output 'plan done'
