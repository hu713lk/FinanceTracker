"use strict";

/* The browser's copy of money.parse_pence, for live totals only. The server still decides.
   A test keeps the two in step. Returns pence, or null if the text is not an amount. */
function parsePence(text) {
  const match = /^(-?)([0-9]{1,12})(?:\.([0-9]*))?([km]?)$/i.exec(String(text).replace(/[£,\s]/g, ""));
  if (!match) return null;
  const [, sign, pounds, decimals = "", suffix] = match;
  const places = { "": 2, k: 5, m: 8 }[suffix.toLowerCase()];
  if (decimals.length > places) return null;
  const pence = Number(pounds + decimals.padEnd(places, "0"));
  if (pence >= 1e14) return null;
  return sign && pence ? -pence : pence;
}

/* The same for money.parse_unit_price: a price per unit, in pence with a fraction. */
function parseUnitPrice(text) {
  const match = /^([0-9]{1,12}(?:\.[0-9]{0,8})?)([km]?)$/i.exec(String(text).replace(/[£,\s]/g, ""));
  if (!match) return null;
  const pence = Number(match[1]) * { "": 100, k: 100000, m: 100000000 }[match[2].toLowerCase()];
  return pence < 1e14 ? pence : null;
}
