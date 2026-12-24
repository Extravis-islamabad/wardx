# Builds PAMX.exe, and Tests.exe with -Tests, with the compiler that is part of Windows.
param([switch]$Tests)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$net = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$out = Join-Path $here 'bin'
New-Item -ItemType Directory -Force $out | Out-Null
$references = 'Microsoft.CSharp', 'System.Core', 'System.Net.Http', 'System.Web.Extensions', 'System.Windows.Forms', 'System.Xaml' |
  ForEach-Object { "/r:$net\$_.dll" }
$references += 'PresentationCore', 'PresentationFramework', 'WindowsBase', 'WindowsFormsIntegration', 'UIAutomationTypes', 'UIAutomationProvider' |
  ForEach-Object { "/r:$net\WPF\$_.dll" }
$common = @('/nologo', '/warnaserror', '/optimize', '/platform:anycpu', '/codepage:65001') + $references +
  "/resource:$here\src\MainWindow.xaml,MainWindow.xaml"
if ($Tests) {
  $sources = Get-ChildItem "$here\src\*.cs", "$here\tests\*.cs" | ForEach-Object FullName
  & "$net\csc.exe" @common /target:exe /main:Pamx.Tests "/out:$out\Tests.exe" $sources
} else {
  $sources = Get-ChildItem "$here\src\*.cs" | ForEach-Object FullName
  & "$net\csc.exe" @common /target:winexe /main:Pamx.Program "/win32manifest:$here\app.manifest" "/win32icon:$here\pamx.ico" "/out:$out\PAMX.exe" $sources
}
exit $LASTEXITCODE
