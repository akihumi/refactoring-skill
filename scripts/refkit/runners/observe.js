#!/usr/bin/env node
'use strict';
// Call one function for every case and print what it did as JSON.
//
// This file depends only on Node's standard library because it is copied next to the code
// under test when the checks run in a sandbox.
//
// A case is an array of arguments (structuredClone'd before each call), or, from an inputs
// module, a zero-argument function that returns a fresh array. Use the function form when
// arguments hold functions, class instances or anything structuredClone cannot copy.

const fs = require('node:fs');
const path = require('node:path');
const util = require('node:util');

function canonical(value, active = new Set()) {
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return value;
  if (value === undefined) return { $undefined: true };
  if (typeof value === 'number') {
    if (Object.is(value, -0)) return { $number: '-0' };
    return Number.isFinite(value) ? value : { $number: String(value) };
  }
  if (typeof value === 'bigint') return { $bigint: String(value) };
  if (typeof value === 'symbol') return { $symbol: String(value) };
  if (typeof value === 'function') return { $function: value.name || '(anonymous)' };
  if (active.has(value)) return { $cycle: true };
  const inner = new Set(active).add(value);
  if (Array.isArray(value)) return Array.from(value, (item) => canonical(item, inner));
  if (value instanceof Date) return { $date: Number.isNaN(value.getTime()) ? 'Invalid Date' : value.toISOString() };
  if (value instanceof Error) return { $error: value.name, message: value.message };
  if (value instanceof Map) return { $map: [...value].map(([key, item]) => [canonical(key, inner), canonical(item, inner)]) };
  if (value instanceof Set) return { $set: [...value].map((item) => canonical(item, inner)) };
  if (value instanceof RegExp) return { $regexp: String(value) };
  const entries = {};
  for (const key of Object.keys(value)) entries[key] = canonical(value[key], inner);
  const prototype = Object.getPrototypeOf(value);
  if (prototype === Object.prototype && !Object.keys(entries).some((key) => key.startsWith('$'))) return entries;
  const constructor = prototype === null ? null : (prototype.constructor && prototype.constructor.name) || '(unknown)';
  return { $object: constructor, entries };
}

async function observe(fn, testCase) {
  const args = typeof testCase === 'function' ? testCase() : structuredClone(testCase);
  if (!Array.isArray(args)) throw new TypeError('A case must be an array of arguments or a function returning one');
  const input = canonical(args);
  const printed = [];
  const saved = {};
  for (const level of ['log', 'info', 'warn', 'error', 'debug']) {
    saved[level] = console[level];
    console[level] = (...parts) => printed.push(util.format(...parts) + '\n');
  }
  let result;
  try {
    let value = fn(...args);
    if (value && typeof value.then === 'function') value = await value;
    result = { return: canonical(value) };
  } catch (error) {
    result = error instanceof Error
      ? { raise: error.name, message: error.message }
      : { raise: typeof error, message: String(error), value: canonical(error) };
  } finally {
    Object.assign(console, saved);
  }
  return { input, result, after: canonical(args), stdout: printed.join('') };
}

function option(name) {
  const index = process.argv.indexOf('--' + name);
  return index === -1 ? undefined : process.argv[index + 1];
}

async function main() {
  const modulePath = option('module');
  const functionName = option('function');
  const casesPath = option('cases');
  const inputsPath = option('inputs');
  if (!modulePath || !functionName || (casesPath === undefined) === (inputsPath === undefined)) {
    throw new Error('usage: observe.js --module FILE --function NAME (--cases FILE.json | --inputs FILE.js)');
  }
  const cases = casesPath
    ? JSON.parse(fs.readFileSync(casesPath, 'utf8'))
    : require(path.resolve(inputsPath)).inputs();
  let target = require(path.resolve(modulePath));
  for (const part of functionName.split('.')) target = target[part];
  if (typeof target !== 'function') throw new TypeError(`${functionName} is not an exported function`);
  const observations = [];
  for (const testCase of cases) observations.push(await observe(target, testCase));
  process.stdout.write(JSON.stringify({ function: functionName, observations }));
}

main().catch((error) => {
  process.stderr.write((error && error.stack) || String(error));
  process.exitCode = 1;
});
