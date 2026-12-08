# Instala neste PC o executor (self-hosted runner) do GitHub Actions que roda a
# Conferencia de ponto. O EzPoint bloqueia com HTTP 403 os servidores de nuvem,
# inclusive os do GitHub; daqui, pela internet do escritorio, ele responde.
#
# Nao precisa de administrador. O executor:
#   - fica em %LOCALAPPDATA%\actions-runner-ponto
#   - liga sozinho, sem janela, quando voce entra no Windows (Agendador de Tarefas)
#   - so pega trabalho deste repositorio com a etiqueta "ponto"
#
# Pede o token de registro: GitHub > repositorio > Settings > Actions > Runners >
# New self-hosted runner > Windows > o valor que vem depois de "--token".
# Ele vale 1 hora, aparece so como asteriscos e nao fica salvo.
#
# Rodar:      powershell -ExecutionPolicy Bypass -File scripts\instalar_runner.ps1
# Remover:    powershell -ExecutionPolicy Bypass -File scripts\instalar_runner.ps1 -Remover
#
# O repositorio vem do "origin" desta pasta; para outro, use -Repo https://github.com/dono/nome
param([switch]$Remover, [string]$Repo)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"      # a barra de progresso deixa o download 10x mais lento
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

if (-not $Repo) {
    $Repo = (git -C (Split-Path $PSScriptRoot) remote get-url origin) -replace "\.git$", ""
}
$repo   = $Repo
$pasta  = Join-Path $env:LOCALAPPDATA "actions-runner-ponto"
$tarefa = "Agente Ponto - executor do GitHub"

function Read-Token([string]$texto) {
    $s = Read-Host $texto -AsSecureString
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { [Runtime.InteropServices.Marshal]::PtrToStringAuto($b).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

function Stop-Executor {
    Get-Process Runner.Listener, Runner.Worker -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" |
        Where-Object { $_.CommandLine -like "*actions-runner-ponto*manter.ps1*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
}

try {
    if ($Remover) {
        Unregister-ScheduledTask -TaskName $tarefa -Confirm:$false -ErrorAction SilentlyContinue
        Stop-Executor
        if (Test-Path "$pasta\.runner") {
            $t = Read-Token "Token de remocao (Settings > Actions > Runners > o executor > Remove)"
            & "$pasta\config.cmd" remove --token $t
        }
        Write-Host "`nExecutor removido." -ForegroundColor Green
        return
    }

    if (-not (Test-Path "$pasta\.runner")) {
        # 1. baixa o executor oficial e confere o SHA-256 publicado pelo GitHub
        Write-Host "Baixando o executor do GitHub..."
        $rel = Invoke-RestMethod "https://api.github.com/repos/actions/runner/releases/latest"
        $zip = $rel.assets | Where-Object { $_.name -like "actions-runner-win-x64-*.zip" } | Select-Object -First 1
        if ($zip.digest) { $sha = $zip.digest -replace "^sha256:", "" }
        else { $sha = ([regex]"<!-- BEGIN SHA win-x64 -->(\w+)<!--").Match($rel.body).Groups[1].Value }
        $arquivo = Join-Path $env:TEMP $zip.name
        Invoke-WebRequest $zip.browser_download_url -OutFile $arquivo -UseBasicParsing
        if (-not $sha -or (Get-FileHash $arquivo -Algorithm SHA256).Hash -ne $sha.ToUpper()) {
            throw "O arquivo baixado nao confere com o SHA-256 publicado. Nada foi instalado."
        }
        New-Item -ItemType Directory -Force $pasta | Out-Null
        Expand-Archive $arquivo -DestinationPath $pasta -Force
        Remove-Item $arquivo
        Write-Host "  $($zip.name) conferido (SHA-256 ok)" -ForegroundColor Green

        # 2. registra no repositorio, so com a etiqueta "ponto"
        $token = Read-Token "Token de registro (Settings > Actions > Runners > New self-hosted runner)"
        & "$pasta\config.cmd" --unattended --url $repo --token $token `
            --name "ponto-$env:COMPUTERNAME" --labels ponto --work _work --replace
        if ($LASTEXITCODE) { throw "O GitHub recusou o registro (token vencido ou errado?)" }
    } else {
        Write-Host "Executor ja registrado em $pasta; so refazendo a partida automatica."
    }

    # 3. partida automatica, sem janela: o Agendador chama um .vbs que abre o
    #    manter.ps1 escondido; ele religa o executor se ele cair
    @'
# Mantem o executor do GitHub ligado enquanto o Windows estiver com voce logado.
$m = New-Object Threading.Mutex($false, "Local\agente-ponto-executor")
if (-not $m.WaitOne(0)) { exit }          # ja tem um rodando
Set-Location $PSScriptRoot
while ($true) {
    & "$PSScriptRoot\run.cmd" | Out-Null
    Start-Sleep -Seconds 30
}
'@ | Set-Content -Encoding ASCII "$pasta\manter.ps1"

    @'
Set fso = CreateObject("Scripting.FileSystemObject")
pasta = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File """ & pasta & "\manter.ps1""", 0, False
'@ | Set-Content -Encoding ASCII "$pasta\iniciar.vbs"

    $eu = "$env:USERDOMAIN\$env:USERNAME"
    $acao = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$pasta\iniciar.vbs`"" -WorkingDirectory $pasta
    $gatilho = New-ScheduledTaskTrigger -AtLogOn -User $eu
    $config = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $quem = New-ScheduledTaskPrincipal -UserId $eu -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $tarefa -Action $acao -Trigger $gatilho -Settings $config `
        -Principal $quem -Description "Executor do GitHub Actions da Conferencia de ponto ($repo)" -Force | Out-Null

    # 4. liga agora mesmo e confere
    Stop-Executor
    Start-ScheduledTask -TaskName $tarefa
    Start-Sleep -Seconds 15
    if (Get-Process Runner.Listener -ErrorAction SilentlyContinue) {
        Write-Host "`nOK - executor ligado. No GitHub (Settings > Actions > Runners) ele aparece como 'Idle'." -ForegroundColor Green
    } else {
        Write-Host "`nO executor nao subiu. Veja os logs em $pasta\_diag" -ForegroundColor Red
    }
} catch {
    Write-Host "`nERRO: $($_.Exception.Message)" -ForegroundColor Red
} finally {
    Remove-Variable token -ErrorAction SilentlyContinue
}
Read-Host "`nEnter para fechar"
