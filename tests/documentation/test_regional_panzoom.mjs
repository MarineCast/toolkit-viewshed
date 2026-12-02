import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MapView } from '../../docs/assets/examples/regional-panzoom.mjs';

test('zoom preserves the geographic point under the pointer', () => {
  const view = new MapView(960, 920);
  view.zoomAt(4, 250, 300);
  assert.equal((250 - view.x) / view.zoom, 250);
  assert.equal((300 - view.y) / view.zoom, 300);
  view.move(-100, -200);
  const before = [(400 - view.x) / view.zoom, (500 - view.y) / view.zoom];
  view.zoomAt(1.5, 400, 500);
  assert.deepEqual([(400 - view.x) / view.zoom, (500 - view.y) / view.zoom], before);
});

test('panning stays within the map, and fit view cannot drift', () => {
  const view = new MapView(480, 670);
  view.move(100, -200);
  assert.equal(view.x, 0); assert.equal(view.y, 0);
  view.zoomAt(4);
  view.move(1e6, -1e6);
  assert.equal(view.x, 0); assert.equal(view.y, -2010);
  view.move(-1e6, 1e6);
  assert.equal(view.x, -1440); assert.equal(view.y, 0);
});

test('zoom limits and reset retain the complete native extent', () => {
  const view = new MapView(960, 920);
  view.zoomAt(100);
  assert.equal(view.zoom, 32);
  view.zoomAt(0.001);
  assert.equal(view.zoom, 1); assert.equal(view.x, 0); assert.equal(view.y, 0);
  view.zoomAt(8); view.move(50, 50); view.reset();
  assert.deepEqual([view.x, view.y, view.zoom], [0, 0, 1]);
});
