// Gravador do caminho no EzPoint Web: abre o Chrome, você faz login e gera o
// espelho de ponto normalmente, e ele anota as páginas, cliques e formulários
// em gravacao\caminho.jsonl. Senha, PIN, CPF e código MFA viram "***" e
// cookies não são gravados. Os PDFs baixados ficam em gravacao\.
//
//     npm install        (uma vez)
//     node gravar.js     (feche o Chrome quando terminar)

const fs = require("fs");
const path = require("path");
const puppeteer = require("puppeteer-core");

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const SITE = "https://ezpoint.com.br/";
const SAIDA = path.join(__dirname, "gravacao");
const LOG = path.join(SAIDA, "caminho.jsonl");
const SENSIVEL = /senha|pin|password|cpf|chave|token|mfa/i;
const IGNORAR = new Set(["image", "stylesheet", "font", "media", "script", "ping"]);

fs.mkdirSync(SAIDA, { recursive: true });
fs.writeFileSync(LOG, "");
const inicio = Date.now();
const anotar = (evento, dados) =>
  fs.appendFileSync(LOG, JSON.stringify({ s: ((Date.now() - inicio) / 1000).toFixed(1), evento, ...dados }) + "\n");

function tirarSegredoJson(v) {
  if (Array.isArray(v)) return v.map(tirarSegredoJson);
  if (v && typeof v === "object") {
    return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, SENSIVEL.test(k) ? "***" : tirarSegredoJson(x)]));
  }
  return v;
}

function semSegredo(texto) {
  if (!texto) return texto;
  try {
    return JSON.stringify(tirarSegredoJson(JSON.parse(texto)));
  } catch {}
  const campos = new URLSearchParams(texto);
  for (const k of [...campos.keys()]) if (SENSIVEL.test(k)) campos.set(k, "***");
  return campos.toString();
}

function urlSemSegredo(u) {
  try {
    const url = new URL(u);
    for (const k of [...url.searchParams.keys()]) if (SENSIVEL.test(k)) url.searchParams.set(k, "***");
    return url.toString();
  } catch {
    return u;
  }
}

// roda dentro de cada página e frame: conta o que foi clicado e enviado
function espiao() {
  const descrever = (el) => {
    if (!el || !el.tagName) return null;
    const alvo = el.closest("a,button,input,select,li,[onclick]") || el;
    return {
      tag: alvo.tagName.toLowerCase(),
      id: alvo.id || undefined,
      name: alvo.getAttribute("name") || undefined,
      classe: alvo.className && typeof alvo.className === "string" ? alvo.className.slice(0, 80) : undefined,
      texto: (alvo.innerText || alvo.value || alvo.title || "").trim().slice(0, 80) || undefined,
      href: alvo.getAttribute("href") || undefined,
      onclick: (alvo.getAttribute("onclick") || "").slice(0, 200) || undefined,
      frame: location.pathname,
    };
  };
  document.addEventListener("click", (e) => window.__anotar && window.__anotar("clique", descrever(e.target)), true);
  document.addEventListener("change", (e) => {
    const el = e.target;
    if (!el || !el.name) return;
    const valor = /senha|pin|password|cpf|chave/i.test(el.name) || el.type === "password" ? "***" : String(el.value).slice(0, 80);
    window.__anotar && window.__anotar("campo", { name: el.name, id: el.id || undefined, tipoCampo: el.type, valor, frame: location.pathname });
  }, true);
  document.addEventListener("submit", (e) => {
    const f = e.target;
    window.__anotar && window.__anotar("formulario", {
      action: f.getAttribute("action"), method: f.method, campos: [...f.elements].map((x) => x.name).filter(Boolean), frame: location.pathname,
    });
  }, true);
}

async function vigiar(page) {
  await page.exposeFunction("__anotar", (tipo, dados) => anotar(tipo, dados || {})).catch(() => {});
  await page.evaluateOnNewDocument(espiao);
  page.on("request", (r) => {
    if (IGNORAR.has(r.resourceType())) return;
    anotar("pedido", { metodo: r.method(), url: urlSemSegredo(r.url()), tipoRecurso: r.resourceType(), corpo: semSegredo(r.postData()) });
  });
  page.on("response", async (r) => {
    if (IGNORAR.has(r.request().resourceType())) return;
    const h = r.headers();
    const resp = { status: r.status(), url: urlSemSegredo(r.url()), conteudo: h["content-type"], anexo: h["content-disposition"] };
    if (h.location) resp.redireciona = urlSemSegredo(h.location);
    if ((h["content-type"] || "").includes("json")) {
      resp.json = await r.text().then((t) => semSegredo(t).slice(0, 1500)).catch(() => undefined);
    }
    anotar("resposta", resp);
  });
  page.on("framenavigated", (f) => anotar("pagina", { url: urlSemSegredo(f.url()), frame: f === page.mainFrame() ? "principal" : f.name() || "frame" }));
}

(async () => {
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: false,
    defaultViewport: null,
    args: ["--start-maximized"],
  });
  const cdp = await browser.target().createCDPSession();
  await cdp.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: SAIDA, eventsEnabled: true });
  cdp.on("Browser.downloadWillBegin", (d) => anotar("download", { url: urlSemSegredo(d.url), arquivo: d.suggestedFilename }));

  browser.on("targetcreated", async (t) => {
    if (t.type() !== "page") return;
    anotar("nova_aba", { url: urlSemSegredo(t.url()) });
    const p = await t.page();
    if (p) await vigiar(p);
  });

  const page = (await browser.pages())[0];
  await vigiar(page);
  await page.goto(SITE);
  console.log("Chrome aberto. Faça login, gere o espelho de ponto de ontem e baixe o PDF.");
  console.log("Quando terminar, feche o Chrome.");

  browser.on("disconnected", () => {
    console.log(`\nPronto. Caminho gravado em ${LOG}`);
    process.exit(0);
  });

  if (process.env.GRAVADOR_TESTE) {   // autoteste: preenche dados falsos e fecha
    await page.type("#loginEmpresa", "empresa-teste");
    await page.type("#loginSenha", "senha-falsa-123");
    await page.click("#loginUsuario");
    await new Promise((r) => setTimeout(r, 1500));
    await browser.close();
  }
})();
