const { total } = require('./checkout/checkout');
const { Cart } = require('./cart/cart');

const cart = new Cart();
cart.add({ sku: 'tea', price: 4.5, qty: 2 });
console.log('Total:', total(cart));
