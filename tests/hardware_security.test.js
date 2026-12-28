'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '..', 'docs', 'js', 'core.js'), 'utf8');
const context = { window: {}, document: {} };
vm.runInNewContext(source, context, { filename: 'core.js' });
const core = context.window.KX.core;

test('safeCssColor only permits six-digit hexadecimal colors', () => {
  assert.equal(core.safeCssColor('#5b8cff'), '#5b8cff');
  assert.equal(core.safeCssColor('#A78BFA'), '#A78BFA');
  assert.equal(core.safeCssColor('red; background:url(javascript:alert(1))'), '#64748b');
  assert.equal(core.safeCssColor('url(https://attacker.example/x)'), '#64748b');
});

test('safeStrongMarkup preserves only the exact strong tag allowlist', () => {
  assert.equal(
    core.safeStrongMarkup('<strong>Safe</strong><img src=x onerror=alert(1)>'),
    '<strong>Safe</strong>&lt;img src=x onerror=alert(1)&gt;'
  );
  assert.equal(
    core.safeStrongMarkup('<strong onclick="alert(1)">No attributes</strong>'),
    '&lt;strong onclick=&quot;alert(1)&quot;&gt;No attributes&lt;/strong&gt;'
  );
  assert.equal(
    core.safeStrongMarkup('&lt;script&gt;alert(1)&lt;/script&gt;'),
    '&amp;lt;script&amp;gt;alert(1)&amp;lt;/script&amp;gt;'
  );
});

test('safeQuantity only renders bounded non-negative safe integers', () => {
  assert.equal(core.safeQuantity(2), '2');
  assert.equal(core.safeQuantity(0), '0');
  assert.equal(core.safeQuantity(-1), '—');
  assert.equal(core.safeQuantity(1.5), '—');
  assert.equal(core.safeQuantity('2'), '—');
  assert.equal(core.safeQuantity(10000), '—');
});
