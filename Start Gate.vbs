' Starts the gate script hidden (no console window).
' Put a SHORTCUT to this file in the Startup folder (Win+R, shell:startup)
' so it starts with Windows. Output goes to gate_log.txt next to this file.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = root & "\hotkey"
logFile = root & "\gate_log.txt"
' Try "python" first, then the "py" launcher. A second copy exits by itself.
sh.Run "cmd /c (python -u gate_hotkey.py --background || py -u gate_hotkey.py --background) > """ & logFile & """ 2>&1", 0, False
