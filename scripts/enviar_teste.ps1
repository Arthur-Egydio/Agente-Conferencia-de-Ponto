# Manda no Telegram o relatório do PDF de exemplo (pede o token sem mostrar na tela).
Set-Location (Split-Path $PSScriptRoot)   # raiz do projeto
try {
    $py = (Get-Command python -ErrorAction Stop).Source
    Write-Host "Python: $py"
    $pdf = Get-ChildItem .\exemplos\*.pdf -ErrorAction Stop | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $pdf) { throw "Nenhum PDF na pasta exemplos" }
    Write-Host "PDF: $($pdf.Name)`n"

    $s = Read-Host "Cole o token do bot (nao aparece na tela)" -AsSecureString
    $env:TELEGRAM_TOKEN = ([Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))).Trim()
    $env:TELEGRAM_CHAT_ID = (Read-Host "Digite o seu Chat ID").Trim()

    & $py main.py $pdf.FullName --enviar
    if ($LASTEXITCODE -ne 0) { Write-Host "`nFALHOU (veja a mensagem acima)" -ForegroundColor Red }
    else { Write-Host "`nOK - confira o Telegram" -ForegroundColor Green }
} catch {
    Write-Host "`nERRO: $($_.Exception.Message)" -ForegroundColor Red
}
Read-Host "`nEnter para fechar"
