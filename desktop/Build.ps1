$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$compiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
Add-Type -AssemblyName System.Drawing
$image = New-Object System.Drawing.Bitmap 64,64
$graphics = [System.Drawing.Graphics]::FromImage($image)
$graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$graphics.Clear([System.Drawing.Color]::Transparent)
$brush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(31,102,121))
$white = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::White)
$pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::White),3
$graphics.FillEllipse($brush,1,1,62,62)
$graphics.FillEllipse($white,26,13,12,12)
$graphics.FillRectangle($white,26,19,12,13)
$graphics.FillEllipse($white,26,26,12,12)
$graphics.DrawArc($pen,20,21,24,24,0,180)
$graphics.DrawLine($pen,20,28,20,33)
$graphics.DrawLine($pen,44,28,44,33)
$graphics.DrawLine($pen,32,45,32,51)
$graphics.DrawLine($pen,24,51,40,51)
$iconPath = Join-Path $PSScriptRoot 'huiji.ico'
$icon = [System.Drawing.Icon]::FromHandle($image.GetHicon())
$stream = [System.IO.File]::Create($iconPath)
$icon.Save($stream)
$stream.Dispose();$icon.Dispose();$pen.Dispose();$brush.Dispose();$white.Dispose();$graphics.Dispose();$image.Dispose()
$arguments = @('/nologo','/codepage:65001','/target:winexe','/platform:x64',('/out:'+(Join-Path $projectRoot '会记.exe')),('/win32icon:'+$iconPath),'/r:System.Windows.Forms.dll','/r:System.Drawing.dll','/r:System.Net.Http.dll',('/r:'+(Join-Path $projectRoot 'Microsoft.Web.WebView2.Core.dll')),('/r:'+(Join-Path $projectRoot 'Microsoft.Web.WebView2.WinForms.dll')),(Join-Path $PSScriptRoot 'DesktopHost.cs'),(Join-Path $PSScriptRoot 'DesktopControl.cs'),(Join-Path $PSScriptRoot 'AssemblyInfo.cs'))
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'Desktop compilation failed' }
& $compiler /nologo /target:exe /platform:x64 ('/out:'+(Join-Path $PSScriptRoot 'HostChecks.exe')) (Join-Path $PSScriptRoot 'HostChecks.cs') (Join-Path $PSScriptRoot 'DesktopControl.cs')
if ($LASTEXITCODE -ne 0) { throw 'Host checks compilation failed' }
Write-Output 'Built 会记.exe version 0.1.0.0'
