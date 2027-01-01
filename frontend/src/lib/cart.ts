import { persisted } from "./persist";

/**
 * The cart is only a wish list of part ids and quantities. Prices, stock, and totals always
 * come from the API, so nothing stored here can go stale or be tampered with.
 */
export type CartLine = { part_id: number; quantity: number };
export const MAX_QUANTITY = 99;

const isCart = (v: unknown): v is CartLine[] =>
  Array.isArray(v) && v.every((x) => Number.isInteger(x?.part_id) && Number.isInteger(x?.quantity) && x.quantity > 0);

const store = persisted<CartLine[]>("cart", [], isCart);

export const useCart = store.use;
export const readCart = store.read;

export function addToCart(part_id: number, quantity = 1) {
  const cart = store.read();
  const have = cart.find((l) => l.part_id === part_id)?.quantity ?? 0;
  setQuantity(part_id, have + quantity);
}

export function setQuantity(part_id: number, quantity: number) {
  const cart = store.read();
  const n = Math.min(quantity, MAX_QUANTITY);
  if (n <= 0) store.write(cart.filter((l) => l.part_id !== part_id));
  else if (cart.some((l) => l.part_id === part_id)) store.write(cart.map((l) => (l.part_id === part_id ? { part_id, quantity: n } : l)));
  else store.write([...cart, { part_id, quantity: n }]);
}

export const clearCart = () => store.write([]);
export const countItems = (cart: CartLine[]) => cart.reduce((n, l) => n + l.quantity, 0);
