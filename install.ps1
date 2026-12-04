$ErrorActionPreference = "Stop"
$source = Join-Path $PSScriptRoot "dist\PDFediting"
if (!(Test-Path (Join-Path $source "PDFediting.exe"))) {
    # Also accept the extracted GitHub artifact when the script is adjacent.
    $source = $PSScriptRoot
}
if (!(Test-Path (Join-Path $source "PDFediting.exe"))) {
    throw "Build PDFediting.exe using build.bat before installing."
}
$target = Join-Path $env:LOCALAPPDATA "Programs\PDFediting"
if ((Get-Process PDFediting -ErrorAction SilentlyContinue)) {
    throw "Close PDFediting before installing or updating."
}
if ([IO.Path]::GetFullPath($source).TrimEnd('\') -ne [IO.Path]::GetFullPath($target).TrimEnd('\')) {
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Copy-Item -Path (Join-Path $source "*") -Destination $target -Recurse -Force
}
$exe = Join-Path $target "PDFediting.exe"
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @([Environment]::GetFolderPath("Desktop"),[Environment]::GetFolderPath("Programs"))) {
    $shortcut = $shell.CreateShortcut((Join-Path $folder "PDFediting.lnk"))
    $shortcut.TargetPath = $exe
    $shortcut.WorkingDirectory = $target
    $shortcut.IconLocation = "$exe,0"
    $shortcut.Save()
}
# Register as an available PDF application, without changing the user's default.
$key = "HKCU:\Software\Classes\Applications\PDFediting.exe"
New-Item -Force -Path "$key\shell\open\command" | Out-Null
Set-Item -Path "$key\shell\open\command" -Value ('"' + $exe + '" "%1"')
New-Item -Force -Path "$key\SupportedTypes" | Out-Null
New-ItemProperty -Force -Path "$key\SupportedTypes" -Name ".pdf" -Value "" | Out-Null
Write-Host "Installed: $exe"
