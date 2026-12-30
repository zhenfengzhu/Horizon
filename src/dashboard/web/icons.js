// Small outline icons, drawn on one 24px grid.
const paths = {
  insights: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M16 16l6 6 M6 11l3-3 3 3 3-4',
  home: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  reports: 'M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h6',
  library: 'M4 4v16 M8 4v16 M12 5v15 M15 4l5 15',
  topics: 'M9 18h6 M10 21h4 M9 15c0-3-4-3-4-8a7 7 0 0 1 14 1c0 4-4 4-4 7 M10 8l2 2 2-2 M12 10v5',
  sources: 'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0 M4 6v12a8 3 0 1 0 16 0V6 M4 12a8 3 0 1 0 16 0',
  keywords: 'M9 3 5 21 M19 3l-4 18 M3 9h18 M2 15h18',
  jobs: 'M3 11a9 9 0 1 1 1.4 6 M3 5v6h6 M12 7v6l4 2',
  mcp: 'M8 7l-5 5 5 5 M16 7l5 5-5 5 M14 4l-4 16',
  features:
    'M9 3v4a2 2 0 1 0 4 0V3h7v7h-3a2 2 0 1 0 0 4h3v6h-7v-2a2 2 0 1 0-4 0v2H3v-6h2a2 2 0 1 0 0-4H3V3z',
  settings:
    'M10 2h4l.7 2.5 2.5 1.4 2.4-.6 2 3.4-1.8 2v2.6l1.8 2-2 3.4-2.4-.6-2.5 1.4L14 22h-4l-.7-2.5-2.5-1.4-2.4.6-2-3.4 1.8-2v-2.6l-1.8-2 2-3.4 2.4.6 2.5-1.4z M15.5 12a3.5 3.5 0 1 0-7 0 3.5 3.5 0 1 0 7 0',
  collapse: 'M3 5q0-1 1-1h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1z M9 4v16',
  search: 'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0 M16 16l5 5',
  right: 'M9 6l6 6-6 6',
  arrow: 'M4 12h16 M14 6l6 6-6 6',
  up: 'M6 18 18 6 M6 6h12v12',
  down: 'M6 9l6 6 6-6',
  plus: 'M12 5v14M5 12h14',
  close: 'M6 6l12 12M6 18 18 6',
  check: 'M4 12l5 5L20 6',
  calendar: 'M4 5h16v16H4z M4 10h16 M8 3v4 M16 3v4 M8 14h2 M14 14h2',
  sync: 'M21 10a9 9 0 0 0-16-4L3 9 M3 4v5h5 M3 14a9 9 0 0 0 16 4l2-3 M21 20v-5h-5',
  sun: 'M17 12a5 5 0 1 0-10 0 5 5 0 1 0 10 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  moon: 'M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z',
  play: 'M6 4v16l13-8z',
  download: 'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',
  spark: 'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9z M19 2v6 M16 5h6',
  pie: 'M10 3a9 9 0 1 0 11 11H10z M14 2v8h8a9 9 0 0 0-8-8z',
  monitor: 'M3 4h18v13H3z M12 17v4 M8 21h8',
  layers: 'M12 3 2 8l10 5 10-5z M2 12l10 5 10-5 M2 16l10 5 10-5',
  copy: 'M8 8h12v13H8z M4 16V3h12',
  globe: 'M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0 M3 12h18 M12 3q-8 9 0 18 8-9 0-18',
  chart: 'M4 20v-7m5 7V7m6 13V4m5 16V10',
  bell: 'M4 17h16l-2-3V9a6 6 0 0 0-12 0v5z M10 20q2 2 4 0',
  info: 'M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0 M12 11v5 M12 7v.5',
  clock: 'M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0 M12 6v6l4 2',
  filter: 'M3 4h18l-7 9v6l-4 2v-8z',
  bolt: 'M14 2 4 14h7l-1 8 10-13h-7z',
  folder: 'M3 5h7l2 2h9v13H3z',
  edit: 'M4 16 17 3l4 4L8 20l-5 1z M14 6l4 4',
};
export const icon = (name, size = 18) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.layers}"/></svg>`;
export const logo = `<svg width="37" height="37" viewBox="0 0 40 40"><defs><linearGradient id="sunset" x2="0" y2="1"><stop stop-color="#ffba62"/><stop offset="1" stop-color="#ff633d"/></linearGradient></defs><path fill="url(#sunset)" d="M2 21a18 18 0 0 1 36 0H2ZM1 24h38l-2 4H3zm5 7h28l-6 4H12z"/></svg>`;
export const scenery = `<svg class="scenery" viewBox="0 0 220 134" fill="none" aria-hidden="true">
<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#fb8752"/><stop offset="1" stop-color="#cd5340"/></linearGradient></defs>
<circle cx="149" cy="72" r="31" fill="url(#sky)"/>
<g stroke="#ef9f6b" opacity=".18"><circle cx="149" cy="72" r="43"/><circle cx="149" cy="72" r="53"/><circle cx="149" cy="72" r="65"/></g>
<path fill="#36415a" d="M0 68 23 75 40 63 84 86 130 66 149 73 184 52 220 78V134H0Z"/>
<path fill="#26354b" d="M0 55 31 66 57 82 91 90 119 84 153 98 203 65 220 60V134H0Z"/>
<path fill="#1b293e" d="M0 78Q45 82 92 108L131 99 158 101 180 87 220 80V134H0Z"/>
<path fill="#111c2e" d="M0 94Q46 92 93 122L165 112 220 103V134H0Z"/>
<g fill="#ffddb4"><circle cx="36" cy="33" r="1"/><circle cx="81" cy="42" r="1"/><circle cx="172" cy="12" r="1"/><circle cx="204" cy="38" r="1"/></g></svg>`;
