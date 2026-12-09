'use strict';
// Comparison inputs for calcFee(order).

function inputs() {
  const regions = ['kanto', 'kansai', 'tohoku', 'kyushu', 'hokkaido', 'okinawa', 'other', 'constructor', 'toString', '__proto__', undefined, null, 0, false, {}, ['kanto']];
  const weights = [undefined, null, NaN, -1, 0, 10, 10.01, 30, 31, '10', 'bad', false, true];
  const items = [undefined, null, [], [1], { length: 1 }, { length: -1 }, 'x'];
  const express = [undefined, false, true, 0, 1];
  const combinations = [];
  for (const region of regions) for (const weight of weights) for (const item of items) for (const fast of express) {
    combinations.push({ region, weight, items: item, express: fast });
  }
  const cases = [];
  for (let index = 0; index < 7023; index++) cases.push([combinations[(index * 17) % combinations.length]]);
  cases.push([null], [undefined]);
  return cases;
}

module.exports = { inputs };
