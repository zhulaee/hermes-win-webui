$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut("D:\hermes-webui-windows\HermesWebUI.lnk")
$Shortcut.TargetPath = "C:\Program Files\Python311\pythonw.exe"
$Shortcut.Arguments = "D:\hermes-webui-windows\bootstrap.py"
$Shortcut.WorkingDirectory = "D:\hermes-webui-windows"
$Shortcut.WindowStyle = 7  # 7 = Minimized
$Shortcut.Save()
Write-Host "Shortcut created: D:\hermes-webui-windows\HermesWebUI.lnk"