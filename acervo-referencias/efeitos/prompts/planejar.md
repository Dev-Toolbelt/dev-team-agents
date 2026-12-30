# Planejar o movimento de uma página

Use antes de programar. O resultado também diz o que deve ficar parado.

```text
Página: [ARQUIVO OU ENDEREÇO LOCAL]
Negócio: [SEGMENTO E CIDADE]
O visitante chega querendo: [EX.: saber se atende o convênio dele]
O negócio quer que ele: [EX.: marque uma avaliação]

Abra a página e leia acervo-referencias/efeitos/catalogo.json.

1. Percorra a página como esse visitante. Anote onde surge dúvida, espera, comparação
   ou escolha. Movimento só entra nesses pontos.
2. Para cada ponto, procure no catálogo pelo campo "objetivo" e descarte o que cair em
   "quando_evitar".
3. Monte a tabela: trecho | dúvida do visitante | efeito | o que ele responde | custo |
   como fica parado.
4. Liste os trechos que devem ficar sem movimento e o motivo.
5. Some os custos: no máximo um efeito alto e um contínuo na página inteira. Se passar,
   corte o que menos ajuda na ação que o negócio quer.

Se um ponto não tiver efeito adequado, escreva "nenhum" em vez de forçar.
Pare na tabela. Não altere arquivos.
```

**Como saber se ficou bom:** cada linha responde a uma dúvida real. "Deixar mais moderno" não é resposta.
