' Stops the gate script that "Start Gate.vbs" started.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
pidFile = root & "\hotkey\gate.pid"
If Not fso.FileExists(pidFile) Then
    MsgBox "The gate script is not running.", 64, "Gate"
    WScript.Quit
End If
pid = Trim(fso.OpenTextFile(pidFile).ReadAll)
' Only stop the process if it is still Python (the PID could have been reused).
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("SELECT * FROM Win32_Process WHERE ProcessId = " & CLng(pid))
stopped = False
For Each p In procs
    If InStr(LCase(p.Name), "python") > 0 Or LCase(p.Name) = "py.exe" Then
        p.Terminate
        stopped = True
    End If
Next
fso.DeleteFile pidFile
If stopped Then
    MsgBox "Gate script stopped.", 64, "Gate"
Else
    MsgBox "The gate script was not running.", 64, "Gate"
End If
