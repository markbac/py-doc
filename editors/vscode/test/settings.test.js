'use strict';

// Settings are techwright.*; one set only under the old name, pydoc.*, still counts.

const { test } = require('node:test');
const assert = require('node:assert');
const { setting } = require('../src/settings');

const fake = (sections) => ({
  workspace: {
    getConfiguration: (section) => {
      const values = sections[section] || {};
      return {
        get: (key, fallback) => (key in values ? values[key] : fallback),
        inspect: (key) => ({ globalValue: values[key] }),
      };
    },
  },
});

test('the new setting is read', () => {
  const vscode = fake({ techwright: { executable: 'new' }, pydoc: { executable: 'old' } });
  assert.strictEqual(setting(vscode, 'executable', 'techwright'), 'new');
});

test('a setting set only under its old name is read', () => {
  assert.strictEqual(setting(fake({ pydoc: { 'watch.port': 9000 } }), 'watch.port', 0), 9000);
});

test('with neither set, the default', () => {
  assert.strictEqual(setting(fake({}), 'watch.followActiveEditor', true), true);
});
