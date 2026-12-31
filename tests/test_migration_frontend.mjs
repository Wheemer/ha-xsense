import assert from 'node:assert/strict';
import {readFile, readdir} from 'node:fs/promises';
import test from 'node:test';

globalThis.HTMLElement = class {};
let Panel;
globalThis.customElements = {get: () => undefined, define: (_name, element) => {Panel = element;}};
const source = await readFile(new URL('../custom_components/xsense/frontend/migration-panel.js', import.meta.url), 'utf8');
const {applyPlan, references, exportData, errorText, readRequest, panelElementName, restoreConfirmation} = await import(new URL('../custom_components/xsense/frontend/migration-panel.js', import.meta.url));
const {BACKUP_TRANSLATIONS} = await import(new URL('../custom_components/xsense/frontend/migration-localize.js', import.meta.url));
const {backupLanguage, backupText, backupMessage} = await import(new URL('../custom_components/xsense/frontend/migration-language.js', import.meta.url));

test('upgrade replays an early hass property once and accepts later updates', () => {
  const panel = new Panel();
  const first = {language:'en'};
  Object.defineProperty(panel, 'hass', {value:first, writable:true, configurable:true});
  panel.isConnected = true;
  let starts = 0;
  panel.initialize = () => {starts++;};
  panel.connectedCallback();
  assert.equal(Object.hasOwn(panel, 'hass'), false);
  assert.equal(panel._hass, first);
  assert.equal(starts, 1);
  const second = {language:'de'};
  panel.hass = second;
  panel.connectedCallback();
  assert.equal(panel._hass, second);
  assert.equal(starts, 1);
});

test('late own-property hass before scheduled microtask still starts', async () => {
  const panel = new Panel();
  panel.isConnected = true;
  let starts = 0;
  panel.initialize = () => {starts++;};
  panel.connectedCallback();
  Object.defineProperty(panel, 'hass', {value: {language: 'en'}, configurable: true, writable: true});
  await new Promise(resolve => queueMicrotask(resolve));
  assert.equal(starts, 1);
});

test('undefined early hass does not start initialization before real state arrives', () => {
  const panel = new Panel();
  Object.defineProperty(panel, 'hass', {value:undefined, writable:true, configurable:true});
  panel.isConnected = true;
  let starts = 0;
  panel.initialize = () => {starts++;};
  panel.connectedCallback();
  assert.equal(starts, 0);
  panel.hass = {language:'en'};
  assert.equal(starts, 1);
});

test('all backend locales have complete backup catalogs with unchanged placeholders', async () => {
  const files = await readdir(new URL('../custom_components/xsense/translations/', import.meta.url));
  const locales = files.filter(name => name.endsWith('.json')).map(name => name.slice(0, -5));
  const keys = Object.keys(BACKUP_TRANSLATIONS.en).sort();
  const placeholders = text => [...text.matchAll(/\{\w+\}/g)].map(match => match[0]).sort();
  assert.equal(locales.length, 41);
  assert.equal(Object.keys(BACKUP_TRANSLATIONS).length, 38);
  for (const locale of locales) {
    const catalog = BACKUP_TRANSLATIONS[backupLanguage({language:locale})];
    assert.deepEqual(Object.keys(catalog).sort(), keys, locale);
    for (const key of keys) {
      assert.ok(catalog[key].trim(), `${locale}: ${key}`);
      assert.deepEqual(placeholders(catalog[key]), placeholders(key), `${locale}: ${key}`);
      assert.doesNotMatch(catalog[key], /ZXQ|\{9\d{3}\}/);
      if (locale !== 'en' && key.length > 40) assert.notEqual(catalog[key], key, `${locale}: untranslated prose`);
    }
  }
});

test('backup uses the HA user language, with locale fallback and regional aliases', () => {
  for (const [raw, expected] of [['de-DE','de'], ['pt_BR','pt-BR'], ['nb-NO','no'],
    ['zh-Hans','zh-CN'], ['zh-Hant-HK','zh-TW'], ['zh-HK','zh-TW'], ['xx-ZZ','en']]) {
    assert.equal(backupLanguage({language:raw, locale:{language:'fr'}}), expected);
  }
  assert.equal(backupLanguage({locale:{language:'nl'}}), 'nl');
  assert.equal(backupText({language:'de',locale:{language:'en'}}, 'Restore backup'), BACKUP_TRANSLATIONS.de['Restore backup']);
});

test('localized confirmations and errors preserve entity IDs and technical details', async () => {
  for (const locale of Object.keys(BACKUP_TRANSLATIONS)) {
    const hass = {language:locale};
    const id = 'alarm_control_panel.private_name';
    const text = restoreConfirmation({unprovided_entities:[id]}, hass);
    assert.ok(text.includes(id));
    assert.ok(text.includes(backupText(hass, 'Not currently provided:')));
    const missing = errorText({body:{message:`Entity not discovered yet: ${id}`}}, hass);
    assert.equal(missing, backupText(hass, 'Entity not discovered yet: {value0}', {value0:id}));
    assert.equal(errorText(new Error('Unknown upstream detail 123'), hass), 'Unknown upstream detail 123');
    let failure;
    try { await readRequest(() => {throw {body:{message:'This backup belongs to a different X-Sense account'}};}, 'Checking backup'); }
    catch(error) { failure = error; }
    assert.equal(errorText(failure, hass), `${backupText(hass, 'Checking backup')}: ${backupText(hass, 'This backup belongs to a different X-Sense account')}`);
  }
});

test('every variable error template is localized without changing its identifiers', () => {
  for (const source of Object.keys(BACKUP_TRANSLATIONS.en).filter(text => /\{\w+\}/.test(text))) {
    const params = Object.fromEntries([...source.matchAll(/\{(\w+)\}/g)].map(match => [match[1], 'sample_id']));
    const message = source.replace(/\{(\w+)\}/g, (_match, name) => params[name]);
    for (const locale of Object.keys(BACKUP_TRANSLATIONS)) {
      assert.equal(backupMessage({language:locale}, message), backupText({language:locale}, source, params), `${locale}: ${source}`);
    }
  }
});

test('rollback errors follow language changes and retain the underlying failure', async () => {
  const f = fixture();
  let failure;
  try { await applyPlan(f.hass, f.plan, async () => {throw new Error('This backup belongs to a different X-Sense account');}); }
  catch(error) { failure = error; }
  for (const language of Object.keys(BACKUP_TRANSLATIONS)) {
    const text = errorText(failure, {language});
    assert.ok(text.includes(backupText({language}, 'This backup belongs to a different X-Sense account')));
    assert.ok(text.includes(backupText({language}, 'Acknowledged registry and automation changes rolled back.')));
    assert.ok(text.includes(backupText({language}, 'The failed request may have reached Home Assistant. Check its state before retrying.')));
  }
});

test('identifiers that look like UI labels are never translated', () => {
  const hass = {language:'de'};
  for (const id of ['Export', 'Restore backup', 'export entity identity']) {
    assert.equal(backupMessage(hass, `Automation ${id} changed since export. Import stopped.`),
      backupText(hass, 'Automation {id} changed since export. Import stopped.', {id}));
  }
  assert.equal(backupMessage(hass, 'Missing or ambiguous export entity identity'),
    backupText(hass, 'Missing or ambiguous {value0}', {value0:backupText(hass, 'export entity identity')}));
});

test('unprovided entities are named explicitly and never presented as live controls', () => {
  const text = restoreConfirmation({unprovided_entities:['alarm_control_panel.retired', 'sensor.old']});
  assert.match(text, /alarm_control_panel\.retired\nsensor\.old/);
  assert.match(text, /remain unavailable/);
  assert.match(text, /does not restore sensor readings or alarm controls/);
});

test('preview-only unprovided records cannot be applied directly', async () => {
  const f = fixture();
  f.plan.unprovided_entities = ['sensor.old'];
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {}), /Confirm and prepare/);
  assert.deepEqual(f.writes, []);
});

test('cancelling preservation makes no registry or settings changes', async () => {
  const fresh = {unprovided_entities:['sensor.old'], operations:[], automations:[]};
  const calls = [];
  globalThis.confirm = text => {assert.match(text, /sensor\.old/); return false;};
  const panel = {entry:'account', source:{}, plan:fresh, status:()=>{},
    _hass:{callApi:async (_method, _path, body) => {calls.push(body.action); return fresh;}}};
  await Panel.prototype.apply.call(panel);
  assert.deepEqual(calls, ['preview']);
});

test('changed pending entities require a new preview rather than implicit consent', async () => {
  globalThis.confirm = () => assert.fail('changed preview must not ask to restore');
  const panel = {entry:'account', source:{}, plan:{unprovided_entities:['sensor.old']},
    _hass:{callApi:async () => ({unprovided_entities:['sensor.new']})}};
  await assert.rejects(Panel.prototype.apply.call(panel), /Check import again/);
  assert.equal(panel.plan, null);
});

test('confirmed unavailable identities reach restore preparation explicitly', async () => {
  const fresh = {unprovided_entities:['sensor.old'], operations:[], automations:[]};
  const calls = [];
  globalThis.confirm = () => true;
  const panel = {entry:'account', source:{}, plan:fresh, status:()=>{},
    _hass:{callApi:async (_method, _path, body) => {
      calls.push(body);
      return body.action === 'preview' ? fresh : {operations:[], automations:[]};
    }}};
  await Panel.prototype.apply.call(panel);
  assert.deepEqual(calls.map(body => body.action), ['preview', 'restore_plan', 'settings']);
  assert.deepEqual(calls[1].preserve_unprovided, ['sensor.old']);
  assert.equal(panel.plan, null);
});

test('destination panel identity cannot reuse the legacy exporter or another release', () => {
  assert.equal(panelElementName('https://ha.test/migration-panel.js?v=1.7.3-1'), 'xsense-backup-panel-1-7-3-1');
  assert.equal(panelElementName('https://ha.test/migration-panel.js?v=1.7.3-2'), 'xsense-backup-panel-1-7-3-2');
  assert.equal(panelElementName('https://ha.test/migration-panel.js'), 'xsense-backup-panel');
});

function fixture() {
  let config = {triggers: [{device_id: 'old'}]};
  const writes = [];
  return {
    get config() {return config;}, writes,
    plan: {operations:[{apply:{type:'apply'},undo:{type:'undo'}}], automations:[
      {id:'a', before:structuredClone(config), after:{triggers:[{device_id:'new'}]}}
    ]},
    hass: {callWS:async value => writes.push(value.type), callApi:async (method, path, value) => {
      if (method === 'GET') return structuredClone(config);
      config = structuredClone(value);
    }},
  };
}
test('preview-only legacy plan cannot be executed', async () => {
  const f = fixture();
  f.plan.legacy_alarm_entities = ['alarm_control_panel.base'];
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {}), /Prepare the legacy/);
  assert.deepEqual(f.writes, []);
});
test('created legacy registry entry is removed when automation preflight fails', async () => {
  const f = fixture();
  f.plan.created_entities = ['alarm_control_panel.base'];
  f.plan.automations[0].before = {};
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {}), /changed since export/);
  assert.deepEqual(f.writes, ['config/entity_registry/remove']);
});
test('created legacy registry entry is removed after failed restore rollback', async () => {
  const f = fixture();
  f.plan.created_entities = ['alarm_control_panel.base'];
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {throw Error('settings failed');}), /rolled back/);
  assert.deepEqual(f.writes, ['apply', 'undo', 'config/entity_registry/remove']);
});
test('registry restore and automation device remapping complete before settings', async () => {
  const f = fixture();
  await applyPlan(f.hass, f.plan, async () => {
    assert.deepEqual(f.config, f.plan.automations[0].after);
    assert.deepEqual(f.writes, ['apply']);
  });
});
test('restore completion message gives verification steps and says no restart is required', () => {
  assert.match(source, /X-Sense restore complete\. Check that your devices, entity IDs, settings, and automations are present and working\. Keep the backup file until you have verified everything\. No Home Assistant restart is required\./);
});
test('changed automation blocks import before registry edits', async () => {
  const f = fixture();
  f.plan.automations[0].before = {};
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {}), /changed since export/);
  assert.deepEqual(f.writes, []);
});
test('failed settings restore rolls back automations and registry changes', async () => {
  const f = fixture();
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {throw Error('settings failed');}), /rolled back/);
  assert.deepEqual(f.config, f.plan.automations[0].before);
  assert.deepEqual(f.writes, ['apply','undo']);
});
test('rollback failures are reported instead of claiming restoration', async () => {
  const f = fixture();
  f.hass.callWS = async value => {if(value.type === 'undo') throw Error('unavailable');};
  await assert.rejects(applyPlan(f.hass, f.plan, async () => {throw Error('failed');}), /rollback incomplete/);
});
test('nested blueprint and template references are included in exports', () => {
  assert.equal(references({use_blueprint:{input:{sensor:'old'}}}, ['old']), true);
  assert.equal(references("{{device_attr('old', 'name')}}", ['old']), true);
});
test('retry accepts an automation already remapped by an interrupted import', async () => {
  const f = fixture();
  await f.hass.callApi('POST', '', f.plan.automations[0].after);
  await applyPlan(f.hass, f.plan, async () => {});
  assert.deepEqual(f.config, f.plan.automations[0].after);
});
test('version 2 YAML metadata survives export without extra registry requests', async () => {
  let reads = 0;
  const hass = {states:Object.fromEntries(Array.from({length:400},(_,i)=>['automation.'+i,{}])),
    callWS:()=>assert.fail('must not fetch full registry'),
    callApi:async(method,path)=>{reads++;assert.equal(method,'GET');assert.match(path,/xsense\/migration/);
      return {format:'xsense-migration',version:2,devices:[{}],entities:[{}],automations:[{id:'disabled'}],yaml_automations:[{alias:'Package',entity_id:'sensor.saved'}]};}};
  const exported = await exportData(hass,'account');
  assert.equal(exported.automations[0].id,'disabled');
  assert.equal(exported.version,2);
  assert.deepEqual(exported.yaml_automations,[{alias:'Package',entity_id:'sensor.saved'}]);
  assert.equal(reads,1);
});
test('unchanged IDs do not hide a deleted automation during import', async () => {
  const f=fixture();
  f.plan.automations[0].after=structuredClone(f.plan.automations[0].before);
  f.hass.callApi=async()=>{throw Error('not found');};
  await assert.rejects(applyPlan(f.hass,f.plan,async()=>{}),/not found/);
  assert.deepEqual(f.writes,[]);
});

test('export and preview preserve account metadata and the selected entry', async () => {
  for (const version of [1, 2]) {
    const backup = {format:'xsense-migration', version, instance:'unchanged-ha',
      account:'saved-account-identifier', legacy_account:'saved-legacy-identifier',
      devices:[], entities:[], automations:[]};
    const requests = [];
    const hass = {callApi:async (method, path, body) => {
      requests.push({method, path, body});
      return method === 'GET' ? structuredClone(backup) : {automations:[]};
    }};
    const selected = 'second account/id';
    const saved = JSON.parse(JSON.stringify(await exportData(hass, selected)));
    assert.equal(requests[0].path, `xsense/migration?entry_id=${encodeURIComponent(selected)}`);
    for (const key of ['account','legacy_account','instance','version']) {
      assert.deepEqual(saved[key], backup[key]);
    }
    const panel = new Panel();
    panel._hass = hass;
    panel.selectedEntry = selected;
    panel.status = () => {};
    panel.shadowRoot = {getElementById:id => {
      assert.equal(id, 'file');
      return {files:[{size:100, text:async () => JSON.stringify(saved)}]};
    }};
    await panel.preview();
    assert.equal(requests[1].body.entry_id, selected);
    assert.deepEqual(requests[1].body.source, saved);
  }
});
test('Home Assistant plain-object errors retain their actual message', async () => {
  const failure={status_code:404,body:{message:'Resource not found'}};
  assert.equal(errorText(failure),'Resource not found');
  assert.equal(errorText({code:'not_found',message:'Entity not found'}),'Entity not found');
  await assert.rejects(exportData({callApi:async()=>{throw failure;}},'a'),/Reading X-Sense backup: Resource not found/);
  assert.doesNotMatch(errorText({}),/object Object/);
});
test('stalled read times out and incomplete exports are rejected', async () => {
  await assert.rejects(readRequest(()=>new Promise(()=>{}),'Reading backup',5),/timed out/);
  await assert.rejects(exportData({callApi:async()=>({format:'xsense-migration',devices:[],entities:[]})},'a'),/incomplete/);
});
test('a lost reply never claims that the failed operation was rolled back', async()=>{
  const f=fixture();
  f.hass.callWS=async()=>{throw Error('connection lost');};
  await assert.rejects(applyPlan(f.hass,f.plan,async()=>{}),/failed request may have reached Home Assistant/);
});
