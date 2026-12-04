class Cart {
  constructor() { this.items = []; }
  add(item) { this.items.push(item); }
  count() { return this.items.reduce((n, i) => n + i.qty, 0); }
}
module.exports = { Cart };
