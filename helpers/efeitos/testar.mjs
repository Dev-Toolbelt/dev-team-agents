// Testa as demonstrações no Chrome, sem dependências (Node 22+).
// Uso: node testar.mjs [--fotos <pasta>] [--parte 1/3] [--paralelo 4] [filtro ...]
import { spawn } from 'node:child_process';
import { mkdtempSync, readdirSync, readFileSync, writeFileSync, mkdirSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const RAIZ = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'skills', 'design', 'visual-reference-library', 'efeitos');
const args = process.argv.slice(2);
const iFotos = args.indexOf('--fotos');
const FOTOS = iFotos >= 0 ? args.splice(iFotos, 2)[1] : null;
if (FOTOS) mkdirSync(FOTOS, { recursive: true });
const iParte = args.indexOf('--parte');
const [PARTE, PARTES] = iParte >= 0 ? args.splice(iParte, 2)[1].split('/').map(Number) : [1, 1];
const iParalelo = args.indexOf('--paralelo');
const PARALELO = iParalelo >= 0 ? Number(args.splice(iParalelo, 2)[1]) : 4;
if (!Number.isInteger(PARALELO) || PARALELO < 1) { console.log('--paralelo pede um número inteiro a partir de 1.'); process.exit(1); }
const CHROME = process.env.CHROME || ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(existsSync);
if (!CHROME) { console.log('Chrome não encontrado. Informe o caminho na variável CHROME.'); process.exit(1); }
const pastas = readdirSync(RAIZ, { withFileTypes: true }).filter((d) => d.isDirectory() && !d.name.startsWith('_') && d.name !== 'prompts').map((d) => d.name).sort();
const arquivos = pastas.flatMap((p) => readdirSync(join(RAIZ, p)).filter((f) => f.endsWith('.html')).sort().map((f) => `${p}/${f}`))
  .filter((f) => !args.length || args.some((a) => f.includes(a)))
  .filter((_, i) => i % PARTES === PARTE - 1);
if (!arquivos.length) { console.log('Nenhum efeito corresponde ao filtro.'); process.exit(1); }
const pausa = (ms) => new Promise((r) => setTimeout(r, ms));

const perfil = mkdtempSync(join(tmpdir(), 'efeitos-'));
const chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${perfil}`, '--no-first-run', '--enable-unsafe-swiftshader', '--hide-scrollbars', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
/* Também limpa quando o teste para no meio por um erro. */
process.on('exit', () => { chrome.kill(); try { rmSync(perfil, { recursive: true, force: true }); } catch {} });
const url = await new Promise((ok, erro) => {
  chrome.on('error', erro);
  let texto = '';
  chrome.stderr.on('data', (d) => { texto += d; const m = texto.match(/ws:\/\/\S+/); if (m) ok(m[0]); });
  setTimeout(() => erro(new Error('Chrome não abriu')), 15000);
});
const ws = new WebSocket(url);
await new Promise((r) => { ws.onopen = r; });
let n = 0; const espera = new Map(), ouvintes = new Map();
ws.onmessage = ({ data }) => {
  const m = JSON.parse(data);
  if (m.id) { const p = espera.get(m.id); if (!p) return; espera.delete(m.id); m.error ? p.erro(new Error(m.error.message)) : p.ok(m.result); }
  else ouvintes.get(m.sessionId)?.(m);
};
/* Um comando sem resposta vira falha visível, em vez de travar o teste inteiro. */
const cdp = (method, params = {}, sessionId) => new Promise((ok, erro) => {
  const id = ++n;
  const prazo = setTimeout(() => { espera.delete(id); erro(new Error(`Chrome sem resposta em 30s: ${method}`)); }, 30000);
  espera.set(id, { ok: (v) => { clearTimeout(prazo); ok(v); }, erro: (e) => { clearTimeout(prazo); erro(e); } });
  ws.send(JSON.stringify({ id, method, params, sessionId }));
});

async function testar(arquivo, modo) {
  const falhas = [];
  const { browserContextId } = await cdp('Target.createBrowserContext');
  const { targetId } = await cdp('Target.createTarget', { url: 'about:blank', browserContextId });
  const { sessionId } = await cdp('Target.attachToTarget', { targetId, flatten: true });
  const c = (m, p) => cdp(m, p, sessionId);
  ouvintes.set(sessionId, ({ method, params }) => {
    if (method === 'Runtime.exceptionThrown') falhas.push('exceção: ' + (params.exceptionDetails.exception?.description || params.exceptionDetails.text).slice(0, 200));
    if (method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(params.type)) falhas.push('console: ' + params.args.map((a) => a.value).join(' ').slice(0, 200));
    if (method === 'Log.entryAdded' && params.entry.level === 'error') falhas.push('log: ' + params.entry.text.slice(0, 200));
  });
  const avaliar = async (expression) => { const r = await c('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) falhas.push('avaliação: ' + (r.exceptionDetails.exception?.description || '').slice(0, 200)); return r.result.value; };
  const foto = async () => (await c('Page.captureScreenshot', { format: 'png', optimizeForSpeed: true })).data;
  const celular = modo === 'celular' || modo === 'semjs';
  const [w, h] = celular ? [375, 720] : [1000, 720];
  try {
    await Promise.all([c('Page.enable'), c('Runtime.enable'), c('Log.enable')]);
    await c('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: celular });
    if (celular) await c('Emulation.setTouchEmulationEnabled', { enabled: true });
    await c('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: modo === 'reduzido' ? 'reduce' : 'no-preference' }] });
    /* Entradas curtas podem acabar antes da primeira foto; os eventos provam que houve movimento. */
    await c('Page.addScriptToEvaluateOnNewDocument', { source: `window.__movimentos = window.__animacoes = 0; const animar = Element.prototype.animate; Element.prototype.animate = function (...a) { window.__animacoes++; return animar.apply(this, a); }; for (const tipo of ['transitionrun', 'animationstart']) addEventListener(tipo, () => { window.__movimentos++; }, true);` });
    /* data-conteudo-vivo marca texto que muda por ser informação (um relógio), não animação. */
    if (modo === 'reduzido') await c('Page.addScriptToEvaluateOnNewDocument', { source: `addEventListener('DOMContentLoaded', () => document.querySelectorAll('[data-conteudo-vivo]').forEach((el) => { el.style.visibility = 'hidden'; }));` });
    if (modo === 'semjs') await c('Emulation.setScriptExecutionDisabled', { value: true });
    await c('Page.navigate', { url: pathToFileURL(join(RAIZ, arquivo)).href });
    if (modo === 'semjs') {
      await pausa(500);
      falhas.push(...await avaliar(`(() => {
        const folha = document.createElement('style'); folha.textContent = '*{pointer-events:auto!important}'; document.head.append(folha);
        const problemas = [], palco = document.querySelector('.demo-palco');
        const textos = document.createTreeWalker(palco, NodeFilter.SHOW_TEXT);
        while (textos.nextNode()) {
          const no = textos.currentNode, el = no.parentElement;
          if (!no.textContent.trim() || el.closest('dialog, details, [data-conteudo-vivo], [class*=leitor], button')) continue;
          const nome = no.textContent.trim().slice(0, 30);
          if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) { problemas.push('sem JavaScript some: ' + nome); continue; }
          el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
          const faixa = document.createRange(); faixa.selectNodeContents(no);
          const r = faixa.getClientRects()[0], x = r.x + r.width / 2, y = r.y + r.height / 2;
          const topo = document.elementFromPoint(x, y);
          if (x < 0 || x > ${w} || !topo || !(topo.contains(el) || el.contains(topo) || topo.matches('a, button'))) problemas.push('sem JavaScript fica coberto ou fora da tela: ' + nome);
        }
        return problemas;
      })()`) || []);
      return { arquivo, modo, falhas: [...new Set(falhas)] };
    }
    const estado = () => avaliar(`document.querySelector('.demo-palco').outerHTML + document.body.children.length + [...document.querySelectorAll('canvas')].map((t) => t.toDataURL().length).join()`);
    const quadros = [], estados = [];
    const largura = `document.documentElement.scrollWidth - ${w}`;
    for (let i = 0; i < 3; i++) { await pausa(120); quadros.push(await foto()); }
    estados.push(await estado());
    await pausa(700);
    const ficha = JSON.parse(await avaliar(`document.querySelector('#ficha').textContent`));
    const estouro = await avaliar(largura);
    if (estouro > 0) falhas.push(`rolagem lateral de ${estouro}px`);
    const botoes = `JSON.stringify([...document.querySelectorAll('.demo-palco button')].map((b) => b.checkVisibility({ visibilityProperty: true }) && !b.disabled ? b.textContent.trim() || 'sem texto' : ''))`;
    const aoAbrir = await avaliar(botoes);
    const parado1 = await foto(); await pausa(500); const parado2 = await foto();
    if (modo === 'reduzido' && parado1 !== parado2) falhas.push('ainda se move com movimento reduzido');
    quadros.push(parado1, parado2);

    const alvo = await avaliar(`(() => { const el = document.querySelector('[data-teste]') || document.querySelector('.demo-palco button:not([aria-disabled=true]), .demo-palco summary, .demo-palco a') || document.querySelector('.demo-palco').firstElementChild; el.scrollIntoView({ block: 'center', behavior: 'instant' }); const r = el.getBoundingClientRect(); return [r.x + r.width / 2, r.y + Math.min(r.height / 2, 300), r.width]; })()`);
    const mouse = (type, x, y, extra = {}) => c('Input.dispatchMouseEvent', { type, x, y, ...extra });
    await pausa(100); const aposRolar = quadros.push(await foto()) - 1;
    const [x, y] = alvo, passo = Math.min(alvo[2] * 0.3, 90);
    if (!celular) {
      for (const dx of [-passo, 0, passo]) { await mouse('mouseMoved', x + dx, y + 6); await pausa(70); quadros.push(await foto()); await pausa(70); }
      await mouse('mousePressed', x, y, { button: 'left', clickCount: 1 });
      if (/arrastar/.test(ficha.gatilho)) for (let i = 1; i <= 6; i++) { await mouse('mouseMoved', x - i * 35, y, { button: 'left', buttons: 1 }); await pausa(16); }
      await mouse('mouseReleased', x, y, { button: 'left', clickCount: 1 });
    } else {
      await c('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
      await c('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    }
    for (let i = 0; i < 4; i++) { await pausa(i ? 140 : 50); quadros.push(await foto()); }
    if (modo === 'reduzido' && await avaliar(`document.getAnimations().filter((a) => a.playState === 'running' && a.effect.getKeyframes().some((q) => ['transform', 'translate', 'height', 'flexGrow'].some((k) => k in q))).length`)) falhas.push('a interação anima com movimento reduzido');
    /* A rolagem sozinha muda a imagem, por isso cada trecho parado é comparado só consigo mesmo. */
    const moveu = new Set(quadros.slice(0, aposRolar)).size > 1 || new Set(quadros.slice(aposRolar)).size > 1 || await avaliar('window.__movimentos') > 0;
    const altura = await avaliar('document.documentElement.scrollHeight - innerHeight');
    if (altura > 40) for (const f of [0, 0.3, 0.6, 1]) { await avaliar(`scrollTo({ top: ${altura * f}, behavior: 'instant' })`); await pausa(180); quadros.push(await foto()); estados.push(await estado()); }
    if (modo === 'normal' && (ficha.gatilho === 'rolagem' ? new Set(estados).size < 3 && !await avaliar('window.__animacoes') : !moveu)) falhas.push('nenhum movimento visto');
    if (await avaliar(largura) > 0) falhas.push('rolagem lateral após interação');

    if (ficha.tecnologia !== 'CSS' && !await avaliar(`typeof window.parar === 'function' && (window.parar(), true)`)) falhas.push('falta a função de limpeza');
    if (modo === 'normal' && ficha.tecnologia !== 'CSS') {
      await mouse('mouseMoved', 2, 2); await pausa(1200);
      const a = await foto(); await pausa(400);
      if (a !== await foto()) falhas.push('continua se movendo depois de parar()');
      const antes = await estado();
      await avaliar(`document.querySelectorAll('.demo-palco button').forEach((b) => b.click()); scrollTo({ top: 200, behavior: 'instant' })`); await pausa(250);
      if (antes !== await estado()) falhas.push('ainda reage a clique ou rolagem depois de parar()');
      /* Ligar de novo precisa devolver os mesmos botões; desligar de novo não pode deixar sobras. */
      const contar = `document.querySelectorAll('.demo-palco *').length`, sobras = await avaliar(contar);
      await avaliar(`(() => { scrollTo({ top: 0, behavior: 'instant' }); const s = document.createElement('script'); s.textContent = document.querySelector('#uso').textContent; document.body.append(s); s.remove(); })()`);
      await pausa(1300);
      const aoReligar = await avaliar(botoes);
      if (aoReligar !== aoAbrir) falhas.push(`ao religar, os botões mudam: ${aoAbrir} virou ${aoReligar}`);
      await avaliar('window.parar()'); await pausa(50);
      const depois = await avaliar(contar);
      if (depois !== sobras) falhas.push(`religar e desligar deixa ${depois - sobras} elementos a mais`);
    }
    if (FOTOS) {
      const util = [quadros[0], quadros[4], quadros[6] ?? quadros[4], quadros[quadros.length - (altura > 40 ? 3 : 1)]];
      util.forEach((q, i) => writeFileSync(join(FOTOS, `${ficha.id}-${modo}-${i}.png`), Buffer.from(q, 'base64')));
    }
    if (celular) {
      await avaliar(`document.querySelector('link[href*=demo]').remove()`); await pausa(150);
      if (await avaliar(largura) > 0) falhas.push('rolagem lateral sem a folha da demonstração');
    }
  } catch (e) { falhas.push('teste: ' + e.message); }
  finally {
    ouvintes.delete(sessionId);
    await cdp('Target.disposeBrowserContext', { browserContextId }).catch(() => {});
  }
  return { arquivo, modo, falhas: [...new Set(falhas)] };
}

const fila = arquivos.flatMap((a) => ['normal', 'reduzido', 'celular', 'semjs'].map((m) => [a, m]));
const total = fila.length, resultados = [];
await Promise.all(Array.from({ length: PARALELO }, async () => { while (fila.length) {
  const item = fila.shift();
  let r = await testar(...item);
  /* Erro interno do Chrome não é defeito do efeito: repete uma vez. */
  if (r.falhas.some((f) => f === 'teste: Internal error')) r = await testar(...item);
  resultados.push(r);
} }));
const ruins = resultados.filter((r) => r.falhas.length).sort((a, b) => a.arquivo.localeCompare(b.arquivo));
for (const r of ruins) console.log(`FALHA ${r.arquivo} [${r.modo}] ${r.falhas.join(' | ')}`);
console.log(`${arquivos.length} efeitos, ${total} testes, ${ruins.length} com falha`);
ws.close(); chrome.kill();
await pausa(500); try { rmSync(perfil, { recursive: true, force: true }); } catch {}
process.exit(ruins.length ? 1 : 0);
