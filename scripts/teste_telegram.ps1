# Teste do bot do Telegram - Agente de Ponto
# Pede o token sem mostrar na tela e envia uma mensagem de teste.

$tokenSeguro = Read-Host "Cole o token do bot (nao aparece na tela)" -AsSecureString
$token = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($tokenSeguro))
$chatId = Read-Host "Digite o seu Chat ID"

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$texto = @"
✅ <b>Teste do Agente de Ponto</b>

Se você está lendo isto, o bot está pronto para mandar o relatório diário.
"@

$corpo = @{ chat_id = $chatId; text = $texto; parse_mode = "HTML" } | ConvertTo-Json
$bytes = [Text.Encoding]::UTF8.GetBytes($corpo)

try {
    $r = Invoke-RestMethod -Method Post -Uri "https://api.telegram.org/bot$token/sendMessage" `
        -ContentType "application/json; charset=utf-8" -Body $bytes
    if ($r.ok) { Write-Host "`nOK - mensagem enviada. Confira o Telegram." -ForegroundColor Green }
} catch {
    Write-Host "`nFALHOU: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "401 = token errado ou revogado | 400 'chat not found' = Chat ID errado ou voce nao mandou 'oi' ao bot"
}

Read-Host "`nEnter para fechar"
