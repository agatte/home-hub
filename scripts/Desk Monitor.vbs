Option Explicit
Dim shell, fs, root, python
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(fs.GetParentFolderName(WScript.ScriptFullName))
python = fs.BuildPath(root, ".venv\Scripts\pythonw.exe")
shell.CurrentDirectory = root
WScript.Quit shell.Run("""" & python & """ -B -m backend.services.pc_agent.desk_monitor", 0, True)
