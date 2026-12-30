# Manutenção do acervo de efeitos

Ferramentas e materiais de quem mantém a skill [visual-reference-library](../../skills/design/visual-reference-library/README.md). Nada desta pasta é instalado nos projetos.

| Item | O que é |
|---|---|
| `auxiliares.js` | Fonte das funções comuns repetidas em cada efeito, entre `@auxiliar` e `@fim` |
| `embutir.mjs` | Leva `auxiliares.js` para dentro dos efeitos |
| `gerar-catalogo.mjs` | Refaz `catalogo.json` e as tabelas do [README dos efeitos](../../skills/design/visual-reference-library/efeitos/README.md) |
| `testar.mjs` | Testa as demonstrações no Chrome |
| `catalogo.json` | Catálogo gerado; não edite à mão |
| [`criar-efeito.md`](criar-efeito.md) | Pedido para criar um efeito novo |
| [`paginas/`](paginas/moveis-planejados/index.html) | Página de demonstração com empresa fictícia, que junta cinco efeitos |

## Comandos

```bash
node helpers/efeitos/testar.mjs                  # todos, em 4 modos; precisa do Chrome e do Node 22+
node helpers/efeitos/testar.mjs --parte 1/3      # divide para rodar em partes
node helpers/efeitos/testar.mjs trena agenda     # só alguns
node helpers/efeitos/testar.mjs --paralelo 1     # um por vez, em máquina carregada
node helpers/efeitos/embutir.mjs                 # leva auxiliares.js para dentro dos efeitos
node helpers/efeitos/embutir.mjs --conferir
node helpers/efeitos/gerar-catalogo.mjs          # refaz catalogo.json e as tabelas
node helpers/efeitos/gerar-catalogo.mjs --conferir
```

A página em `paginas/moveis-planejados/` traz cópias de alguns efeitos em `pagina.js`. Estas ferramentas não conferem essas cópias: ao corrigir um efeito, corrija também lá.

O teste abre cada efeito no Chrome em modo normal, com movimento reduzido, em celular com toque e sem JavaScript. Confere erros no console, rolagem lateral, se há movimento quando deve, se não há quando não deve, se a limpeza desliga tudo e se o texto aparece sem JavaScript. Um comando do Chrome sem resposta em 30 s vira falha; se acontecer, rode com `--paralelo 1` ou em partes. **Não cobre** Firefox, Safari, aparelhos reais nem leitor de tela.

## Referências por segmento

- `<NN-segmento>/miniaturas/`: imagens locais, fora do Git e do pacote. Em outro computador, elas não aparecem.
- `_coleta/`: dados brutos da coleta, locais e fora do Git.
