// Lê a ficha de cada efeito, gera catalogo.json e as tabelas do README dos efeitos.
// Uso: node gerar-catalogo.mjs [--conferir]   (--conferir não grava, só aponta problemas)
import { readFileSync, readdirSync, writeFileSync, existsSync } from 'node:fs';
import { basename, dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const AQUI = dirname(fileURLToPath(import.meta.url));
const RAIZ = join(AQUI, '..', '..', 'skills', 'design', 'visual-reference-library', 'efeitos');
/* Caminho da skill num projeto vinculado, usado nos pedidos prontos. */
const INSTALADO = '.dev-team-agents/skills/design/visual-reference-library/efeitos';
const FAMILIAS = {
  chegada: 'Apresentar algo pela primeira vez',
  gesto: 'Responder ao ponteiro, ao toque ou ao teclado',
  percurso: 'Contar uma história com a rolagem',
  prova: 'Mostrar números, comparações e resultados',
  palavra: 'Dar destaque a um texto',
  espera: 'Informar espera, andamento e conclusão',
  arrumacao: 'Organizar, escolher e abrir conteúdo',
  ambiente: 'Criar clima atrás do conteúdo',
};
const CAMPOS = ['id', 'nome', 'familia', 'segmentos', 'tecnologia', 'gatilho', 'resumo', 'objetivo', 'quando_usar', 'quando_evitar', 'parametros', 'acessibilidade', 'custo', 'custo_motivo', 'compatibilidade', 'aceite'];
const GATILHOS = ['entrada', 'ponteiro', 'toque', 'arrastar', 'rolagem', 'contínuo', 'controle'];
const problemas = [];
const ler = (c) => readFileSync(c, 'utf8').replaceAll('\r\n', '\n');
const vazio = (v) => v === undefined || (typeof v === 'object' ? Object.keys(v).length === 0 : String(v).trim() === '');

const pastas = readdirSync(RAIZ, { withFileTypes: true }).filter((d) => d.isDirectory() && !d.name.startsWith('_') && d.name !== 'prompts').map((d) => d.name);
for (const p of pastas) if (!FAMILIAS[p]) problemas.push(`${p}: pasta fora das famílias`);
const efeitos = Object.keys(FAMILIAS).flatMap((familia) => readdirSync(join(RAIZ, familia)).filter((f) => f.endsWith('.html')).sort().map((f) => {
  const arquivo = `${familia}/${f}`, html = ler(join(RAIZ, arquivo));
  const erro = (t) => problemas.push(`${arquivo}: ${t}`);
  const bloco = html.match(/id="ficha">([\s\S]*?)<\/script>/);
  if (!bloco) throw new Error(`${arquivo}: falta o bloco #ficha`);
  let ficha;
  try { ficha = JSON.parse(bloco[1]); } catch (e) { throw new Error(`${arquivo}: ficha inválida: ${e.message}`); }
  for (const c of CAMPOS) if (vazio(ficha[c])) erro(`falta ${c}`);
  for (const c of Object.keys(ficha)) if (!CAMPOS.includes(c)) erro(`campo desconhecido ${c}`);
  if (`${ficha.id}.html` !== f || ficha.familia !== familia) erro('id ou familia não combina com o caminho');
  if (!['CSS', 'CSS + JavaScript', 'JavaScript'].includes(ficha.tecnologia)) erro('tecnologia inválida');
  if (!['baixo', 'médio', 'alto'].includes(ficha.custo)) erro('custo inválido');
  for (const g of ficha.gatilho.split(', ')) if (!GATILHOS.includes(g)) erro(`gatilho inválido ${g}`);
  if (!html.includes(`<title>${ficha.nome}</title>`) || !html.includes(`<h1>${ficha.nome}</h1>`)) erro('título diferente da ficha');
  if (/\.innerHTML|insertAdjacentHTML|\beval\(|<script[^>]+src=|https?:\/\/(?!www\.w3\.org)/.test(html)) erro('usa innerHTML, eval ou endereço externo');
  /* Parâmetro documentado precisa existir no código que será copiado. */
  const codigo = html.slice(html.indexOf('id="efeito-css"'));
  for (const p of Object.keys(ficha.parametros)) if (!new RegExp(`(?<![\\w-])${p}(?![\\w-])`).test(codigo) && !codigo.includes(`dataset.${p.replace('data-', '')}`)) erro(`parâmetro ${p} não existe no código`);
  const prompt = `Aplique o efeito "${ficha.nome}" (${INSTALADO}/${arquivo}) em [ARQUIVO E SEÇÃO], com o conteúdo real de [ONDE ESTÁ]. Siga ${INSTALADO}/prompts/aplicar.md. Ajustes disponíveis: ${Object.entries(ficha.parametros).map(([k, v]) => `${k} (${v})`).join('; ')}. Pronto quando: ${ficha.aceite}`;
  return { ...ficha, arquivo, prompt };
}));
if (new Set(efeitos.map((e) => e.id)).size !== efeitos.length) problemas.push('há ids repetidos');
if (new Set(efeitos.map((e) => e.nome)).size !== efeitos.length) problemas.push('há nomes repetidos');

const tabelas = Object.entries(FAMILIAS).map(([f, titulo]) => [`### ${titulo} (\`${f}/\`)`, '', '| Efeito | O que faz | Aciona | Custo | Evite |', '|---|---|---|---|---|',
  ...efeitos.filter((e) => e.familia === f).map((e) => `| [${e.nome}](${e.arquivo}) | ${e.resumo} | ${e.gatilho} | ${e.custo} | ${e.quando_evitar} |`)].join('\n')).join('\n\n');
/* Chaves relativas a RAIZ; o catálogo fica ao lado desta ferramenta. */
const CATALOGO = relative(RAIZ, join(AQUI, 'catalogo.json'));
const saidas = { [CATALOGO]: `${JSON.stringify({ versao: 2, total: efeitos.length, familias: FAMILIAS, efeitos }, null, 2)}\n` };
const guia = ler(join(RAIZ, 'README.md')), marcas = /(<!-- tabelas -->)[\s\S]*?(<!-- \/tabelas -->)/;
if (!marcas.test(guia)) problemas.push('README.md: faltam as marcas das tabelas');
saidas['README.md'] = guia.replace(marcas, (_, a, b) => `${a}\n${tabelas}\n${b}`);

/* Links relativos e efeitos citados nos guias precisam existir. */
for (const g of ['README.md', ...readdirSync(join(RAIZ, 'prompts')).map((f) => `prompts/${f}`)]) {
  const texto = saidas[g] ?? ler(join(RAIZ, g));
  for (const [, alvo] of texto.matchAll(/\]\((?!https?:|#)([^)#]+)/g)) if (!existsSync(join(RAIZ, dirname(g), alvo))) problemas.push(`${g}: link quebrado ${alvo}`);
}

const conferir = process.argv.includes('--conferir');
for (const [nome, texto] of Object.entries(saidas)) {
  const caminho = join(RAIZ, nome);
  if ((existsSync(caminho) ? ler(caminho) : '') === texto) continue;
  if (conferir) problemas.push(`${basename(nome)}: desatualizado, rode gerar-catalogo.mjs`);
  else writeFileSync(caminho, texto);
}
problemas.forEach((p) => console.log(p));
console.log(`${efeitos.length} efeitos, ${problemas.length} problemas`);
process.exit(problemas.length ? 1 : 0);
