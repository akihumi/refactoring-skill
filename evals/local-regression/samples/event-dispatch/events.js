function dispatch(event, handlers, audit) {
  let result = 'ignored';
  if (event) {
    if (event.enabled !== false) {
      if (event.type === 'created') {
        audit.push('created');
        result = handlers.created(event.payload);
      } else if (event.type === 'updated') {
        audit.push('updated');
        result = handlers.updated(event.payload);
      } else if (event.type === 'deleted') {
        audit.push('deleted');
        result = handlers.deleted(event.payload);
      } else {
        audit.push('unknown');
      }
    }
  }
  return result;
}

module.exports = { dispatch };
