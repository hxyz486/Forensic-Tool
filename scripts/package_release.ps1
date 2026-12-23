param(
  [string]$SigningPrivateKey,
  [string]$SigningPublicKey
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$frontend = Join-Path $root 'frontend'
$version = (Get-Content -LiteralPath (Join-Path $frontend 'package.json') -Raw | ConvertFrom-Json).version
$run = Join-Path $root ('runtime\package-v' + $version + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$engine = Join-Path $run 'engine'
$artifacts = Join-Path $run 'artifacts'
$cargoBin = Join-Path $env:USERPROFILE '.cargo\bin'
$env:Path = "$cargoBin;$env:Path"

if ([bool]$SigningPrivateKey -ne [bool]$SigningPublicKey) {
  throw 'Provide both release signing key paths, or omit both for SHA-256 only.'
}

& python.exe -B (Join-Path $PSScriptRoot 'stage_release.py') $engine
if ($LASTEXITCODE -ne 0) { throw 'Runtime staging failed.' }

$configFile = Join-Path $run 'tauri.release.json'
$resource = $engine.Replace('\', '/') + '/'
$bundle = @{
  bundle = @{
    active = $true
    targets = @('nsis')
    publisher = 'hxyz486'
    resources = @{ $resource = 'engine/' }
    windows = @{ nsis = @{ compression = 'zlib'; installMode = 'currentUser'; languages = @('SimpChinese', 'English') } }
  }
}
$bundle | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $configFile -Encoding utf8

Push-Location -LiteralPath $frontend
try {
  & npm.cmd exec -- tauri build --features distribution --bundles nsis --config $configFile
  if ($LASTEXITCODE -ne 0) { throw 'Tauri installer build failed.' }
} finally {
  Pop-Location
}

$installer = @(Get-ChildItem -LiteralPath (Join-Path $frontend 'src-tauri\target\release\bundle\nsis') -File -Filter "*_${version}_x64-setup.exe")
if ($installer.Count -ne 1 -or $installer[0].Length -ge 2GB) {
  throw 'Expected exactly one Windows x64 installer smaller than the GitHub asset limit.'
}
$null = New-Item -ItemType Directory -Path $artifacts
$releaseExe = Join-Path $artifacts "HXY-Tool-v${version}-win64-setup.exe"
Copy-Item -LiteralPath $installer[0].FullName -Destination $releaseExe

if ($SigningPrivateKey) {
  & python.exe -B (Join-Path $PSScriptRoot 'sign_release_manifest.py') --release-root $artifacts --private-key $SigningPrivateKey --public-key $SigningPublicKey --version $version
  if ($LASTEXITCODE -ne 0) { throw 'Release manifest signing failed.' }
} else {
  $hash = (Get-FileHash -LiteralPath $releaseExe -Algorithm SHA256).Hash
  "$hash  $(Split-Path -Leaf $releaseExe)" | Set-Content -LiteralPath (Join-Path $artifacts "HXY-Tool-${version}-SHA256SUMS.txt") -Encoding ascii
}

Write-Output "Release artifacts: $artifacts"
