// Copia as funções de auxiliares.js para dentro dos efeitos, entre "@auxiliar nome" e "@fim".
// Uso: node embutir.mjs [--conferir]
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const AQUI = dirname(fileURLToPath(import.meta.url));
/* Os efeitos são distribuídos na skill; as ferramentas ficam fora do pacote. */
const RAIZ = join(AQUI, '..', '..', 'skills', 'design', 'visual-reference-library', 'efeitos');
const ler = (c) => readFileSync(c, 'utf8').replaceAll('\r\n', '\n');
const bloco = /\/\* @auxiliar (\w+) \*\/\n([\s\S]*?)\/\* @fim \*\//g;
const fonte = new Map([...ler(join(AQUI, 'auxiliares.js')).matchAll(bloco)].map((m) => [m[1], m[0]]));
let mudou = 0, erros = 0;
for (const pasta of readdirSync(RAIZ, { withFileTypes: true })) {
  if (!pasta.isDirectory() || pasta.name.startsWith('_') || pasta.name === 'prompts') continue;
  for (const f of readdirSync(join(RAIZ, pasta.name)).filter((n) => n.endsWith('.html'))) {
    const caminho = join(RAIZ, pasta.name, f), antes = ler(caminho);
    const depois = antes.replace(bloco, (tudo, nome) => {
      if (fonte.has(nome)) return fonte.get(nome);
      erros++; console.log(`${f}: auxiliar desconhecida ${nome}`); return tudo;
    });
    if (antes === depois) continue;
    mudou++;
    if (process.argv.includes('--conferir')) console.log(`${f}: função auxiliar diferente de auxiliares.js`);
    else writeFileSync(caminho, depois);
  }
}
console.log(`${mudou} arquivos ${process.argv.includes('--conferir') ? 'diferentes' : 'atualizados'}, ${erros} erros`);
process.exit(erros || (mudou && process.argv.includes('--conferir')) ? 1 : 0);
