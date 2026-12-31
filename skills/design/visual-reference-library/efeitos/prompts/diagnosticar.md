# Descobrir por que um efeito falha

```text
Sintoma: [EX.: a lista pisca ao filtrar no celular]
Onde: [PÁGINA, APARELHO E NAVEGADOR]
Efeito de origem: [FAMÍLIA/ID, OU "não sei"]

1. Repita o sintoma e registre os passos. Se não conseguir, diga e pare.
2. Abra o arquivo original, .dev-team-agents/skills/design/visual-reference-library/efeitos/[FAMÍLIA/ID].html,
   no mesmo tamanho de tela.
   - Falha também? O problema está no efeito.
   - Funciona? Compare o que mudou na cópia: CSS global, tamanho do elemento pai,
     framework que redesenha o trecho, função chamada duas vezes, limpeza esquecida.
3. Escreva a causa provável e um teste que a derrubaria. Faça o teste.
4. Só com a causa confirmada, aplique a menor correção.
5. Repita os passos do item 1 e as visitas com teclado e movimento reduzido.

Não esconda o sintoma com atraso, z-index alto ou !important sem explicar a causa.
Se o defeito for do acervo, não edite o que está instalado: corrija no projeto e relate o
defeito, com os passos, a quem mantém o dev-team-agents.
```
