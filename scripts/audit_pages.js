// Check the pages in a real browser, at two desktop widths, for problems a person would see.
// Phones are not a target (UX_UI_REQUIREMENTS.md, section 1).
//
//   python3 scripts/seed_demo.py          (once, if data/ is empty)
//   python3 -m underwriting               (in another terminal)
//   node scripts/audit_pages.js [base url] [folder for screenshots]
//
// Needs Playwright for Node (npm install playwright, then npx playwright install chromium).
// It only reads pages; it does not press any button. It exits with 1 if it finds a problem.
// The requirements it checks are in UX_UI_REQUIREMENTS.md.
const { chromium } = require('playwright');
const fs = require('fs');

const base = process.argv[2] || 'http://127.0.0.1:8765';
const shots = process.argv[3] || '';
const widths = [[1440, 900, 'desktop'], [1280, 800, 'laptop']];

function check() {
  const problems = [];
  const html = document.documentElement;
  if (html.scrollWidth > window.innerWidth + 1) problems.push(`page scrolls sideways by ${html.scrollWidth - window.innerWidth}px`);
  if (!html.getAttribute('lang')) problems.push('no lang attribute on <html>');
  if (!document.querySelector('meta[name=viewport]')) problems.push('no viewport meta');
  if (!document.title.trim()) problems.push('empty <title>');
  const h1 = document.querySelectorAll('h1');
  if (h1.length !== 1) problems.push(`${h1.length} h1 elements, expected 1`);
  else if (h1[0].textContent.trim().length < 4) problems.push(`h1 says only "${h1[0].textContent.trim()}"`);
  for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea')) {
    const labelled = el.closest('label') || (el.id && document.querySelector(`label[for="${el.id}"]`)) || el.getAttribute('aria-label');
    if (!labelled) problems.push(`unlabelled ${el.tagName.toLowerCase()} name=${el.name}`);
  }
  for (const el of document.querySelectorAll('a, button')) {
    const box = el.getBoundingClientRect();
    if (box.height > 0 && box.height < 24) problems.push(`tap target ${Math.round(box.height)}px tall: ${el.textContent.trim().slice(0, 30)}`);
  }
  const lum = (rgb) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
  };
  const solid = (colour) => {
    const n = colour.match(/[\d.]+/g)?.map(Number) || [];
    return n.length >= 3 && (n.length === 3 || n[3] === 1) ? n.slice(0, 3) : null;
  };
  const seen = new Set();
  for (const el of document.querySelectorAll('body *')) {
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!own || el.closest('.localnav-links')) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    if (parseFloat(style.fontSize) < 12) problems.push(`text under 12px: ${el.textContent.trim().slice(0, 30)}`);
    let node = el, background = null;
    while (node && !background) { background = solid(getComputedStyle(node).backgroundColor); node = node.parentElement; }
    const fg = solid(style.color);
    if (!fg) continue;
    const [a, b] = [lum(fg), lum(background || [255, 255, 255])].sort((x, y) => y - x);
    const ratio = (a + 0.05) / (b + 0.05);
    const large = parseFloat(style.fontSize) >= 24 || (parseFloat(style.fontSize) >= 18.66 && Number(style.fontWeight) >= 700);
    const key = `${el.tagName}:${el.textContent.trim().slice(0, 20)}`;
    if (ratio < (large ? 3 : 4.5) && !seen.has(key)) { seen.add(key); problems.push(`contrast ${ratio.toFixed(2)}:1 for "${el.textContent.trim().slice(0, 30)}"`); }
  }
  return problems;
}

(async () => {
  if (shots) fs.mkdirSync(shots, { recursive: true });
  const browser = await chromium.launch();
  let failed = 0;
  for (const [width, height, tag] of widths) {
    const page = await browser.newPage({ viewport: { width, height } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    // The not-found page is visited on purpose, so the browser's note of its 404 is not a problem.
    page.on('console', (m) => { if (m.type() === 'error' && !m.text().includes('status of 404')) errors.push(m.text()); });
    await page.goto(base + '/');
    const cases = await page.locator('#cases a').evaluateAll((links) => links.map((a) => a.getAttribute('href')));
    const visits = [['home', '/']];
    for (const href of cases.slice(0, 3)) visits.push([`case ${href.slice(7, 15)}`, href], [`report ${href.slice(7, 15)}`, href + '/report']);
    visits.push(['not found', '/cases/no-such-case']);
    for (const [label, path] of visits) {
      const response = await page.goto(base + path);
      if (label.startsWith('report') && response.status() === 404) continue; // no summary yet
      const problems = await page.evaluate(check);
      if (shots) await page.screenshot({ path: `${shots}/${tag}-${label.replace(/ /g, '-')}.png`, fullPage: false });
      console.log(`${problems.length ? 'FAIL' : 'ok  '} ${tag} ${label}${problems.length ? '\n       ' + problems.slice(0, 8).join('\n       ') : ''}`);
      failed += problems.length ? 1 : 0;
    }
    if (errors.length) { console.log(`FAIL ${tag} browser errors: ${errors.slice(0, 3).join(' | ')}`); failed += 1; }
    await page.close();
  }
  await browser.close();
  console.log(failed ? `\n${failed} page(s) with problems.` : '\nNo problems found.');
  process.exit(failed ? 1 : 0);
})();
