import { findProducts } from './api.js';

export function mountSearch(input, list) {
  async function onInput() {
    const products = await findProducts(input.value);
    list.innerHTML = products.map((p) => `<li>${p.name}</li>`).join('');
  }

  input.addEventListener('input', () => onInput());

  return function unmount() {
    input.removeEventListener('input', () => onInput());
  };
}
