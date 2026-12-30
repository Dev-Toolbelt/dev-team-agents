/* @auxiliar observarEntrada */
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
/* @fim */

/* @auxiliar criarCiclo */
/* Chama quadro(dt, tempo) em segundos, só com o alvo visível. O botão, se houver, pausa e retoma.
   Com movimento reduzido, desenha um único quadro e esconde o botão. */
function criarCiclo(alvo, quadro, botao) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
    if (botao) botao.hidden = true;
    quadro(0, 0);
    return () => {};
  }
  let id = 0, anterior = 0, tempo = 0, visivel = false, pausado = false;
  const passo = (agora) => {
    const dt = Math.min(Math.max(agora - anterior, 0) / 1000, 0.05);
    anterior = agora;
    tempo += dt;
    id = requestAnimationFrame(passo);
    quadro(dt, tempo);
  };
  const decidir = () => {
    const rodar = visivel && !pausado;
    if (rodar && !id) { anterior = performance.now(); id = requestAnimationFrame(passo); }
    if (!rodar) { cancelAnimationFrame(id); id = 0; }
  };
  const alternar = () => {
    pausado = !pausado;
    botao.textContent = pausado ? 'Retomar movimento' : 'Pausar movimento';
    decidir();
  };
  const observador = new IntersectionObserver((itens) => { visivel = itens.at(-1).isIntersecting; decidir(); });
  observador.observe(alvo);
  botao?.addEventListener('click', alternar);
  return () => {
    observador.disconnect();
    botao?.removeEventListener('click', alternar);
    cancelAnimationFrame(id);
    id = 0;
  };
}
/* @fim */

/* @auxiliar prepararTela */
/* Mantém o canvas nítido (até 2x) e avisa quando o tamanho muda. */
function prepararTela(canvas, aoMudar) {
  const ctx = canvas.getContext('2d');
  const ajustar = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return; /* Escondido (aba, sanfona): espera aparecer. */
    const escala = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.round(w * escala));
    canvas.height = Math.max(1, Math.round(h * escala));
    ctx.setTransform(escala, 0, 0, escala, 0, 0);
    aoMudar(ctx, w, h);
  };
  const observador = new ResizeObserver(ajustar);
  observador.observe(canvas);
  ajustar();
  return () => observador.disconnect();
}
/* @fim */

/* @auxiliar progressoDaRolagem */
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
/* @fim */
