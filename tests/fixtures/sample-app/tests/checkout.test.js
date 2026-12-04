const test = require('node:test');
const assert = require('node:assert');
const { Cart } = require('../src/cart/cart');
const { total } = require('../src/checkout/checkout');

test('total adds tax', () => {
  const c = new Cart();
  c.add({ sku: 'tea', price: 5, qty: 2 });
  assert.strictEqual(total(c), 12);
});
