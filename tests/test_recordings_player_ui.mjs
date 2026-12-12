import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../custom_components/xsense/frontend/recordings-player.js", import.meta.url), "utf8");
const context = { window: {} };
vm.runInNewContext(source, context);
const ui = context.window.XSensePlaybackUI;
const clip = (start, end, serial = "cam") => ({ entry_id: "entry", serial, start, end, playback_url: "/play" });

test("timeline sorts without mutating the catalog and excludes invalid intervals", () => {
  const clips = [clip(50, 60), clip(10, 20), clip(30, 30), clip(NaN, 5)];
  assert.deepEqual(Array.from(ui.orderedClips(clips), item => item.start), [10, 50]);
  assert.equal(clips[0].start, 50);
});

test("timeline gaps never invent recording data or seek into the next clip", () => {
  const clips = [clip(10, 20), clip(50, 60)];
  assert.equal(ui.clipAt(clips, 15), clips[0]);
  assert.equal(ui.clipAt(clips, 20), null);
  assert.equal(ui.clipAt(clips, 40), null);
  assert.equal(ui.clipAt(clips, 50), clips[1]);
});

test("automatic next skips gaps, respects ordering, and stops at the end", () => {
  const first = clip(10, 20), second = clip(50, 60), third = clip(80, 90);
  const clips = [third, second, first];
  assert.equal(ui.nextClip(clips, first), second);
  assert.equal(ui.nextClip(clips, second), third);
  assert.equal(ui.nextClip(clips, third), null);
  assert.equal(ui.nextClip(clips, clip(100, 110)), null);
});

test("automatic next never switches cameras or repeats duplicate catalog entries", () => {
  const first = clip(10, 20), second = clip(50, 60);
  assert.equal(ui.nextClip([first, { ...first }, clip(30, 40, "other-camera"), second], first), second);
});

test("all panel locales have translated timeline, zoom and feedback labels", () => {
  const panel = readFileSync(new URL("../custom_components/xsense/frontend/recordings-panel.js", import.meta.url), "utf8");
  const locales = [...panel.matchAll(/^  "([\w-]+)": \{/gm)].map(match => match[1]);
  assert.equal(locales.length, 38);
  for (const locale of locales) for (const key of ["timeline", "recorded", "gap", "zoomIn", "zoomOut", "reset", "waiting", "tap"]) {
    assert.ok(ui.label(locale, key).trim().length > 0);
    assert.notEqual(ui.label(locale, key), key);
    if (locale !== "en") assert.notEqual(ui.label(locale, key), ui.label("en", key));
  }
});
