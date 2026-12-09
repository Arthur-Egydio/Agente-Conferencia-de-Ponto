# Agente de Conferência de Ponto

[![Testes](https://github.com/Arthur-Egydio/Agente-Conferencia-de-Ponto/actions/workflows/testes.yml/badge.svg)](https://github.com/Arthur-Egydio/Agente-Conferencia-de-Ponto/actions/workflows/testes.yml)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/roda%20em-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)
![Telegram](https://img.shields.io/badge/relat%C3%B3rio%20no-Telegram-26A5E4?logo=telegram&logoColor=white)

🇧🇷 Português | 🇺🇸 [Switch to English](./README.en.md)

> 📌 **Vitrine.** Este é o espelho público do projeto em produção. A versão de produção é privada porque a rodada executa num PC da empresa ([por quê](#decisões-de-engenharia)); aqui o código é o mesmo, só sem o agendamento.

Agente de automação que confere **todo dia, sozinho**, o cartão de ponto dos colaboradores de uma empresa industrial. Ele entra no sistema de ponto (**EzPoint Web**), baixa o espelho do dia anterior, aplica as regras da jornada e da CLT e manda no **Telegram** do gestor uma lista com faltas, atrasos, batidas incompletas e horas extras.

> Antes, alguém abria o sistema todo dia e conferia o cartão de cada colaborador. Agora a conferência chega pronta no celular no começo da manhã.

---

## Sumário

- [O que chega no Telegram](#o-que-chega-no-telegram)
- [Como funciona](#como-funciona)
- [Regras de conferência](#regras-de-conferência)
- [Nenhuma falha silenciosa](#nenhuma-falha-silenciosa)
- [Segurança e privacidade](#segurança-e-privacidade)
- [Decisões de engenharia](#decisões-de-engenharia)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Como colocar para rodar](#como-colocar-para-rodar)
- [Testes](#testes)

---

## O que chega no Telegram

Uma mensagem por dia, com os colaboradores agrupados por gravidade e **as batidas reais de cada um**, dentro ou fora do horário. **Todo mundo do espelho aparece**, inclusive quem estava de férias ou folga, e cada aviso fica numa linha própria. Exemplo com nomes fictícios:

```text
📋 Ponto de ter, 01/12/2026
🕗 Jornada 08:00–12:00 / 13:00–17:00
👥 7 colaboradores

━━━━━━━━━━━━
🔴 Faltas (1)

Ana Souza
   ↳ sem nenhuma batida

━━━━━━━━━━━━
⚠️ Batidas incompletas (1)

Bruno Lima
🕒 08:00 · 12:00
   ↳ não registrou a tarde

━━━━━━━━━━━━
🟠 Atrasos e saídas antecipadas (1)

Carla Dias
🕒 08:25 · 12:00 · 13:00 · 17:00
   ↳ entrada +25 min

━━━━━━━━━━━━
🟢 Horas extras (1)

Diego Rocha
🕒 07:55 · 12:00 · 13:00 · 18:02
   ↳ extra 1h02

━━━━━━━━━━━━
✅ No horário (2)

Elisa Prado
🕒 07:58 · 12:00 · 13:00 · 17:01

Fábio Nunes
🕒 08:03 · 12:01 · 12:59 · 17:00
   ↳ entrada +3 min (tolerância)

━━━━━━━━━━━━
💤 Sem escala no dia (férias ou folga) (1)

• Gabriel Reis

━━━━━━━━━━━━
📊 Totais do EzPoint: atraso 25 min · falta 8h00 · extra 1h02
```

Nos fins de semana e feriados ninguém leva falta. Quem trabalhou aparece em **🔵 Dia extra trabalhado**, com as horas feitas; quem não trabalhou, em **💤 De folga**.

## Como funciona

```mermaid
flowchart LR
    A["⏰ cron-job.org<br/>08:10 · 09:10 · 10:10 · 10:40"] -->|API workflow_dispatch| B["GitHub Actions<br/>fila + secrets + logs"]
    R["⏰ Agendamento do GitHub<br/>(reserva)"] -.-> B
    B -->|"runner self-hosted<br/>(espera o PC ligar)"| P["🖥️ PC do escritório"]
    P --> C{"Dias pendentes?<br/><i>anotados no PC</i>"}
    C -- nenhum --> Z["encerra"]
    C -- "ontem (e os atrasados)" --> D["ezpoint_web.py<br/>login + download do<br/>Espelho de Pontos (PDF)"]
    D --> E["espelho.py<br/>lê o PDF pela posição<br/>das palavras na página"]
    E --> F["relatorio.py + feriados.py<br/>regras da jornada e da CLT"]
    F --> G["telegrama.py<br/>📱 Telegram"]
    G --> H["anota o dia como enviado"]
```

| Etapa | Módulo | O que faz |
|---|---|---|
| Buscar | [`ezpoint_web.py`](ezpoint_web.py) | Faz login no EzPoint Web e baixa o espelho de ponto do dia, sem navegador: refaz por HTTP a mesma sequência de pedidos que a tela faz. |
| Ler | [`espelho.py`](espelho.py) | Extrai do PDF as batidas e os totais de cada colaborador. As colunas são separadas pela **posição horizontal** das palavras, porque batidas e totais saem na mesma linha. |
| Conferir | [`relatorio.py`](relatorio.py) | Aplica a jornada, a tolerância da CLT e as regras de batida incompleta, e monta a mensagem em HTML do Telegram, partindo-a se passar de 4.000 caracteres. |
| Calendário | [`feriados.py`](feriados.py) | Feriados nacionais, estadual (SP) e municipal, com a Páscoa calculada pelo algoritmo de Meeus para os feriados móveis. |
| Enviar | [`telegrama.py`](telegrama.py) | Envia pela Bot API do Telegram, numa conversa privada com o gestor. |
| Orquestrar | [`agente.py`](agente.py) | Decide o que fazer em cada rodada: quais dias mandar (ontem e os que ficaram para trás), enviar, tentar de novo mais tarde ou avisar a falha. |

## Regras de conferência

| Situação | Como aparece |
|---|---|
| Dia útil sem nenhuma batida | 🔴 **Falta** |
| Número ímpar de batidas, ou só manhã ou só tarde | ⚠️ **Batida incompleta**, dizendo o que faltou |
| Entrada, volta do almoço ou saída fora do horário | 🟠 **Atraso / saída antecipada**, com os minutos |
| Diferença de até 5 min por marcação (CLT, art. 58 §1º) | ✅ Continua **no horário**, com nota de tolerância |
| Hora extra apurada pelo EzPoint | 🟢 **Horas extras** |
| Sábado, domingo ou feriado com batida | 🔵 **Dia extra trabalhado**, com as horas feitas |
| Sábado, domingo ou feriado sem batida | 💤 **De folga**: não é falta, mas aparece na lista |
| Dia útil sem carga horária no EzPoint (férias, folga) | 💤 **Sem escala no dia** |
| Dia útil em que ninguém tem carga horária nem falta no EzPoint (recesso, ponte) | Tratado como folga, igual a feriado |
| Duas batidas com até 3 min de diferença | Contam como uma só (batida repetida no relógio) |

Cada colaborador aparece **uma vez só**, na seção mais grave.

## Nenhuma falha silenciosa

Um relatório que às vezes não chega é pior do que nenhum, porque o gestor deixa de confiar. Por isso todo cenário de falha termina numa mensagem:

| O que pode dar errado | O que acontece |
|---|---|
| O agendamento do GitHub atrasa ou pula o dia (comum no plano gratuito) | O despertador principal é externo (cron-job.org) e o do GitHub fica de reserva |
| O EzPoint barra servidores de nuvem (HTTP 403) | A rodada executa no PC do escritório, pela rede que o sistema aceita ([por quê](#decisões-de-engenharia)) |
| PC do escritório desligado (noite, fim de semana, feriado) | Os disparos esperam na fila do GitHub. Quando o PC liga, a rodada manda **todos os dias atrasados** (até 7), marcados com ⏳ |
| O EzPoint Web fica sobrecarregado ou fora do ar (comum nos picos de batida, 08:00, 12:00 e 13:00) | O login tenta 3 vezes na mesma rodada, com 30 s e 90 s de pausa; se não der, a rodada termina quieta e a das 09:10 tenta de novo |
| Continua falhando a manhã inteira | A última tentativa (10:40) manda **❌ com o motivo** |
| A rodada quebra antes do Python (instalação, tempo estourado) | Um passo do workflow manda **❌ com o link do log** |
| O despertador externo falha | O cron-job.org manda e-mail ao responsável |
| Várias rodadas na mesma manhã | O agente anota no PC os dias já enviados: o relatório **nunca chega repetido** |
| O PDF vem sem nenhum dia | Aviso no Telegram, em vez de uma mensagem vazia |
| Login recusado ou secret faltando | O ❌ traz o motivo que o próprio EzPoint mostra na tela (ex.: *Empresa não encontrada!*) ou o nome do secret vazio, nunca o valor |

## Segurança e privacidade

O projeto lida com dados pessoais (nomes, CPF e PIS nos PDFs) e com o login de um sistema de RH. As regras:

- **Credenciais só nos [Secrets do GitHub](https://docs.github.com/actions/security-guides/using-secrets-in-github-actions)**, que são criptografados e aparecem como `***` nos logs. Nenhuma senha, token ou ID existe no código ou no histórico do git.
- **Usuário dedicado ao robô** no EzPoint, só com permissão de consulta: se a credencial vazar, ela não altera nada.
- **PDFs e gravações nunca são versionados.** O [`.gitignore`](.gitignore) bloqueia `*.pdf` e as pastas de dados.
- **O modo diagnóstico apaga a senha** de tudo o que grava em disco. A página de login do EzPoint devolve a senha num campo oculto, e um teste automático garante que ela nunca chega ao arquivo.
- **O gravador de navegação mascara senha, PIN, CPF e código MFA** e não grava cookies.
- **Scripts locais pedem as senhas sem mostrá-las na tela** e as apagam da memória ao terminar.
- **O workflow roda com o mínimo de permissões:** o token do GitHub só lê o código (`contents: read`).
- **O executor no PC é um usuário comum, sem administrador**, e só pega trabalhos deste repositório com a etiqueta `ponto`. O repositório é privado de propósito: com executor próprio, um repositório público deixaria um *pull request* de fora rodar código no PC.

## Decisões de engenharia

**Por que acessar o EzPoint Web, e não uma API?** O EzPoint não tem API pública. A primeira versão lia o espelho que o sistema manda por e-mail (IMAP numa caixa dedicada), mas o sistema limita o número de e-mails. A versão atual busca o PDF direto no site.

**Por que HTTP puro, e não um navegador automatizado (Selenium/Playwright)?** O EzPoint Web é uma aplicação de formulários no servidor. Gravei uma navegação real com um gravador próprio ([`ferramentas/gravador`](ferramentas/gravador)), feito com Puppeteer, que anota páginas, cliques e pedidos com os dados sensíveis mascarados. A partir da gravação, o agente refaz só os pedidos necessários com `requests`. O resultado é mais rápido, dispensa navegador e quebra menos com mudança visual na tela.

**Por que ler o PDF pela posição das palavras?** No espelho, as batidas e os totais (CH, HN, EX, AT, FA…) saem na mesma linha de texto. Extrair o texto corrido mistura as duas coisas. Com `pdfplumber`, cada palavra vem com a sua coordenada x: o que fica à esquerda da coluna `CH` é batida, e o resto vai para a coluna de total mais próxima.

**Por que um despertador externo?** Nos primeiros dias em produção, o agendamento do GitHub Actions pulou manhãs inteiras sem avisar ninguém, ou disparou com até 13 horas de atraso. O cron-job.org chama a API `workflow_dispatch` no horário exato. O agendamento do GitHub continua como reserva, e a anotação dos dias enviados impede envio duplicado.

**Por que a rodada executa no PC do escritório, e não na nuvem do GitHub?** Na nuvem, o login falhava em quase todas as rodadas sem motivo aparente. O agente passou a descrever a página recebida, e ela era um `HTTP 403 Forbidden` vazio: o servidor do EzPoint barra o endereço de origem antes de olhar o login. Medi o mesmo acesso a partir de 40 servidores de teste pelo mundo: 34 levaram 403, inclusive nos EUA e na Europa, e só 1 em 7 rodadas do GitHub passou. Não é bloqueio por país (São Paulo passou, alguns servidores americanos também): tudo indica uma lista de reputação de endereços de *datacenter*. Pela internet do escritório o acesso sempre funcionou. Por isso o GitHub continua cuidando da agenda, dos secrets e dos logs, mas o trabalho roda num **runner self-hosted** no PC do escritório, instalado sem administrador por [`scripts/instalar_runner.ps1`](scripts/instalar_runner.ps1). O preço é depender do PC ligado, e o agente compensa mandando os dias atrasados assim que ele volta.

**Por que uma lista de ignorados, e não uma lista fixa de colaboradores?** No espelho, um ex-colaborador que o sistema ainda lista é idêntico a alguém que faltou: jornada de 8h e falta de 8h. Uma lista fixa de quem entra no relatório esqueceria cada contratação nova. Por isso o agente pega todos da tela e tira só os ids configurados. Quem é contratado entra sozinho, e só códigos, nunca nomes, ficam na configuração.

## Estrutura do projeto

```text
├── agente.py              # orquestra uma rodada: buscar → ler → conferir → enviar
├── ezpoint_web.py         # cliente HTTP do EzPoint Web (login + espelho em PDF)
├── espelho.py             # leitura do PDF pela posição das palavras
├── relatorio.py           # regras de conferência e mensagem do Telegram
├── feriados.py            # calendário de feriados (nacionais, SP e municipal)
├── telegrama.py           # envio pela Bot API do Telegram
├── main.py                # teste local com um PDF salvo no computador
├── tests/                 # pytest, com um EzPoint Web falso local
├── scripts/               # instalador do executor no PC e testes locais em PowerShell
├── ferramentas/gravador/  # gravador de navegação (Puppeteer) usado para mapear o site
├── ferramentas/vitrine.py # publica a cópia pública deste repositório, conferindo o que não pode vazar
└── .github/workflows/
    ├── ponto.yml          # a rodada diária
    └── testes.yml         # CI dos testes a cada push
```

## Como colocar para rodar

<details>
<summary><b>1. Secrets do repositório</b> (Settings → Secrets and variables → Actions)</summary>

| Secret | O que é |
|---|---|
| `EZPOINT_EMPRESA` | Código da empresa no login do EzPoint Web |
| `EZPOINT_USUARIO` | Usuário dedicado ao robô (só consulta, sem MFA) |
| `EZPOINT_SENHA` | Senha desse usuário |
| `TELEGRAM_TOKEN` | Token do bot, gerado no [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_CHAT_ID` | ID da conversa privada que recebe o relatório |

Opcional, em **Variables** (não é segredo): `EZPOINT_IGNORAR`, com os ids do EzPoint que ficam fora do relatório, separados por vírgula. Serve para ex-colaboradores que o sistema ainda lista: no espelho eles aparecem com falta todo dia. O teste local (passo 3) mostra o id de cada colaborador.

</details>

<details>
<summary><b>2. Despertador no cron-job.org</b></summary>

Crie um token *fine-grained* no GitHub, só para este repositório, com a permissão **Actions: Read and write**. Depois cadastre dois cronjobs no fuso `America/Sao_Paulo`, ambos com:

- URL: `POST https://api.github.com/repos/<dono>/<repo>/actions/workflows/ponto.yml/dispatches`
- Headers: `Accept: application/vnd.github+json`, `Authorization: Bearer <token>`, `X-GitHub-Api-Version: 2026-03-10` e `Content-Type: application/json`

| Cronjob | Horários | Corpo |
|---|---|---|
| Rodada | 08:10, 09:10 e 10:10 | `{"ref":"main"}` |
| Última tentativa | 10:40 | `{"ref":"main","inputs":{"ultima_tentativa":"true"}}` |

Ative o aviso de falha por e-mail do próprio cron-job.org.

Por último, crie a **Variable** `CRON_TOKEN_VENCE` com a data de vencimento do token (`AAAA-MM-DD`). A partir de 30 dias antes, o relatório da manhã traz um 🔑 lembrando de renovar.

**Renovar o token:** gere outro igual (mesmo repositório e permissão), troque o valor do header `Authorization` nos dois cronjobs, rode o *Test run* de cada um (resposta 2xx) e atualize `CRON_TOKEN_VENCE`. Depois apague o token antigo no GitHub.

</details>

<details>
<summary><b>3. Executor no PC do escritório</b></summary>

Em **Settings → Actions → Runners → New self-hosted runner → Windows**, copie o valor que vem depois de `--token` e rode:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar_runner.ps1
```

O script baixa o executor oficial do GitHub, confere o SHA-256, registra com a etiqueta `ponto` e cria uma tarefa no Agendador do Windows que o liga sem janela sempre que o usuário entra. Não precisa de administrador. Para desinstalar: o mesmo comando com `-Remover`.

</details>

<details>
<summary><b>4. Testar no computador antes de ligar</b></summary>

```powershell
scripts\testar_ezpoint.ps1
```

Pede empresa, usuário e senha (a senha não aparece na tela), entra no EzPoint Web e mostra o relatório de ontem na tela, sem mandar nada ao Telegram.

</details>

<details>
<summary><b>5. Rodar na hora ou reenviar um dia</b></summary>

Em **Actions → Conferência de ponto → Run workflow** dá para escolher o dia (`AAAA-MM-DD`) e marcar **reenviar**.

</details>

## Testes

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

A suíte roda a cada push ([`testes.yml`](.github/workflows/testes.yml)) e cobre:

- **Cliente do EzPoint Web** contra um **servidor falso local** que imita o site de verdade: login passando por dois servidores, recusa com o motivo que o site mostra, nova tentativa quando o site está sobrecarregado (mas nunca repetindo senha errada), lista de colaboradores, processamento em lotes de 7, espera do PDF ficar pronto e a garantia de que a senha nunca é gravada.
- **Regras de conferência**: tolerância da CLT, atrasos, saídas antecipadas, batidas incompletas, repetidas, horas extras, fins de semana, feriados e folgas cadastradas só no EzPoint.
- **Mensagem**: todo colaborador do espelho aparece em alguma seção (o dia 08/12/2026, feriado municipal, reproduzido com nomes fictícios), um aviso por linha e mensagem longa partida entre colaboradores, nunca no meio de um.
- **Calendário**: Páscoa por quatro anos, feriados móveis e dois feriados no mesmo dia.
- **Orquestração**: lembrete de renovar o token do despertador, que dias mandar (inclusive a semana em que o PC ficou desligado, com um login só), quando tentar de novo em silêncio, quando avisar a falha e o que anotar como enviado.

---

Desenvolvido por **[Arthur Egydio](https://github.com/Arthur-Egydio)**.
