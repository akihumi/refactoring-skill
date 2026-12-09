'use strict';
// Comparison inputs for dispatch(event, handlers, audit). Handlers are built fresh for each
// call because they hold functions, which cannot be cloned.

function inputs() {
  const types = ['created', 'updated', 'deleted', 'other', 'constructor', 'toString', '__proto__', undefined, null, {}, ['created']];
  const flags = [undefined, false, true, 0, null];
  const cases = [];
  for (const type of types) for (const enabled of flags) for (const mode of ['ok', 'missing', 'throws']) {
    cases.push(() => {
      const audit = [];
      const handlers = {
        prefix: 'owner',
        created(payload) {
          audit.push('handler');
          if (mode === 'throws') throw new Error('boom');
          return [this === handlers, this?.prefix, payload];
        },
        updated(payload) { return [this === handlers, payload]; },
        deleted(payload) { return [this === handlers, payload]; },
      };
      if (mode === 'missing') delete handlers.created;
      return [{ type, enabled, payload: 7 }, handlers, audit];
    });
  }
  cases.push(() => [null, {}, []], () => [undefined, {}, []]);
  return cases;
}

module.exports = { inputs };
