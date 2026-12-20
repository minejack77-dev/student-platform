import assert from 'node:assert/strict';
import test from 'node:test';
import ru from '../src/i18n/messages/ru.js';
import en from '../src/i18n/messages/en.js';
import { ruUx, enUx } from '../src/i18n/messages/ux.js';
import { ruWorkstation, enWorkstation } from '../src/i18n/messages/workstation.js';
import { ruMaterialsFlow, enMaterialsFlow } from '../src/i18n/messages/materialsFlow.js';
import { ruGuide, enGuide } from '../src/i18n/messages/interfaceGuide.js';
import { ruAnalytics, enAnalytics } from '../src/i18n/messages/analytics.js';

function flatten(dictionary, prefix = '') {
  return Object.fromEntries(Object.entries(dictionary).flatMap(([key, value]) =>
    typeof value === 'string'
      ? [[prefix + key, value]]
      : Object.entries(flatten(value, prefix + key + '.'))
  ));
}
const russian = flatten({ ...ru, ux: ruUx, workstation: ruWorkstation, materialsFlow: ruMaterialsFlow, guide: ruGuide, analytics: ruAnalytics });
const english = flatten({ ...en, ux: enUx, workstation: enWorkstation, materialsFlow: enMaterialsFlow, guide: enGuide, analytics: enAnalytics });
const placeholders = text => Array.from(text.matchAll(/\{(\w+)\}/g), match => match[1]).sort();

test('Russian and English expose the same nonempty UI messages and placeholders', () => {
  assert.deepEqual(Object.keys(russian).sort(), Object.keys(english).sort());
  for (const key of Object.keys(russian)) {
    assert.ok(russian[key].trim() && english[key].trim(), key);
    assert.deepEqual(placeholders(russian[key]), placeholders(english[key]), key);
  }
});
