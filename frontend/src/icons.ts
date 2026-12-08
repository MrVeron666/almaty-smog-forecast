// Простые линейные иконки 20×20 (обводка currentColor).

const wrap = (body: string) =>
  `<svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;

export const ICONS: Record<string, string> = {
  window: wrap(`<rect x="3.5" y="2.5" width="13" height="15" rx="1.5"/><path d="M10 2.5v15M3.5 10h13"/>`),
  walk: wrap(`<circle cx="11" cy="3.8" r="1.6"/><path d="M8 18l2.2-5.5L13 15v3M10.2 12.5l.8-4.5 3 2.5h2.5M11 8L7.5 9.5 6 12.5"/>`),
  peak: wrap(`<path d="M2.5 16.5l5.5-9 3 4.5 2-3 4.5 7.5z"/><path d="M8 7.5V3"/>`),
  clear: wrap(`<circle cx="10" cy="10" r="3.2"/><path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M4.7 15.3l1.4-1.4M13.9 6.1l1.4-1.4"/>`),
  inversion: wrap(`<path d="M3 5.5h14M3 9h14" opacity=".5"/><path d="M5 15.5c2-2.5 4-2.5 5 0s3 2.5 5 0"/><path d="M10 12.5V9"/>`),
  calm: wrap(`<path d="M5 18V3"/><path d="M5 4h7v6H5"/>`),
  lid: wrap(`<path d="M2.5 7h15"/><path d="M5 11h10M7 14.5h6" opacity=".6"/>`),
  frost: wrap(`<path d="M10 2.5v15M3.5 6.2l13 7.6M3.5 13.8l13-7.6"/><path d="M8.2 3.8L10 5.5l1.8-1.7M8.2 16.2L10 14.5l1.8 1.7"/>`),
  snow: wrap(`<path d="M10 3v14M4 6.5l12 7M4 13.5l12-7"/>`),
  rain: wrap(`<path d="M6 4l-1.5 4M11 4L9.5 8M16 4l-1.5 4M8 11l-1.5 4M13 11l-1.5 4"/>`),
  wind: wrap(`<path d="M2.5 7.5h9.5a2.5 2.5 0 1 0-2.5-2.5"/><path d="M2.5 11h13a2.5 2.5 0 1 1-2.5 2.5"/>`),
  info: wrap(`<circle cx="10" cy="10" r="7.5"/><path d="M10 9v5M10 6.2v.1"/>`),
  close: wrap(`<path d="M5 5l10 10M15 5L5 15"/>`),
};
