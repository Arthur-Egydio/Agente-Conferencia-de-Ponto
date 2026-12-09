# Timesheet Verification Agent

[![Tests](https://github.com/Arthur-Egydio/Agente-Conferencia-de-Ponto/actions/workflows/testes.yml/badge.svg)](https://github.com/Arthur-Egydio/Agente-Conferencia-de-Ponto/actions/workflows/testes.yml)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/runs%20on-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)
![Telegram](https://img.shields.io/badge/report%20on-Telegram-26A5E4?logo=telegram&logoColor=white)

🇧🇷 [Versão em Português](./README.md) | 🇺🇸 English

> 📌 **Showcase.** This is the public mirror of the production project. The production version is private because the run executes on a company PC ([why](#engineering-decisions)); the code here is the same, just without the scheduling.

Automation agent that checks, **every day on its own**, the employee timesheets of an industrial company. It logs into the time-tracking system (**EzPoint Web**), downloads the previous day's report, applies the work schedule and Brazilian labor law (CLT) rules, and sends the manager a **Telegram** message listing absences, lateness, incomplete clock-ins, and overtime.

> Before, someone had to open the system every day and check each employee's card by hand. Now the check arrives ready on the phone first thing in the morning.

---

## Contents

- [What arrives on Telegram](#what-arrives-on-telegram)
- [How it works](#how-it-works)
- [Verification rules](#verification-rules)
- [No silent failure](#no-silent-failure)
- [Security and privacy](#security-and-privacy)
- [Engineering decisions](#engineering-decisions)
- [Project structure](#project-structure)
- [Getting it running](#getting-it-running)
- [Tests](#tests)

---

## What arrives on Telegram

One message a day, with employees grouped by severity and **each person's actual clock-ins**, whether within or outside the schedule. **Everyone on the timesheet appears**, including people on vacation or a day off, and each warning gets its own line. Example with fictitious names (translated: the real report is in Portuguese):

```text
📋 Timesheet for Tue, 12/01/2026
🕗 Schedule 08:00–12:00 / 13:00–17:00
👥 7 employees

━━━━━━━━━━━━
🔴 Absences (1)

Ana Souza
   ↳ no clock-in at all

━━━━━━━━━━━━
⚠️ Incomplete clock-ins (1)

Bruno Lima
🕒 08:00 · 12:00
   ↳ did not clock in for the afternoon

━━━━━━━━━━━━
🟠 Late arrivals and early departures (1)

Carla Dias
🕒 08:25 · 12:00 · 13:00 · 17:00
   ↳ arrived +25 min late

━━━━━━━━━━━━
🟢 Overtime (1)

Diego Rocha
🕒 07:55 · 12:00 · 13:00 · 18:02
   ↳ 1h02 extra

━━━━━━━━━━━━
✅ On time (2)

Elisa Prado
🕒 07:58 · 12:00 · 13:00 · 17:01

Fábio Nunes
🕒 08:03 · 12:01 · 12:59 · 17:00
   ↳ arrived +3 min (within tolerance)

━━━━━━━━━━━━
💤 Not scheduled that day (vacation or day off) (1)

• Gabriel Reis

━━━━━━━━━━━━
📊 EzPoint totals: lateness 25 min · absence 8h00 · overtime 1h02
```

On weekends and holidays, nobody is marked absent. Anyone who worked shows up under **🔵 Extra day worked**, with the hours logged; anyone who did not, under **💤 Day off**.

## How it works

```mermaid
flowchart LR
A["⏰ cron-job.org<br/>08:10 · 09:10 · 10:10 · 10:40"] -->|API workflow_dispatch| B["GitHub Actions<br/>queue + secrets + logs"]
R["⏰ GitHub schedule<br/>(backup)"] -.-> B
B -->|"self-hosted runner<br/>(waits for the PC)"| P["🖥️ Office PC"]
P --> C{"Pending days?<br/><i>tracked on the PC</i>"}
C -- none --> Z["ends"]
C -- "yesterday (and any backlog)" --> D["ezpoint_web.py<br/>login + download of<br/>the Timesheet Report (PDF)"]
D --> E["espelho.py<br/>reads the PDF by the position<br/>of the words on the page"]
E --> F["relatorio.py + feriados.py<br/>schedule and CLT rules"]
F --> G["telegrama.py<br/>📱 Telegram"]
G --> H["marks the day as sent"]
```

| Stage | Module | What it does |
|---|---|---|
| Fetch | [`ezpoint_web.py`](ezpoint_web.py) | Logs into EzPoint Web and downloads the day's timesheet report, with no browser: it replays over HTTP the same sequence of requests the screen makes. |
| Read | [`espelho.py`](espelho.py) | Extracts each employee's clock-ins and totals from the PDF. The columns are separated by the **horizontal position** of the words, because clock-ins and totals come out on the same line. |
| Verify | [`relatorio.py`](relatorio.py) | Applies the schedule, the CLT tolerance, and the incomplete clock-in rules, and builds the Telegram HTML message, splitting it if it goes over 4,000 characters. |
| Calendar | [`feriados.py`](feriados.py) | National, state (SP), and municipal holidays, with Easter calculated by the Meeus algorithm for the floating holidays. |
| Send | [`telegrama.py`](telegrama.py) | Sends via the Telegram Bot API, in a private chat with the manager. |
| Orchestrate | [`agente.py`](agente.py) | Decides what to do on each run: which days to send (yesterday and anything left over), send, retry later, or report the failure. |

## Verification rules

| Situation | How it appears |
|---|---|
| Business day with no clock-in at all | 🔴 **Absence** |
| Odd number of clock-ins, or only morning or only afternoon | ⚠️ **Incomplete clock-in**, stating what is missing |
| Arrival, lunch return, or departure outside the schedule | 🟠 **Late / early departure**, with the minutes |
| Difference of up to 5 min per punch (CLT, art. 58 §1) | ✅ Still **on time**, with a tolerance note |
| Overtime measured by EzPoint | 🟢 **Overtime** |
| Saturday, Sunday, or holiday with a clock-in | 🔵 **Extra day worked**, with the hours logged |
| Saturday, Sunday, or holiday with no clock-in | 💤 **Day off**: not an absence, but listed |
| Business day with no scheduled hours in EzPoint (vacation, day off) | 💤 **Not scheduled that day** |
| Business day where nobody has scheduled hours or absences in EzPoint (company break, bridge day) | Treated as a day off, like a holiday |
| Two clock-ins within 3 min of each other | Counted as one (a repeated punch on the clock) |

Each employee appears **only once**, in the most severe section.

## No silent failure

A report that sometimes doesn't arrive is worse than none, because the manager stops trusting it. That's why every failure scenario ends in a message:

| What can go wrong | What happens |
|---|---|
| GitHub's schedule runs late or skips the day (common on the free plan) | The main alarm is external (cron-job.org), and GitHub's schedule is the backup |
| EzPoint blocks cloud servers (HTTP 403) | The run executes on the office PC, over the network the system accepts ([why](#engineering-decisions)) |
| Office PC is off (night, weekend, holiday) | The triggers wait in GitHub's queue. When the PC turns on, the run sends **all the backlogged days** (up to 7), marked with ⏳ |
| EzPoint Web is overloaded or down (common at clock-in peaks: 08:00, 12:00, and 13:00) | Login retries 3 times in the same run, with 30 s and 90 s pauses; if it still fails, the run ends quietly and the 09:10 run tries again |
| Still failing all morning | The last attempt (10:40) sends **❌ with the reason** |
| The run crashes before Python starts (install issue, timeout) | A workflow step sends **❌ with a link to the log** |
| The external alarm fails | cron-job.org emails the person in charge |
| Several runs in the same morning | The agent tracks on the PC which days were already sent: the report **never arrives twice** |
| The PDF comes back with no days on it | A Telegram warning, instead of an empty message |
| Login refused or a secret is missing | The ❌ carries the reason EzPoint itself shows on screen (e.g., *Empresa não encontrada!*, “company not found”) or the name of the empty secret, never the value |

## Security and privacy

The project handles personal data (names, CPF, and PIS numbers in the PDFs) and the login of an HR system. The rules:

- **Credentials live only in [GitHub Secrets](https://docs.github.com/actions/security-guides/using-secrets-in-github-actions)**, which are encrypted and show up as `***` in the logs. No password, token, or ID exists in the code or in the git history.
- **A dedicated robot user** in EzPoint, with read-only access: if the credential leaks, it can't change anything.
- **PDFs and recordings are never versioned.** [`.gitignore`](.gitignore) blocks `*.pdf` and the data folders.
- **Diagnostic mode strips the password** from everything it writes to disk. EzPoint's login page returns the password in a hidden field, and an automated test guarantees it never reaches the file.
- **The browsing recorder masks passwords, PINs, CPF numbers, and MFA codes**, and never records cookies.
- **Local scripts ask for passwords without showing them on screen** and wipe them from memory when done.
- **The workflow runs with the minimum permissions:** the GitHub token only reads the code (`contents: read`).
- **The runner on the PC is a regular, non-admin user**, and only picks up jobs from this repository tagged `ponto`. The repository is deliberately private: with a self-hosted runner, a public repository would let an outside pull request run code on the PC.

## Engineering decisions

**Why access EzPoint Web instead of an API?** EzPoint has no public API. The first version read the report the system emails out (IMAP on a dedicated mailbox), but the system caps how many emails it sends. The current version fetches the PDF straight from the site.

**Why plain HTTP instead of an automated browser (Selenium/Playwright)?** EzPoint Web is a server-side forms application. I recorded a real browsing session with a custom recorder ([`ferramentas/gravador`](ferramentas/gravador)), built with Puppeteer, which logs pages, clicks, and requests with the sensitive data masked. From that recording, the agent replays only the necessary requests with `requests`. The result is faster, needs no browser, and breaks less often when the screen's layout changes.

**Why read the PDF by word position?** In the report, the clock-ins and the totals (CH, HN, EX, AT, FA…) come out on the same line of text. Extracting the running text mixes the two together. With `pdfplumber`, every word comes with its own x-coordinate: whatever sits to the left of the `CH` column is a clock-in, and the rest goes to the nearest total column.

**Why an external alarm?** In the first days in production, GitHub Actions' schedule skipped entire mornings without telling anyone, or fired up to 13 hours late. cron-job.org calls the `workflow_dispatch` API at the exact time. GitHub's schedule stays on as a backup, and tracking which days were already sent prevents duplicate sends.

**Why does the run execute on the office PC instead of GitHub's cloud?** In the cloud, login failed on almost every run for no apparent reason. The agent was changed to log the page it received, and it was an empty `HTTP 403 Forbidden`: EzPoint's server blocks the source address before it even looks at the login. I measured the same access from 40 test servers around the world: 34 got a 403, including ones in the US and Europe, and only 1 in 7 GitHub runs got through. It isn't a country block (São Paulo got through, so did some US servers): everything points to a reputation list for datacenter addresses. Over the office's own internet connection, access always worked. So GitHub still handles the schedule, the secrets, and the logs, but the job runs on a **self-hosted runner** on the office PC, installed without admin rights by [`scripts/instalar_runner.ps1`](scripts/instalar_runner.ps1). The cost is depending on the PC being on, and the agent makes up for it by sending the backlogged days as soon as it's back.

**Why an ignore list instead of a fixed employee list?** In the report, a former employee the system still lists looks identical to someone who was absent: an 8h schedule and an 8h absence. A fixed list of who goes in the report would miss every new hire. So the agent reads everyone off the screen and removes only the configured ids. Anyone newly hired shows up automatically, and only codes — never names — live in the configuration.

## Project structure

```text
├── agente.py              # orchestrates one run: fetch → read → verify → send
├── ezpoint_web.py         # EzPoint Web HTTP client (login + PDF report)
├── espelho.py             # reads the PDF by word position
├── relatorio.py           # verification rules and the Telegram message
├── feriados.py            # holiday calendar (national, SP, and municipal)
├── telegrama.py           # sends via the Telegram Bot API
├── main.py                # local test with a PDF saved on the computer
├── tests/                 # pytest, with a local fake EzPoint Web
├── scripts/               # PC runner installer and local PowerShell tests
├── ferramentas/gravador/  # browsing recorder (Puppeteer) used to map the site
├── ferramentas/vitrine.py # publishes the public copy of this repository, checking what cannot leak
└── .github/workflows/
    ├── ponto.yml          # the daily run
    └── testes.yml         # CI for the tests on every push
```

## Getting it running

<details>
<summary><b>1. Repository secrets</b> (Settings → Secrets and variables → Actions)</summary>

| Secret | What it is |
|---|---|
| `EZPOINT_EMPRESA` | Company code for the EzPoint Web login |
| `EZPOINT_USUARIO` | The robot's dedicated user (read-only, no MFA) |
| `EZPOINT_SENHA` | That user's password |
| `TELEGRAM_TOKEN` | Bot token, generated with [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_CHAT_ID` | ID of the private chat that receives the report |

Optional, under **Variables** (not a secret): `EZPOINT_IGNORAR`, with the EzPoint ids left out of the report, comma-separated. Useful for former employees the system still lists: in the report they show up absent every day. The local test (step 3) shows each employee's id.

</details>

<details>
<summary><b>2. Alarm on cron-job.org</b></summary>

Create a *fine-grained* token on GitHub, scoped to this repository only, with **Actions: Read and write** permission. Then set up two cron jobs in the `America/Sao_Paulo` timezone, both with:

- URL: `POST https://api.github.com/repos/<owner>/<repo>/actions/workflows/ponto.yml/dispatches`
- Headers: `Accept: application/vnd.github+json`, `Authorization: Bearer <token>`, `X-GitHub-Api-Version: 2026-03-10`, and `Content-Type: application/json`

| Cron job | Times | Body |
|---|---|---|
| Run | 08:10, 09:10, and 10:10 | `{"ref":"main"}` |
| Last attempt | 10:40 | `{"ref":"main","inputs":{"ultima_tentativa":"true"}}` |

Turn on cron-job.org's own email alert for failures.

Finally, create the **Variable** `CRON_TOKEN_VENCE` with the token's expiry date (`YYYY-MM-DD`). Starting 30 days before that, the morning report carries a 🔑 reminder to renew it.

**Renewing the token:** generate another one just like it (same repository and permission), swap the value in the `Authorization` header on both cron jobs, run each one's *Test run* (expect a 2xx response), and update `CRON_TOKEN_VENCE`. Then delete the old token on GitHub.

</details>

<details>
<summary><b>3. Runner on the office PC</b></summary>

Under **Settings → Actions → Runners → New self-hosted runner → Windows**, copy the value that comes after `--token` and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar_runner.ps1
```

The script downloads GitHub's official runner, checks its SHA-256, registers it with the `ponto` tag, and creates a Windows Task Scheduler task that starts it with no window every time the user logs in. No admin rights needed. To uninstall: the same command with `-Remover`.

</details>

<details>
<summary><b>4. Testing on the computer before turning it on</b></summary>

```powershell
scripts\testar_ezpoint.ps1
```

Asks for the company, user, and password (the password doesn't show on screen), logs into EzPoint Web, and shows yesterday's report on screen, without sending anything to Telegram.

</details>

<details>
<summary><b>5. Running on demand or resending a day</b></summary>

Under **Actions → Conferência de ponto → Run workflow**, you can pick a day (`YYYY-MM-DD`) and tick **reenviar** (resend).

</details>

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

The suite runs on every push ([`testes.yml`](.github/workflows/testes.yml)) and covers:

- **The EzPoint Web client** against a **local fake server** that mimics the real site: login going through two servers, a refusal with the reason the site shows, a retry when the site is overloaded (but never repeating a wrong password), the employee list, batch processing of 7 at a time, waiting for the PDF to be ready, and the guarantee that the password is never written to disk.
- **Verification rules**: CLT tolerance, lateness, early departures, incomplete clock-ins, repeated punches, overtime, weekends, holidays, and days off registered only in EzPoint.
- **Message**: every employee on the timesheet appears in some section (12/08/2026, a municipal holiday, reproduced with fictitious names), one warning per line, and a long message is split between employees, never in the middle of one.
- **Calendar**: Easter across four years, floating holidays, and two holidays on the same day.
- **Orchestration**: the reminder to renew the alarm's token, which days to send (including the week the PC was off, with a single login), when to retry quietly, when to report failure, and what gets tracked as sent.

---

Built by **[Arthur Egydio](https://github.com/Arthur-Egydio)**.
