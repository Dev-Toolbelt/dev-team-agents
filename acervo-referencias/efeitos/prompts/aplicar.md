# Aplicar um efeito no projeto

Serve para qualquer efeito. O campo `prompt` do catálogo traz este pedido já preenchido.

```text
Efeito: acervo-referencias/efeitos/[FAMÍLIA/ID].html
Destino: [ARQUIVO E SEÇÃO]
Conteúdo real: [TEXTOS, IMAGENS E NÚMEROS, OU ONDE ESTÃO]

Antes de editar:
- leia a ficha do efeito e as regras de código do projeto;
- veja se o projeto já tem algo com a mesma função; se tiver, amplie em vez de duplicar.

Ao editar:
- leve #efeito-css, o trecho efeito:html e #efeito-js. #uso mostra a chamada. A folha
  _demo/demo.css fica de fora;
- as funções entre "@auxiliar" e "@fim" vão para um módulo único do projeto;
- ligue as cores aos tokens existentes e os nomes ao padrão do código;
- guarde a função devolvida e chame-a quando o trecho sair da página. Em página estática,
  que nunca remove o trecho, isso é dispensável;
- ajuste o nível dos títulos (h2, h3) à página e confira se as margens do efeito não
  desalinham a seção;
- um texto que manda arrastar ou clicar só aparece quando o JavaScript estiver ativo;
- troque todo dado de exemplo pelo conteúdo real. Faltou algum? Escreva [FALTA: o quê].

Depois, no navegador, verifique:
- o critério "aceite" da ficha;
- 375 e 1920 px de largura, só teclado e movimento reduzido;
- em formulários, os formatos que as pessoas usam de verdade, como "(15) 9 9999-0000";
- console sem erros.

Responda com os arquivos alterados, o que você viu em cada verificação e o que não
conseguiu verificar.
```
