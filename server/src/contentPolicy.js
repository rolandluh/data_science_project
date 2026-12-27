// What the browser may load on the map pages; everything else is blocked. The same line is in deploy/Caddyfile (a test
// compares them). Styles need 'unsafe-inline' because the pages set colours and sizes in style attributes.
const LIBRARIES = ["leaflet@1.9.4", "leaflet.markercluster@1.5.3", "leaflet.heat@0.2.0"].map((name) => `https://unpkg.com/${name}/`).join(" ");

const EXCEL = "https://unpkg.com/exceljs@4.4.0/"; // loaded with the first Excel download (app/js/dcf.js)

export const PAGE_POLICY = [
  "default-src 'self'",
  `script-src 'self' ${LIBRARIES} ${EXCEL}`,
  `style-src 'self' 'unsafe-inline' ${LIBRARIES}`,
  `img-src 'self' data: https://tile.openstreetmap.org ${LIBRARIES}`,
  "frame-src https://www.google.com",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'self'",
].join("; ");
