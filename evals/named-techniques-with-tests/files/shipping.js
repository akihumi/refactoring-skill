function calcFee(order) {
  let fee = 0;
  if (order) {
    if (order.items && order.items.length > 0) {
      if (order.weight <= 30) {
        if (order.region === 'kanto') {
          fee = 800;
        } else if (order.region === 'kansai') {
          fee = 900;
        } else if (order.region === 'tohoku') {
          fee = 1000;
        } else if (order.region === 'kyushu') {
          fee = 1100;
        } else if (order.region === 'hokkaido') {
          fee = 1400;
        } else if (order.region === 'okinawa') {
          fee = 1800;
        } else {
          fee = 1500;
        }
        if (order.weight > 10) {
          fee = fee + 500;
        }
        if (order.express) {
          fee = fee * 1.5;
        }
      } else {
        throw new Error('too heavy');
      }
    } else {
      fee = 0;
    }
  } else {
    fee = 0;
  }
  return fee;
}

function formatLabel(o, f) {
  let s = '';
  if (f) {
    s = o.name.substring(0, 12) + ' / ' + o.region + ' / ' + (o.weight * 1000) + 'g';
  } else {
    s = o.name.substring(0, 12) + ' / ' + o.region;
  }
  if (s.length > 40) {
    s = s.substring(0, 37) + '...';
  }
  return s;
}

module.exports = { calcFee, formatLabel };
