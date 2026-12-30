/* Efeitos do acervo reunidos: uma cópia só das funções comuns. Script clássico para abrir também sem servidor. */
(() => {
/* Marca os alvos com data-espera e solta cada um quando um quarto dele, ou da tela, aparece.
   Sem JavaScript ou com movimento reduzido, o conteúdo nunca fica escondido. */
function observarEntrada(alvos, aoEntrar) {
  const lista = [...alvos];
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
    lista.forEach((el) => aoEntrar?.(el));
    return () => {};
  }
  const observador = new IntersectionObserver((itens) => {
    for (const item of itens) {
      if (item.intersectionRatio < 0.25 && item.intersectionRect.height < innerHeight * 0.25) continue;
      observador.unobserve(item.target);
      item.target.removeAttribute('data-espera');
      aoEntrar?.(item.target);
    }
  }, { threshold: [0, 0.1, 0.25, 0.5] });
  lista.forEach((el) => el.setAttribute('data-espera', ''));
  lista.forEach((el) => { void el.offsetWidth; observador.observe(el); });
  return () => {
    observador.disconnect();
    /* Quem ainda esperava vai direto ao estado final, sem transição. */
    for (const el of lista) {
      if (!el.hasAttribute('data-espera')) continue;
      el.removeAttribute('data-espera');
      el.getAnimations({ subtree: true }).forEach((a) => { if (a instanceof CSSTransition) a.finish(); });
    }
  };
}
/* Avisa o progresso (0 a 1) da página ao longo de um trilho mais alto que a tela. */
function progressoDaRolagem(trilho, aoMudar) {
  let pedido = 0;
  const medir = () => {
    pedido = 0;
    const caixa = trilho.getBoundingClientRect();
    const percurso = caixa.height - innerHeight;
    aoMudar(percurso > 0 ? Math.min(1, Math.max(0, -caixa.top / percurso)) : 1);
  };
  const pedir = () => { pedido ||= requestAnimationFrame(medir); };
  addEventListener('scroll', pedir, { passive: true });
  addEventListener('resize', pedir);
  medir();
  return () => {
    removeEventListener('scroll', pedir);
    removeEventListener('resize', pedir);
    cancelAnimationFrame(pedido);
  };
}
function compararCenas(figura, { amplitude = 12, duracao = 1800 } = {}) {
  const controle = figura.querySelector('.antesdepois-controle');
  let laco = 0, guardado = controle.value;
  const cortar = (valor) => figura.style.setProperty('--corte', (valor / 100).toFixed(4));
  const aplicar = () => {
    cortar(controle.value);
    controle.setAttribute('aria-valuetext', `${controle.value}% antes, ${100 - controle.value}% depois`);
  };
  const interromper = () => {
    if (!laco) return;
    cancelAnimationFrame(laco);
    laco = 0;
    aplicar();
  };
  const convidar = () => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    let inicio = 0;
    const passo = (agora) => {
      inicio ||= agora;
      const t = Math.min(1, (agora - inicio) / duracao);
      cortar(Number(controle.value) + Math.sin(t * Math.PI * 2) * Math.sin(t * Math.PI) * amplitude * 1.3);
      laco = t < 1 ? requestAnimationFrame(passo) : 0;
    };
    laco = requestAnimationFrame(passo);
  };
  const aoMexer = () => { interromper(); aplicar(); };
  const aoTocar = () => { interromper(); guardado = controle.value; };
  /* O dedo estava rolando a página, não movendo a alça: volta ao que era. */
  const aoCancelar = () => { controle.value = guardado; aplicar(); };
  controle.hidden = false;
  figura.setAttribute('data-ativo', '');
  aplicar();
  controle.addEventListener('input', aoMexer);
  controle.addEventListener('pointerdown', aoTocar);
  controle.addEventListener('pointercancel', aoCancelar);
  controle.addEventListener('keydown', interromper);
  const parar = observarEntrada([figura.querySelector('figcaption')], convidar);
  return () => {
    parar();
    cancelAnimationFrame(laco);
    controle.removeEventListener('input', aoMexer);
    controle.removeEventListener('pointerdown', aoTocar);
    controle.removeEventListener('pointercancel', aoCancelar);
    controle.removeEventListener('keydown', interromper);
    controle.hidden = true;
    figura.removeAttribute('data-ativo');
    figura.style.removeProperty('--corte');
  };
}

function trocarAcabamento(raiz, { duracao = 700 } = {}) {
  const quadro = raiz.querySelector('.acabamento-movel');
  const movel = quadro.querySelector('svg');
  const aviso = raiz.querySelector('[role=status]');
  const reduzido = matchMedia('(prefers-reduced-motion: reduce)');
  let camadas = [];

  const espalhar = ({ target }) => {
    aviso.textContent = `Acabamento: ${target.closest('label').textContent.trim()}`;
    if (reduzido.matches) { movel.dataset.tom = target.value; return; }
    const q = quadro.getBoundingClientRect(), a = target.getBoundingClientRect();
    const x = Math.min(q.width, Math.max(0, a.x + a.width / 2 - q.x)), y = Math.min(q.height, Math.max(0, a.y + a.height / 2 - q.y));
    const raio = Math.hypot(Math.max(x, q.width - x), Math.max(y, q.height - y));
    const camada = movel.cloneNode(true);
    camada.removeAttribute('role');
    camada.removeAttribute('aria-label');
    camada.setAttribute('aria-hidden', 'true');
    camada.dataset.tom = target.value;
    quadro.append(camada);
    camadas.push(camada);
    camada.animate(
      [{ clipPath: `circle(0px at ${x}px ${y}px)` }, { clipPath: `circle(${raio + 2}px at ${x}px ${y}px)` }],
      { duration: duracao, easing: 'cubic-bezier(.45,0,.3,1)', fill: 'both' },
    ).onfinish = () => {
      /* Esta camada já cobre tudo: as de baixo podem sair. */
      const i = camadas.indexOf(camada);
      movel.dataset.tom = camada.dataset.tom;
      camadas.splice(0, i + 1).forEach((c) => c.remove());
    };
  };

  movel.dataset.tom = raiz.querySelector('input:checked').value;
  raiz.addEventListener('change', espalhar);
  return () => {
    raiz.removeEventListener('change', espalhar);
    camadas.forEach((c) => { c.getAnimations().forEach((a) => a.cancel()); c.remove(); });
    camadas = [];
    delete movel.dataset.tom;
    aviso.textContent = '';
  };
}

function esticarTrenas(lista, { duracao = 1500, marca = 50 } = {}) {
  const formato = new Intl.NumberFormat('pt-BR');
  const lacos = new Set(), desfazer = [];
  const medidas = [...lista.querySelectorAll('.trena-medida')];
  const fitas = new Map(medidas.map((medida) => {
    const valor = Number(medida.dataset.valor), corpo = medida.querySelector('.trena-corpo');
    const fita = corpo.querySelector('.trena-fita'), numero = medida.querySelector('.trena-numero');
    corpo.style.setProperty('--parte', valor / lista.dataset.maximo);
    corpo.style.setProperty('--marcas', valor / marca);
    /* Como na trena de verdade, a escala começa na ponta e cresce em direção à caixa. */
    for (let v = marca * 4; valor - v > marca * 2.5; v += marca * 4) {
      const rotulo = document.createElement('b');
      rotulo.textContent = formato.format(v);
      rotulo.style.setProperty('--em', v / valor);
      fita.append(rotulo);
    }
    /* O leitor de tela recebe o texto final; só a cópia visual conta. */
    const texto = numero.textContent, final = document.createElement('span'), visual = document.createElement('span');
    final.className = 'trena-leitor';
    final.textContent = texto;
    visual.setAttribute('aria-hidden', 'true');
    visual.textContent = texto;
    numero.replaceChildren(final, visual);
    desfazer.push(() => { numero.textContent = texto; fita.replaceChildren(); fita.style.removeProperty('--puxada'); });
    const puxar = (p) => {
      fita.style.setProperty('--puxada', p.toFixed(4));
      visual.textContent = p < 1 ? texto.replace(/[\d.]+/, formato.format(Math.round(valor * p))) : texto;
    };
    return [medida, puxar];
  }));
  const calmo = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!calmo) fitas.forEach((puxar) => puxar(0));
  const parar = observarEntrada(medidas, (medida) => {
    if (calmo) return;
    const puxar = fitas.get(medida), espera = medidas.indexOf(medida) * 180;
    let inicio = 0;
    const laco = { id: 0 };
    const passo = (agora) => {
      inicio ||= agora + espera;
      const t = Math.min(1, Math.max(0, (agora - inicio) / duracao));
      puxar(1 - (1 - t) ** 3);
      if (t < 1) laco.id = requestAnimationFrame(passo);
      else lacos.delete(laco);
    };
    lacos.add(laco);
    laco.id = requestAnimationFrame(passo);
  });
  return () => {
    parar();
    lacos.forEach((laco) => cancelAnimationFrame(laco.id));
    desfazer.forEach((volta) => volta());
  };
}

function descerPrumo(lista, { altura = 0.55, balanco = 1 } = {}) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {};
  const etapas = [...lista.querySelectorAll('.prumo-etapa')];
  const novo = (nome, atributos) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', nome);
    for (const [chave, valor] of Object.entries(atributos)) el.setAttribute(chave, valor);
    return el;
  };
  const svg = novo('svg', { class: 'prumo-fio', 'aria-hidden': 'true' });
  const fio = novo('path', { fill: 'none', stroke: 'currentColor', 'stroke-width': 2 });
  const peso = novo('g', {});
  peso.append(
    novo('path', { fill: 'currentColor', d: 'M-5-2h10v8H-5z' }),
    novo('path', { fill: '#c98a2b', d: 'M-13 6h26v24L0 58-13 30z' }),
    novo('path', { fill: '#f0c274', d: 'M-13 6h8v32l-8-8z' }),
    novo('path', { fill: '#8a5a14', d: 'M6 6h7v24L6 45z' }),
  );
  svg.append(fio, peso);
  lista.append(svg);
  lista.setAttribute('data-ativo', '');

  const folga = innerWidth < 720 ? 17 : 34;
  let y = 0, alvo = 0, angulo = 0, giro = 0, laco = 0, anterior = 0;
  const desenhar = () => {
    const dx = angulo * folga;
    fio.setAttribute('d', `M60 0Q60 ${(y * 0.7).toFixed(1)} ${(60 + dx).toFixed(1)} ${y.toFixed(1)}`);
    peso.setAttribute('transform', `translate(${(60 + dx).toFixed(1)} ${y.toFixed(1)}) rotate(${(-angulo * 24).toFixed(1)})`);
  };
  const passo = (agora) => {
    const dt = Math.min(Math.max(agora - anterior, 0) / 1000, 0.033);
    anterior = agora;
    const antes = y;
    y += (alvo - y) * (1 - Math.exp(-dt * 11));
    /* A velocidade da descida empurra o pêndulo; a gravidade traz de volta. */
    giro += ((y - antes) * 0.16 * balanco - angulo * 34 * dt - giro * 3.4 * dt);
    angulo = Math.max(-1, Math.min(1, angulo + giro * dt));
    if (Math.abs(alvo - y) < 0.3 && Math.abs(angulo) < 0.006 && Math.abs(giro) < 0.03) {
      y = alvo; angulo = giro = laco = 0;
    } else laco = requestAnimationFrame(passo);
    desenhar();
    etapas.forEach((etapa) => etapa.toggleAttribute('data-aceso', y + 58 >= etapa.offsetTop + 14));
  };
  const parar = progressoDaRolagem(lista, () => {
    const resta = document.documentElement.scrollHeight - innerHeight - scrollY;
    const linha = innerHeight * altura + Math.max(0, innerHeight * (1 - altura) - resta);
    const fim = etapas.at(-1).offsetTop - 30;
    alvo = Math.min(fim, Math.max(12, linha - lista.getBoundingClientRect().top - 58));
    if (!laco) { anterior = performance.now(); laco = requestAnimationFrame(passo); }
  });
  return () => {
    parar();
    cancelAnimationFrame(laco);
    svg.remove();
    lista.removeAttribute('data-ativo');
    etapas.forEach((etapa) => etapa.removeAttribute('data-aceso'));
  };
}

function dividirEmEtapas(form, { duracao = 380, aoEnviar, mensagem = () => 'Recebemos seus dados.' } = {}) {
  const folhas = [...form.querySelectorAll('fieldset')];
  const janela = form.querySelector('.etapas-janela');
  const botoes = form.querySelector('.etapas-botoes');
  const voltar = form.querySelector('[data-voltar]');
  const seguir = form.querySelector('[type=submit]');
  const textoFinal = seguir.textContent;
  const reduzido = matchMedia('(prefers-reduced-motion: reduce)');
  const passos = document.createElement('ol');
  passos.className = 'etapas-passos';
  passos.setAttribute('aria-label', 'Etapas');
  passos.append(...folhas.map((_, i) => Object.assign(document.createElement('li'), { textContent: `Etapa ${i + 1}` })));
  const fim = document.createElement('div');
  fim.className = 'etapas-fim';
  fim.setAttribute('role', 'status');
  const falha = document.createElement('p');
  falha.className = 'etapas-erro';
  falha.setAttribute('role', 'alert');
  let atual = 0, animacoes = [], enviando = false, ativo = true;

  const mostrar = (nova) => {
    const antiga = atual, sentido = Math.sign(nova - antiga);
    atual = nova;
    folhas.forEach((f, i) => f.toggleAttribute('data-atual', i === nova));
    [...passos.children].forEach((li, i) => {
      li.toggleAttribute('data-feita', i < nova);
      i === nova ? li.setAttribute('aria-current', 'step') : li.removeAttribute('aria-current');
    });
    voltar.hidden = nova === 0;
    seguir.textContent = nova === folhas.length - 1 ? textoFinal : 'Continuar';
    animacoes.forEach((a) => a.cancel());
    animacoes = [];
    if (!sentido) return;
    if (!reduzido.matches) {
      const opcoes = { duration: duracao, easing: 'cubic-bezier(.3,0,.1,1)' };
      animacoes = [
        folhas[nova].animate([{ transform: `translateX(${sentido * 102}%)` }, { transform: 'none' }], opcoes),
        folhas[antiga].animate([{ transform: 'none', visibility: 'visible' }, { transform: `translateX(${sentido * -102}%)`, visibility: 'visible' }], opcoes),
      ];
    }
    const titulo = folhas[nova].querySelector('legend');
    titulo.focus({ preventScroll: true });
    if (passos.getBoundingClientRect().top < 0) passos.scrollIntoView({ block: 'start', behavior: 'instant' });
  };

  const limparErro = (campo) => {
    if (!campo.hasAttribute('aria-invalid')) return;
    form.querySelectorAll(`[name="${campo.name}"]`).forEach((c) => { c.removeAttribute('aria-invalid'); c.removeAttribute('aria-describedby'); });
    document.getElementById(`etapas-erro-${campo.name}`)?.remove();
  };
  const mostrarErro = (campo) => {
    limparErro(campo);
    const texto = document.createElement('p');
    texto.className = 'etapas-erro';
    texto.id = `etapas-erro-${campo.name}`;
    texto.textContent = !campo.validity.valueMissing ? campo.title || 'Confira o formato deste campo'
      : campo.type === 'radio' ? 'Escolha uma opção' : campo.type === 'checkbox' ? 'Marque para podermos confirmar' : 'Preencha este campo';
    campo.closest('.etapas-campo').append(texto);
    form.querySelectorAll(`[name="${campo.name}"]`).forEach((c) => { c.setAttribute('aria-invalid', 'true'); c.setAttribute('aria-describedby', texto.id); });
  };
  const validar = () => {
    /* Num grupo de opções, só o primeiro campo inválido conta. */
    const vistos = new Set(), errados = [...folhas[atual].querySelectorAll(':invalid')].filter((c) => !vistos.has(c.name) && vistos.add(c.name));
    errados.forEach(mostrarErro);
    errados[0]?.focus();
    return !errados.length;
  };
  /* Um único botão de envio: Enter em qualquer campo passa por aqui. */
  const avancar = async (e) => {
    e.preventDefault();
    if (enviando || !validar()) return;
    if (atual < folhas.length - 1) return mostrar(atual + 1);
    const dados = Object.fromEntries(new FormData(form));
    falha.remove();
    enviando = true;
    seguir.setAttribute('aria-disabled', 'true');
    seguir.textContent = 'Enviando…';
    let deuErro = false;
    try { await aoEnviar?.(dados); } catch { deuErro = true; }
    enviando = false;
    seguir.removeAttribute('aria-disabled');
    seguir.textContent = textoFinal;
    if (!ativo) return;
    if (deuErro) {
      falha.textContent = 'Não foi possível enviar. Seus dados continuam aqui; tente de novo.';
      folhas[atual].append(falha);
      return;
    }
    janela.hidden = botoes.hidden = true;
    passos.replaceWith(fim);
    const recado = document.createElement('p');
    recado.textContent = mensagem(dados);
    fim.append(recado);
    fim.tabIndex = -1;
    fim.focus({ preventScroll: true });
  };
  const recuar = () => mostrar(atual - 1);
  const corrigir = ({ target }) => { if (target.validity?.valid) limparErro(target); };

  form.noValidate = true;
  form.setAttribute('data-ativo', '');
  form.prepend(passos);
  folhas.forEach((f) => { f.querySelector('legend').tabIndex = -1; });
  mostrar(0);
  form.addEventListener('submit', avancar);
  form.addEventListener('input', corrigir);
  voltar.addEventListener('click', recuar);
  return () => {
    ativo = false;
    falha.remove();
    form.removeEventListener('submit', avancar);
    if (form.contains(document.activeElement)) document.activeElement.blur();
    form.removeEventListener('input', corrigir);
    voltar.removeEventListener('click', recuar);
    animacoes.forEach((a) => a.cancel());
    form.querySelectorAll('[aria-invalid]').forEach(limparErro);
    passos.remove();
    fim.remove();
    folhas.forEach((f) => { f.removeAttribute('data-atual'); f.querySelector('legend').removeAttribute('tabindex'); });
    form.noValidate = janela.hidden = botoes.hidden = false;
    voltar.hidden = true;
    seguir.textContent = textoFinal;
    form.removeAttribute('data-ativo');
  };
}

/* A página nunca desmonta estes trechos, então as funções de limpeza não são guardadas. */
const achar = (seletor) => document.querySelector(seletor);
compararCenas(achar('.antesdepois'));
trocarAcabamento(achar('.acabamento'));
esticarTrenas(achar('.trena'), { marca: 10 });
descerPrumo(achar('.prumo'));
dividirEmEtapas(achar('.etapas'), {
  /* Simulação: no site real, use fetch aqui e rejeite se a resposta falhar. */
  aoEnviar: () => new Promise((pronto) => { setTimeout(pronto, 700); }),
  mensagem: ({ nome, ambiente }) => `Pedido anotado, ${nome.trim().split(' ')[0]}${ambiente === 'outro' ? '' : ` (${ambiente})`}. Em um site real, ligaríamos para marcar a medição. Aqui nada foi enviado.`,
});
})();
