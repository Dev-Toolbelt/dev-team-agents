export async function findProducts(term) {
  const res = await fetch(`/api/products?q=${encodeURIComponent(term)}`);
  if (!res.ok) throw new Error(`search failed: ${res.status}`);
  return res.json();
}
