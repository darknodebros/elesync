"""Run the shipped worker against synthetic fetch and cache events."""

import shutil
import subprocess
import unittest
from pathlib import Path

WORKER = Path(__file__).resolve().parents[1] / "elesync/static/service-worker.js"

SCRIPT = r"""
const assert = require('node:assert/strict');
const origin = 'https://vault.example';
const handlers = {};
global.self = {location: {origin}, addEventListener: (k, fn) => handlers[k] = fn,
               skipWaiting() {}, clients: {claim() {}}};
const stored = new Map();
const cache = {
  async addAll(paths) { for (const path of paths) stored.set(path, 'offline'); },
  async put(key, value) { stored.set(key.url || key, value); },
  async match(key) { return stored.get(new URL(key.url).pathname); },
};
global.caches = {open: async () => cache};
require(process.argv[1]);
async function dispatch(type, path, method = 'GET') {
  const pending = [];
  let result;
  handlers[type]({request: {url: new URL(path, origin).href, method},
                  waitUntil(p) {pending.push(p)}, respondWith(p) {result = p}});
  const response = await result;
  await Promise.all(pending);
  return response;
}
(async () => {
  global.fetch = async () => { throw Error('offline'); };
  await dispatch('install', '/');
  assert.equal(stored.has('/'), false);
  assert.equal(await dispatch('fetch', '/static/dashboard-connect.js'), 'offline');
  for (const path of ['/api/vault', '/oauth/authorize', '/?code=test',
                      'https://other.example/static/dashboard-connect.js']) {
    assert.equal(await dispatch('fetch', path), undefined);
  }
  assert.equal(await dispatch('fetch', '/', 'POST'), undefined);
  global.fetch = async () => ({ok: true, headers: {get: () => 'private, no-store'}});
  await dispatch('fetch', '/');
  assert.equal(stored.has(origin + '/'), false);
})().catch(error => {console.error(error); process.exitCode = 1;});
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class TestServiceWorker(unittest.TestCase):
    def test_offline_assets_and_private_requests(self):
        subprocess.run(["node", "-e", SCRIPT, str(WORKER)], check=True, timeout=15)
