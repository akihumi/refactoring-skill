const test = require('node:test');
const assert = require('node:assert');
const { calcFee, formatLabel } = require('./shipping');

test('kanto, light', () => {
  assert.strictEqual(calcFee({ items: [1], weight: 5, region: 'kanto' }), 800);
});
test('okinawa, heavy, express', () => {
  assert.strictEqual(calcFee({ items: [1], weight: 20, region: 'okinawa', express: true }), 3450);
});
test('no order', () => {
  assert.strictEqual(calcFee(null), 0);
});
test('too heavy', () => {
  assert.throws(() => calcFee({ items: [1], weight: 31, region: 'kanto' }), /too heavy/);
});
test('label', () => {
  assert.strictEqual(formatLabel({ name: 'box', region: 'kanto', weight: 2 }, true), 'box / kanto / 2000g');
});
