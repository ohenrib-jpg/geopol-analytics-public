// Page des alertes des flux stratégiques : une alerte stockée ne doit jamais exécuter de code (audit alertes, 7 octobre 2026).
// Constaté : POST /flux-strategiques/api/alerts était ouvert aux anonymes et la catégorie / le lien de la source partaient
// SANS échappement dans innerHTML : un script posté s'exécutait chez tous les visiteurs de la page.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', '..', '..', 'Flask', 'fluxStrategiques', 'static', 'fluxStrategiques', 'views', 'alerts.js'), 'utf8');

// Extrait les deux utilitaires et les rejoue avec un DOM minimal (textContent -> innerHTML échappe & < >)
function helpers() {
  const grab = name => SRC.match(new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`))[0];
  const document = { createElement: () => ({ set textContent(v) { this._t = String(v); },
    get innerHTML() { return this._t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); } }) };
  const ctx = { document };
  vm.createContext(ctx);
  vm.runInContext(`${grab('escapeHtml')}\n${grab('safeUrl')}`, ctx);
  return ctx;
}

test('escapeHtml neutralise balises ET guillemets (le résultat peut finir dans un attribut)', () => {
  const { escapeHtml } = helpers();
  assert.equal(escapeHtml('<img src=x onerror=alert(1)>'), '&lt;img src=x onerror=alert(1)&gt;');
  assert.equal(escapeHtml('" onmouseover="alert(1)'), '&quot; onmouseover=&quot;alert(1)');
  assert.equal(escapeHtml("' onfocus='x"), '&#39; onfocus=&#39;x');
});

test('safeUrl : http(s) seulement ; javascript:, data:, guillemets, espaces = pas de lien', () => {
  const { safeUrl } = helpers();
  assert.equal(safeUrl('https://exemple.org/a?b=1'), 'https://exemple.org/a?b=1');
  assert.equal(safeUrl(' http://exemple.org '), 'http://exemple.org');
  for (const bad of ['javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'data:text/html,<script>', '//evil.example', 'https://a.b/" onclick="x', 'https://a b', '', null, undefined, 42])
    assert.equal(safeUrl(bad), '', String(bad));
});

test('la carte d\'alerte n\'injecte plus rien de brut : type d\'événement échappé, lien filtré', () => {
  const card = SRC.slice(SRC.indexOf('function renderAlertCard'), SRC.indexOf('// Utilitaires'));
  assert.match(card, /">\$\{escapeHtml\(eventType\)\}<\/span>/);
  assert.ok(!/\$\{eventType\}/.test(card), 'eventType brut dans le gabarit');
  assert.match(card, /href="\$\{escapeHtml\(safeUrl\(alert\.source_url\)\)\}"/);
  assert.ok(!/href="\$\{alert\.source_url\}"/.test(card), 'source_url brute dans href');
  assert.match(card, /const eventType = String\(/);                    // un type non textuel ne fait plus échouer getAlertIcon
});
