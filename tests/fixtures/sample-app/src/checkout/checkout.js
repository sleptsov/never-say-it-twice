const TAX = 0.2;
function subtotal(cart) { return cart.items.reduce((s, i) => s + i.price * i.qty, 0); }
function total(cart) { return Math.round(subtotal(cart) * (1 + TAX) * 100) / 100; }
module.exports = { subtotal, total };
