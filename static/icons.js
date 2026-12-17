"use strict";

const ICON_PATHS = {
  current_savings: "M3 10h18M5 10v8M10 10v8M14 10v8M19 10v8M3 20h18M12 3l9 5H3z",
  cash_isa: "M3 7h18v11H3zM12 10a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5M6 10v.01M18 15v.01",
  stocks_isa: "M4 4v16h16M7 15l4-4 3 3 5-6M15 8h4v4",
  lifetime_isa: "M4 11l8-7 8 7M6 10v10h12V10M10 20v-6h4v6",
  pension: "M12 3a9 9 0 0 1 9 9H3a9 9 0 0 1 9-9zM12 12v7a2 2 0 0 1-4 0",
  stock_plan: "M4 8h16v12H4zM9 8V5h6v3M4 13h16",
  other_holding: "M7 4h10l4 6-9 10L3 10zM3 10h18",
  credit_card: "M3 6h18v12H3zM3 10h18M6 15h4",
  loan: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M15 9c-1-2-5-2-5 1v6H9h6M9 12h4",
  mortgage: "M3 11l9-7 9 7M5 10v10h14V10M9 17l6-6M9.5 12v.01M14.5 16v.01",
  property: "M3 21h18M5 21V5h9v16M14 10h5v11M8 9h3M8 13h3M8 17h3",
};

function icon(type) {
  const path = ICON_PATHS[type] || ICON_PATHS.other_holding;
  return `<svg class="icon icon-${ICON_PATHS[type] ? type : "other_holding"}" viewBox="0 0 24 24" ` +
    `aria-hidden="true" focusable="false"><path d="${path}"/></svg>`;
}

function escapeText(text) {
  return String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
    .replace(/&#60;/g, "&lt;").replace(/&#62;/g, "&gt;");
}

/** A progress ring. pathLength makes the dash array read directly as a percentage. */
function ring(percent, label) {
  const shown = Math.max(0, Math.min(100, percent));
  return `<svg class="ring" viewBox="0 0 36 36" role="img" aria-label="${escapeText(label)}">` +
    `<circle class="ring-track" cx="18" cy="18" r="15"/>` +
    (shown ? `<circle class="ring-value" cx="18" cy="18" r="15" pathLength="100" ` +
      `stroke-dasharray="${+shown.toFixed(2)} 100" transform="rotate(-90 18 18)"/>` : "") +
    `</svg>`;
}
