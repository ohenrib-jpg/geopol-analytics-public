// Utilitaires d'insertion sûre de /map (static/js/map_safe.js) : node --test static/js/tests/map_safe.test.js
// Audit /map, C19 : popups et info-bulles insèrent des textes de sources externes (USGS, GDELT, ACLED, RSS).
const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../map_safe.js');

test('escHtml neutralise HTML et guillemets (contenu comme attribut)', () => {
  assert.equal(S.escHtml('<img src=x onerror=alert(1)>'), '&lt;img src=x onerror=alert(1)&gt;');
  assert.equal(S.escHtml('a & "b" \'c\''), 'a &amp; &quot;b&quot; &#39;c&#39;');
  assert.equal(S.escHtml(null), '');
  assert.equal(S.escHtml(undefined), '');
  assert.equal(S.escHtml(0), '0');
  assert.equal(S.escHtml(4.5), '4.5');
});

test('safeUrl : http(s) absolu seulement (le schéma javascript: passait dans les href)', () => {
  assert.equal(S.safeUrl('https://earthquake.usgs.gov/earthquakes/eventpage/us7000abcd'), 'https://earthquake.usgs.gov/earthquakes/eventpage/us7000abcd');
  for (const bad of ['javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'data:text/html,<script>', '/relatif', '//example.org', 'ftp://x', '',
    null, undefined, 42, 'https://a b', 'https://x"onmouseover=alert(1)', "https://x'onmouseover=", 'https://x<script>'])
    assert.equal(S.safeUrl(bad), '', String(bad));
});

test('safeColor : couleurs CSS sûres, repli sinon (les couleurs viennent du serveur et finissent dans style="")', () => {
  assert.equal(S.safeColor('#ef4444'), '#ef4444');
  assert.equal(S.safeColor('rgba(255,140,0,0.85)'), 'rgba(255,140,0,0.85)');
  assert.equal(S.safeColor('orange'), 'orange');
  for (const bad of ['red;background:url(javascript:alert(1))', 'expression(alert(1))', '"><script>', 'url(x)', '', null, undefined])
    assert.equal(S.safeColor(bad, '#123456'), '#123456', String(bad));
  assert.equal(S.safeColor(null), '#888');
});

test('sanitizeHtml hors navigateur : tout est échappé (jamais de HTML brut)', () => {
  assert.equal(S.sanitizeHtml('<b>x</b><script>alert(1)</script>'), '&lt;b&gt;x&lt;/b&gt;&lt;script&gt;alert(1)&lt;/script&gt;');
});
