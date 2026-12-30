# Acervo de efeitos para sites

60 efeitos próprios para agentes usarem ao programar sites de negócios locais e de serviços. Cada um parte de um objeto do dia a dia de um segmento, como a trena da reforma, a pasta do escritório ou a planta do arquiteto. Sem bibliotecas. Cada arquivo abre sozinho no navegador e traz ficha, código e demonstração.

## Para o agente: como usar

1. **Comece pela dúvida do visitante**, não pelo efeito. Se o movimento não responde a nada, deixe parado.
2. **Procure** na tabela abaixo ou em `catalogo.json`, pelos campos `objetivo` e `segmentos`.
3. **Leia a ficha** no topo do arquivo, principalmente `quando_evitar` e `aceite`.
4. **Leve só o efeito**: `#efeito-css`, o trecho entre `<!-- efeito:html -->` e `<!-- /efeito:html -->`, e `#efeito-js`. O bloco `#uso` mostra a chamada. `_demo/demo.css` é moldura; não copie.
5. **Troque o cenário.** Desenhos, textos e números são de exemplo. Veja [adaptar-ao-segmento.md](prompts/adaptar-ao-segmento.md).
6. **Confira** no navegador: `aceite`, 375 px, teclado e movimento reduzido.

As regras do projeto valem mais que as deste acervo. Limite por página: um efeito de custo alto e um contínuo.

Veja cinco efeitos trabalhando juntos na [página de móveis planejados](../paginas/moveis-planejados/index.html), uma demonstração com empresa fictícia.

## Que efeito responde a qual dúvida

| O visitante pergunta... | Comece por | Outra opção |
|---|---|---|
| Como é o trabalho de vocês? | [obra](percurso/obra.html) | [corredor](percurso/corredor.html) |
| Que diferença vai fazer? | [antes-depois](prova/antes-depois.html) | [conta-de-luz](prova/conta-de-luz.html) |
| Posso confiar? | [estrelas](prova/estrelas.html) | [trena](prova/trena.html) para um número forte |
| Como funciona o processo? | [prumo](percurso/prumo.html) | [fichario](percurso/fichario.html) |
| Estão abertos agora? | [plantao](espera/plantao.html) | |
| Quando posso ir? | [agenda](arrumacao/agenda.html) | [ficha-em-etapas](arrumacao/ficha-em-etapas.html) |
| Quanto custa? | [planos](arrumacao/planos.html) | |
| Tem do jeito que eu quero? | [acabamento](arrumacao/acabamento.html) | [amostras](arrumacao/amostras.html) |
| Qual destes serve para mim? | [fila](arrumacao/fila.html) para ordenar | [vitrine](arrumacao/vitrine.html) para filtrar |
| O que há por dentro? | [raio-x](gesto/raio-x.html) | [maquete](gesto/maquete.html) |
| E se eu tiver uma dúvida? | [pasta-de-duvidas](arrumacao/pasta-de-duvidas.html) | |
| Meu envio deu certo? | [confirma](espera/confirma.html) | [carimbo](chegada/carimbo.html) |
| Está carregando? | [molde](espera/molde.html) | [azulejos](espera/azulejos.html) |
| Em que pé está o meu serviço? | [oficina](espera/oficina.html) | |

## Regras de todo efeito

- **Parado também informa.** Com `prefers-reduced-motion`, o resultado final aparece pronto.
- **Conteúdo antes do efeito.** Sem JavaScript, os textos continuam visíveis. O que só o JavaScript faz funcionar fica escondido até ele rodar.
- **Mouse é opcional.** O que importa funciona com toque e teclado.
- **Quem se move sem parar pode ser pausado.** Efeitos contínuos têm botão e descansam fora da tela.
- **Uma leitura só.** Leitores de tela recebem o texto inteiro uma vez; desenhos decorativos ficam ocultos.
- **Limpeza.** Toda função devolve outra que desfaz tudo. Chame-a ao remover o trecho e antes de iniciar de novo.
- **Texto seguro.** Nada entra por `innerHTML`.

```js
// React; em outros frameworks, use o momento de desmontar.
useEffect(() => abrirPersiana(ref.current), []);
```

Vários efeitos criam elementos dentro do alvo. Em React ou Vue, aplique-os a um nó cujo conteúdo o framework não atualiza.

## Funções comuns

Ficam em `_ferramentas/auxiliares.js` e são repetidas em cada arquivo, entre `@auxiliar` e `@fim`, para ele funcionar sozinho. No projeto, mantenha uma cópia só.

| Função | Para que serve |
|---|---|
| `observarEntrada(alvos, aoEntrar)` | Esconde e solta quando o elemento entra na tela |
| `criarCiclo(alvo, quadro, botao)` | Laço que para fora da tela e no botão de pausa |
| `prepararTela(canvas, aoMudar)` | Canvas nítido que acompanha o tamanho |
| `progressoDaRolagem(trilho, aoMudar)` | Progresso de 0 a 1 de uma seção |

## O que significa cada custo

- **Baixo:** transform, opacidade ou mudança pequena.
- **Médio:** repinta uma área ou desenha em canvas. Até dois por tela.
- **Alto:** muito desenho por quadro. Um por página, testado em celular simples.

A classificação vem da técnica usada, não de medição em aparelhos.

## Os efeitos

<!-- tabelas -->
### Apresentar algo pela primeira vez (`chegada/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Carimbo](chegada/carimbo.html) | O selo chega de cima, torto, bate no documento e o papel acusa o impacto. | entrada, toque | baixo | Em erros, pendências ou várias vezes na mesma tela. |
| [Escada de entrada](chegada/escada.html) | Os itens chegam em degraus, cada um mais à direita e abaixo, e depois se alinham. | entrada | baixo | Em resultados de busca longos ou em listas que mudam a cada filtro. |
| [Folha que desdobra](chegada/folha-dobrada.html) | O documento abre em três dobras seguidas, com sombra em cada vinco. | entrada | médio | Em textos longos ou quando a pessoa volta à página várias vezes ao dia. |
| [Gaveta](chegada/gaveta.html) | Um painel sai de dentro do móvel com o conteúdo, e o puxador vem junto. | entrada, toque | baixo | Para esconder preço ou contato: isso deve ficar sempre à vista. |
| [Neblina que baixa](chegada/neblina.html) | Um véu de neblina desce e descobre o texto de cima para baixo. | entrada | baixo | Em telas de uso diário ou quando a pessoa procura um telefone com pressa. |
| [Persiana](chegada/persiana.html) | Lâminas giram e deixam ver o ambiente, como quem abre a janela da sala. | entrada | baixo | Em fotos pequenas ou em sequência: as lâminas viram ruído. |
| [Planta que se monta](chegada/planta-baixa.html) | As paredes se traçam, as portas giram e os cômodos ganham nome e área. | entrada | baixo | Com plantas técnicas cheias de cotas: ofereça o arquivo completo. |

### Responder ao ponteiro, ao toque ou ao teclado (`gesto/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Folhas sob o cartão](gesto/folhas-sob.html) | Ao passar ou focar, folhas de caderno se abrem em leque atrás do cartão. | ponteiro, toque | baixo | Em grades apertadas, onde as folhas cobririam o vizinho. |
| [Maquete em camadas](gesto/maquete.html) | O prédio é montado em quatro planos que giram de leve com o ponteiro. | ponteiro, toque | médio | Com uma foto única: sem planos separados o giro só entorta a imagem. |
| [Pegadas no toque](gesto/pegadas.html) | Ao clicar, patinhas saem do ponto tocado e caminham até a borda do botão. | toque | baixo | Em avisos de emergência ou em botões usados muitas vezes seguidas. |
| [Raio X sob o cursor](gesto/raio-x.html) | Uma lente redonda passa sobre o desenho e revela o que há por dentro. | ponteiro, arrastar, toque | baixo | Quando a pessoa precisa comparar as duas imagens inteiras lado a lado. |
| [Régua sob o link](gesto/regua.html) | Uma régua com marcas de medida se estende sob o link, na direção da leitura. | ponteiro, toque | baixo | Em textos miúdos ou menus muito apertados, sem altura para as marcas. |
| [Tecla que afunda](gesto/tecla.html) | Um botão com espessura afunda ao apertar e volta com o pulo de uma mola. | toque | baixo | Em barras de ferramentas cheias ou links de texto. |
| [Verniz](gesto/verniz.html) | Um reflexo corre pela pintura e segue o ponteiro, como a luz da oficina na lataria. | ponteiro, toque | baixo | Em todos os botões ou sobre fotos que já têm reflexos. |

### Contar uma história com a rolagem (`percurso/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Corredor de ambientes](percurso/corredor.html) | A rolagem leva o visitante de um ambiente a outro, passando pelos batentes das portas. | rolagem | baixo | Quando o visitante precisa comparar os ambientes lado a lado. |
| [Do amanhecer à noite](percurso/dia-inteiro.html) | O sol cruza o céu sobre uma casa com painéis, e o mostrador conta quanta energia sai de cada hora. | rolagem | médio | Quando já existe outra seção longa presa à rolagem na mesma página. |
| [Elevador](percurso/elevador.html) | Uma cabine desce pelo painel lateral enquanto a página rola, e os botões levam a cada andar. | rolagem | baixo | Em páginas curtas ou quando o menu principal já fica fixo na lateral. |
| [Fichário](percurso/fichario.html) | Pastas sobem e cobrem as anteriores, mas as abas ficam à vista e levam de volta a cada assunto. | rolagem | baixo | Em textos longos: cada pasta precisa caber na altura da tela. |
| [Marca-texto](percurso/marca-texto.html) | Os trechos que importam ganham risco de marca-texto na ordem em que a leitura passa por eles. | rolagem | baixo | Em textos curtos ou com muitos destaques: marcar tudo é não marcar nada. |
| [Obra em andamento](percurso/obra.html) | A rolagem ergue um prédio inteiro, da fundação ao telhado, com a etapa atual marcada ao lado. | rolagem | médio | Quando o visitante precisa chegar rápido ao preço ou ao contato. |
| [Fio de prumo](percurso/prumo.html) | Um peso desce pela linha do tempo, balança com a rolagem e acende cada etapa por onde passa. | rolagem | baixo | Quando as etapas não têm ordem ou cabem todas em uma tela. |

### Mostrar números, comparações e resultados (`prova/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Antes e depois com alça](prova/antes-depois.html) | Uma alça divide a cena entre antes e depois. Ela responde a arrasto, toque e setas do teclado. | entrada, arrastar | baixo | Quando as fotos têm ângulos diferentes: a comparação perde o sentido. |
| [Colunas de blocos](prova/blocos.html) | Uma tabela simples vira um gráfico em que os blocos caem e assentam até formar cada coluna. | entrada | baixo | Com muitos períodos ou valores muito distantes entre si. |
| [Conta de luz que encolhe](prova/conta-de-luz.html) | A pessoa escolhe quantos painéis quer e vê a conta em papel encolher, mês a mês. | controle, arrastar | baixo | Se as premissas não puderem ficar visíveis: a estimativa pareceria promessa. |
| [Curva de evolução](prova/curva.html) | Um marcador percorre a linha de evolução e conta o que mudou em cada semana. | entrada, controle | baixo | Para prometer resultado de saúde: use dados reais e autorizados. |
| [Estrelas que se completam](prova/estrelas.html) | A nota média pinta as estrelas até a fração exata, e a quantidade de cada nota aparece ao lado. | entrada | baixo | Com poucas avaliações: três notas não formam uma média confiável. |
| [Placar de palhetas](prova/palhetas.html) | Os dígitos viram como as placas de uma estação antiga, passando pelos números do caminho. | entrada, controle | baixo | Para números que mudam a cada segundo ou para vários totais ao mesmo tempo. |
| [Termostato](prova/termostato.html) | O ponteiro gira até a temperatura e mostra em que faixa ela está: frio, agradável ou quente. | entrada, controle | baixo | Para comparar vários valores: use barras. |
| [Trena](prova/trena.html) | A fita métrica sai da caixa até a medida certa, e o número cresce junto com ela. | entrada | baixo | Com porcentagens ou unidades diferentes: o comprimento da fita enganaria. |

### Dar destaque a um texto (`palavra/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Ditado](palavra/ditado.html) | A frase surge no ritmo de quem fala, com barrinhas de voz que se aquietam no fim. | entrada | baixo | Em textos longos ou informações urgentes: ninguém quer esperar para ler. |
| [Letreiro de convênios](palavra/letreiro.html) | Os convênios atendidos passam numa faixa sem emenda, que para quando alguém quer ler. | contínuo, ponteiro | baixo | Quando a pessoa precisa procurar um nome específico: use uma lista com busca. |
| [Linha por linha](palavra/linhas.html) | Um fio se estende e cada linha do título desce de baixo dele, na ordem da leitura. | entrada | baixo | Em títulos de uma linha ou com links dentro: o efeito trabalha só com texto simples. |
| [Placa que vira](palavra/placa-que-vira.html) | A plaquinha pendurada no toldo gira e mostra o que a loja tem, um item por vez. | entrada | baixo | Quando cada opção é decisiva para a compra: mostre todas numa lista. |
| [Rasura que corrige](palavra/rasura.html) | O lápis risca a palavra errada e escreve a certa logo acima, como numa correção de caderno. | entrada | baixo | Para mostrar mudança de preço ou de contrato: ali a rasura parece descuido. |
| [Tipos móveis](palavra/tipos-moveis.html) | Cada letra é um bloco de madeira que sobe ou desce até alinhar na régua do tipógrafo. | entrada | baixo | Em frases longas ou textos que mudam: os blocos ficam pequenos demais. |

### Informar espera, andamento e conclusão (`espera/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Azulejos](espera/azulejos.html) | Nove azulejos giram, trocam de cor e se assentam em ordem enquanto o cálculo não chega. | contínuo | baixo | Em esperas longas ou com etapas conhecidas: mostre o progresso real. |
| [Botão que confirma](espera/confirma.html) | O próprio botão conta o que aconteceu: enviando, enviado com um visto desenhado, ou tente de novo. | toque | baixo | Quando a próxima tela já confirma o pedido: duas confirmações confundem. |
| [Folhinha do evento](espera/folhinha.html) | A contagem até a festa vive num calendário de parede, e cada folha vencida se destaca e cai. | contínuo | baixo | Para pressionar a compra com prazo falso ou que recomeça. |
| [Molde do conteúdo](espera/molde.html) | O molde cinza tem a forma exata do conteúdo e se transforma nele quando os dados chegam. | entrada, toque | baixo | Quando a resposta chega em menos de 300ms: o molde só piscaria. |
| [Acompanhar o serviço](espera/oficina.html) | O carro anda pela oficina e para na estação em que o serviço está agora. | toque | baixo | Quando as etapas mudam de ordem ou voltam com frequência: use um histórico com datas. |
| [Luz de plantão](espera/plantao.html) | A luz da placa acende quando a casa está aberta e o texto diz até que horas. | entrada, controle | baixo | Se há muitas exceções: feriados não entram no cálculo e precisam de aviso à parte. |
| [Serpentinas](espera/serpentinas.html) | Ao confirmar, fitas em espiral se desenrolam do alto do convite e somem em poucos segundos. | toque | médio | Em erros, cobranças, saúde ou ações repetidas o dia todo. |

### Organizar, escolher e abrir conteúdo (`arrumacao/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Trocar o acabamento](arrumacao/acabamento.html) | A amostra escolhida se espalha pelo móvel a partir do lado em que ela está. | controle | baixo | Quando a diferença entre os tons é sutil demais para a tela: envie amostras reais. |
| [Agenda que se preenche](arrumacao/agenda.html) | Os horários ocupados são riscados um a um e o escolhido se enche de tinta. | entrada, toque | baixo | Em agendas de mês inteiro ou com muitos profissionais: prefira escolher o dia antes. |
| [Mesa de amostras](arrumacao/amostras.html) | Uma fila de materiais que se empurra com a mão e desliza com impulso, como peças sobre a mesa. | arrastar, toque | baixo | Quando é preciso comparar todas ao mesmo tempo: use uma grade. |
| [Ficha em etapas](arrumacao/ficha-em-etapas.html) | O formulário vira três folhas que passam para a frente ou para trás conforme a pessoa avança. | toque, controle | baixo | Com menos de 5 campos: uma folha só é mais rápida. |
| [Fila que se arruma](arrumacao/fila.html) | Ao mudar a ordem, cada imóvel desliza da posição antiga para a nova. | controle | baixo | Em listas longas ou paginadas: os itens cruzam a tela e ninguém acompanha. |
| [Pasta de dúvidas](arrumacao/pasta-de-duvidas.html) | Perguntas guardadas como fichas numa pasta: tocar em uma puxa a ficha e mostra a resposta. | toque | baixo | Quando todos precisam ler tudo, como em regras de contrato: deixe o texto aberto. |
| [Planos que se ajustam](arrumacao/planos.html) | Trocar entre mensal e anual gira só os números que mudam e mostra quanto se economiza. | controle | baixo | Quando os planos anual e mensal têm serviços diferentes: mostre os dois. |
| [Portas de correr](arrumacao/portas.html) | Escolher um ambiente corre as outras portas no trilho e deixa só ele à mostra. | toque | baixo | Com mais de 5 painéis ou textos longos: as faixas ficam estreitas e o painel, alto demais. |
| [Quarto ampliado](arrumacao/quarto.html) | O cartão do quarto cresce até virar a ficha completa e volta ao mesmo lugar ao fechar. | toque | baixo | Quando o detalhe precisa de endereço próprio para ser compartilhado: use uma página. |
| [Vitrine que se recompõe](arrumacao/vitrine.html) | O filtro encolhe o que sai e leva o que fica para o novo lugar da vitrine. | controle | baixo | Quando o filtro recarrega dados do servidor com demora: o movimento chega atrasado. |

### Criar clima atrás do conteúdo (`ambiente/`)

| Efeito | O que faz | Aciona | Custo | Evite |
|---|---|---|---|---|
| [Corrente de ar](ambiente/corrente-de-ar.html) | Filetes de ar saem do aparelho, contornam a luminária e desviam do ponteiro. | contínuo, ponteiro | baixo | Para prometer alcance ou economia: o desenho não é uma simulação técnica. |
| [Curvas de nível](ambiente/curvas-de-nivel.html) | As linhas de altitude de um terreno mudam devagar, com as cotas escritas sobre elas. | contínuo | médio | Junto de um mapa verdadeiro: a pessoa pode confundir o desenho com dado real. |
| [Luz da tarde](ambiente/luz-da-tarde.html) | O sol da janela atravessa as folhas e passeia devagar pela parede atrás do texto. | contínuo | médio | Atrás de textos longos, tabelas ou formulários: a luz disputa a atenção. |
| [Veios de mármore](ambiente/marmore.html) | Uma pedra verde com veios claros que se deformam tão devagar que mal se percebe. | contínuo | alto | Em listas ou miniaturas: cada tela gráfica tem custo e os navegadores limitam a quantidade. |
| [Respiração guiada](ambiente/respiracao.html) | Uma flor de papel abre, espera e fecha para acompanhar três respirações calmas. | toque | baixo | Como tratamento ou promessa de resultado: é só um exercício simples. |
| [Rede de sensores](ambiente/sensores.html) | Numa planta da casa, sinais correm pelos cabos até a central e os sensores próximos acendem. | contínuo, ponteiro | baixo | Como mapa real de um cliente: é uma ilustração e não deve expor plantas verdadeiras. |
| [Trigal](ambiente/trigal.html) | Hastes de trigo ondulam com o vento e abrem caminho para o ponteiro. | contínuo, ponteiro | médio | Em páginas com outros fundos animados ou texto por cima das espigas. |
| [Gotas no vidro](ambiente/vidro.html) | Gotas crescem, se juntam e escorrem, abrindo caminhos limpos no vidro embaçado. | contínuo | alto | Com textos direto sobre o vidro ou em páginas já pesadas. |
<!-- /tabelas -->

## Prompts

[prompts/](prompts/README.md) tem pedidos prontos para planejar, aplicar, adaptar, criar, revisar e diagnosticar.

## Manutenção

```bash
node _ferramentas/testar.mjs                  # todos, em 4 modos; precisa do Chrome e do Node 22+
node _ferramentas/testar.mjs --parte 1/3      # divide para rodar em partes
node _ferramentas/testar.mjs trena agenda     # só alguns
node _ferramentas/embutir.mjs                 # leva auxiliares.js para dentro dos efeitos
node _ferramentas/gerar-catalogo.mjs          # refaz catalogo.json e as tabelas acima
node _ferramentas/gerar-catalogo.mjs --conferir
```

A página em `paginas/moveis-planejados/` traz cópias de alguns efeitos em `pagina.js`. Estas ferramentas não conferem essas cópias: ao corrigir um efeito, corrija também lá.

O teste abre cada efeito no Chrome em modo normal, com movimento reduzido, em celular com toque e sem JavaScript. Confere erros no console, rolagem lateral, se há movimento quando deve, se não há quando não deve, se a limpeza desliga tudo e se o texto aparece sem JavaScript. **Não cobre** Firefox, Safari, aparelhos reais nem leitor de tela.

Para criar um efeito, siga [criar-efeito.md](prompts/criar-efeito.md).
