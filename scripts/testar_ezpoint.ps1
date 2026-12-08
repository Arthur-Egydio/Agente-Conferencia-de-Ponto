# Testa no seu PC o login e o download do espelho de ontem no EzPoint Web.
# A senha e digitada sem aparecer na tela, nao e salva em lugar nenhum e sai
# da memoria no fim. O relatorio aparece aqui na tela: nada vai para o Telegram.
# As respostas do site ficam em ferramentas\gravador\gravacao\diagnostico
# (fora do git, com a senha apagada).
Set-Location (Split-Path $PSScriptRoot)   # raiz do projeto
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try {
    python -m pip install -q -r requirements.txt
    $env:EZPOINT_EMPRESA = (Read-Host "Empresa no EzPoint").Trim()
    $env:EZPOINT_USUARIO = (Read-Host "Usuario").Trim()
    $s = Read-Host "Senha (nao aparece na tela)" -AsSecureString
    $env:EZPOINT_SENHA = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
    $env:EZPOINT_IGNORAR = (Read-Host "Ids a ignorar, separados por virgula (Enter = nenhum)").Trim()

    python agente.py --mostrar --diagnostico ferramentas\gravador\gravacao\diagnostico
    if ($LASTEXITCODE -eq 0) { Write-Host "`nOK - o agente entrou no EzPoint Web e montou o relatorio" -ForegroundColor Green }
    else { Write-Host "`nFALHOU (veja a mensagem acima)" -ForegroundColor Red }
} catch {
    Write-Host "`nERRO: $($_.Exception.Message)" -ForegroundColor Red
} finally {
    Remove-Item Env:EZPOINT_SENHA, Env:EZPOINT_USUARIO, Env:EZPOINT_EMPRESA, Env:EZPOINT_IGNORAR -ErrorAction SilentlyContinue
}
Read-Host "`nEnter para fechar"
