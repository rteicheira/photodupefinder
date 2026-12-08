# Makes "Photo Dupe Finder.lnk" in this folder, with the app's icon.
$d = $PSScriptRoot
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Photo Dupe Finder.lnk'))
$s.TargetPath = Join-Path $d '.venv\Scripts\pythonw.exe'
$s.Arguments = '"' + (Join-Path $d 'PhotoDupeFinder.pyw') + '"'
$s.WorkingDirectory = $d
$s.IconLocation = (Join-Path $d 'assets\icon.ico') + ',0'
$s.Description = 'Find duplicate photos'
$s.Save()
Write-Host 'Shortcut created.'
