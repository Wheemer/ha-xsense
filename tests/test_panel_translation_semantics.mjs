import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../custom_components/xsense/frontend/recordings-panel.js", import.meta.url), "utf8");
let Panel;
const context = {
  HTMLElement: class {},
  customElements: { define(_name, component) { Panel = component; } },
};
vm.runInNewContext(source + "\n;globalThis.dictionaries = TRANSLATIONS;", context);
const dictionaries = context.dictionaries;
const english = dictionaries.en;
const tokens = (value) => [...value.matchAll(/\{(\w+)\}/g)].map((match) => match[1]).sort();

test("all 38 dictionaries contain the same localized UI and warning keys", () => {
  assert.equal(Object.keys(dictionaries).length, 38);
  for (const key of ["recordingsTitle", "noCachedRecordings", "noClips", "noSdCameras", "staleCache", "refreshFailed"]) {
    assert.ok(Object.hasOwn(english, key), key);
  }
  for (const dictionary of Object.values(dictionaries)) {
    assert.deepEqual(Object.keys(dictionary).sort(), Object.keys(english).sort());
  }
});

for (const [locale, dictionary] of Object.entries(dictionaries)) {
  for (const [key, value] of Object.entries(english)) {
    test(`${locale}.${key}: nonempty and exact placeholder multiplicity`, () => {
      assert.equal(typeof dictionary[key], "string");
      assert.ok(dictionary[key].trim());
      assert.deepEqual(tokens(dictionary[key]), tokens(value));
    });
  }
}

function panel(locale) {
  const instance = Object.create(Panel.prototype);
  instance.language = () => locale;
  return instance;
}

for (const locale of Object.keys(dictionaries)) {
  test(locale + ": warnings retain the specific cause and follow language changes", () => {
    const instance = panel(locale);
    const cause = "DNS_DETAIL_123; request_id=456";
    for (const [prefix, key] of [["Using stale recordings cache: ", "staleCache"],
      ["Could not refresh X-Sense recordings: ", "refreshFailed"]]) {
      assert.equal(instance.messageText(prefix + cause), instance.t(key, {error: cause}));
      assert.ok(instance.messageText(prefix + cause).includes(cause));
    }
    assert.equal(instance.messageText("No X-Sense cameras with SD-card recording support found."),
      instance.t("noSdCameras"));
    assert.equal(instance.messageText("Specific upstream failure 123"), "Specific upstream failure 123");
    const stored = {key: "recordingInUse"};
    assert.equal(instance.messageText(stored), instance.t("recordingInUse"));
    instance.language = () => "de";
    assert.equal(instance.messageText(stored), dictionaries.de.recordingInUse);
  });
  test(locale + ": structured API errors never show object Object", () => {
    const instance = panel(locale);
    assert.equal(instance.apiErrorValue({body:{message:"Specific error 123"}}), "Specific error 123");
    assert.equal(instance.apiErrorValue({error:{message:"Specific error 456"}}), "Specific error 456");
    assert.equal(instance.messageText(instance.apiErrorValue({status:503})),
      instance.t("httpError", {status:503}));
    assert.equal(instance.messageText(instance.apiErrorValue({})), instance.t("unreadableError"));
  });
  test(locale + ": Media Browser and panel captions use the same translations", () => {
    const backend = JSON.parse(readFileSync(new URL(
      "../custom_components/xsense/translations/" + locale + ".json", import.meta.url), "utf8"));
    const names = {
      recordings_title:"recordingsTitle", no_cached_recordings:"noCachedRecordings",
      no_clips:"noClips", no_sd_cameras:"noSdCameras", stale_cache:"staleCache",
      refresh_failed:"refreshFailed", not_configured:"notConfigured",
      no_cameras_found_sentence:"noCamerasFoundSentence",
    };
    for (const [key, value] of Object.entries(backend.config_panel.media)) {
      assert.ok(Object.hasOwn(names, key), key);
      assert.equal(dictionaries[locale][names[key]], value, key);
    }
  });
}

test("regional aliases resolve identically for messages and Video.js controls", () => {
  const instance = Object.create(Panel.prototype);
  for (const [input, expected, video] of [
    ["nb-NO","no","nb"], ["no","no","nb"], ["pt-PT","pt","pt-PT"],
    ["pt_BR","pt-BR","pt-BR"], ["zh-Hant-HK","zh-TW","zh-TW"],
    ["zh_Hans_CN","zh-CN","zh-CN"], ["zh-HK","zh-TW","zh-TW"],
    ["zh-MO","zh-TW","zh-TW"], ["zh-SG","zh-CN","zh-CN"],
    ["de-DE","de","de"], ["xx-YY","en","en"],
  ]) {
    instance._hass = {language:input};
    assert.equal(instance.language(), expected, input);
    assert.equal(instance.playerLanguage(), video, input);
  }
});

test("Hindi t() interpolates offline count and shown/total/state", () => {
  const instance = panel("hi");
  assert.ok(instance.t("offlineCount", { count: 37 }).includes("37"));
  const text = instance.t("recordingsCountStatus", { shown: 13, total: 97, state: "TEST_STATE" });
  for (const value of ["13", "97", "TEST_STATE"]) assert.ok(text.includes(value), text);
  assert.ok(!text.includes("प्लेसहोल्डर"));
});

for (const locale of ["hi", "no"]) {
  test(`${locale} t() interpolates the actual preparation status`, () => {
    const text = panel(locale).t("recordingIsNotReadyStatus", { status: "TEST_PENDING" });
    assert.ok(text.includes("TEST_PENDING"), text);
    assert.doesNotMatch(text, /PLASSHOLDER|प्लेसहोल्डर|\{status\}/);
  });
}

// Only the reviewed audio-specific terms are forbidden, not general recording synonyms.
const videoCases = [
  {
    "locale": "ja",
    "wrong": "録音",
    "right": "録画",
    "keys": [
      "loadingRecordings",
      "newestRecording",
      "noRecordingsReady",
      "preparingRecording",
      "recordingEmpty",
      "recordingIsNotReady",
      "recordingIsNotReadyStatus",
      "recordingsCountStatus",
      "recordingsReady",
      "selectRecordingToPlay",
      "clearAllCache",
      "recordingInUse"
    ]
  },
  {
    "locale": "ko",
    "wrong": "녹음",
    "right": "녹화",
    "keys": [
      "loadingRecordings",
      "newestRecording",
      "noRecordingsForDate",
      "noRecordingsReady",
      "preparingRecording",
      "recordingEmpty",
      "recordingIsNotReady",
      "recordingsCountStatus",
      "recordingsReady",
      "selectRecordingToPlay",
      "clearAllCache",
      "confirmClearAllCache",
      "confirmDeleteClipCache",
      "deleteCachedRecording",
      "recordingInUse"
    ]
  },
  {
    "locale": "zh-CN",
    "wrong": "录音",
    "right": "录像",
    "keys": [
      "loadingRecordings",
      "newestRecording",
      "noRecordingsForDate",
      "noRecordingsReady",
      "preparingRecording",
      "recordingEmpty",
      "recordingIsNotReady",
      "recordingIsNotReadyStatus",
      "recordingsCountStatus",
      "recordingsReady",
      "selectRecordingToPlay",
      "cacheCleared",
      "clearAllCache",
      "confirmClearAllCache",
      "confirmDeleteClipCache",
      "deleteCachedRecording",
      "recordingInUse"
    ]
  },
  {
    "locale": "zh-TW",
    "wrong": "錄音",
    "right": "錄影",
    "keys": [
      "loadingRecordings",
      "newestRecording",
      "noRecordingsForDate",
      "noRecordingsReady",
      "preparingRecording",
      "recordingEmpty",
      "recordingIsNotReady",
      "recordingIsNotReadyStatus",
      "recordingsCountStatus",
      "recordingsReady",
      "selectRecordingToPlay",
      "cacheCleared",
      "clearAllCache",
      "confirmClearAllCache",
      "confirmDeleteClipCache",
      "deleteCachedRecording",
      "recordingInUse"
    ]
  },
  {
    "locale": "el",
    "wrong": "ηχογρ",
    "right": "βιντεοσκοπ",
    "keys": [
      "newestRecording",
      "noRecordingsReady",
      "recordingIsNotReady",
      "recordingsReady",
      "recordingInUse"
    ]
  },
  {
    "locale": "vi",
    "wrong": "ghi âm",
    "right": "video",
    "keys": [
      "newestRecording",
      "preparingRecording",
      "recordingIsNotReady",
      "cacheCleared"
    ]
  }
];
const termForm = (text) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
for (const { locale, wrong, right, keys } of videoCases) {
  for (const key of keys) {
    test(`${locale}.${key} refers to video rather than audio`, () => {
      const text = termForm(dictionaries[locale][key]);
      assert.ok(!text.includes(termForm(wrong)), text);
      assert.ok(text.includes(termForm(right)), text);
    });
  }
}

const cameraTerms = {"cs":"Kamera","fr":"Caméra","hu":"Kamera","lt":"Kamera","ro":"Cameră video","sk":"Kamera","vi":"Camera"};
for (const [locale, term] of Object.entries(cameraTerms)) {
  for (const key of ["camera", "genericCamera"]) {
    test(`${locale}.${key} names a video camera`, () => {
      assert.ok(dictionaries[locale][key].toLowerCase().includes(term.toLowerCase()));
    });
  }
}

test("Arabic cache labels and confirmation describe storage, not hiding", () => {
  for (const key of ["cached", "notCached", "confirmDeleteClipCache"]) {
    assert.ok(dictionaries.ar[key].includes("مؤقت"));
    assert.ok(!dictionaries.ar[key].includes("مخب"));
  }
});

test("connection and cache labels describe the actual state", () => {
  assert.equal(panel("zh-TW").t("online"), "已連線");
  assert.equal(panel("pl").t("offline"), "offline");
  assert.ok(dictionaries.ru.notCached.includes("кэше"));
  assert.ok(!dictionaries.ru.notCached.includes("кэшируется"));
  assert.ok(dictionaries.uk.notCached.includes("кеші"));
  assert.ok(!dictionaries.uk.notCached.includes("кешується"));
});
