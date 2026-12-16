import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

globalThis.HTMLElement = class {};
const source = await readFile(new URL('../custom_components/xsense/frontend/migration-panel.js', import.meta.url), 'utf8');
const {applyPlan, references, exportData, errorText, readRequest, panelElementName} = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);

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
test('export is one request even with hundreds of stale automation states', async () => {
  let reads = 0;
  const hass = {states:Object.fromEntries(Array.from({length:400},(_,i)=>['automation.'+i,{}])),
    callWS:()=>assert.fail('must not fetch full registry'),
    callApi:async(method,path)=>{reads++;assert.equal(method,'GET');assert.match(path,/xsense\/migration/);
      return {format:'xsense-migration',devices:[{}],entities:[{}],automations:[{id:'disabled'}]};}};
  const exported = await exportData(hass,'account');
  assert.equal(exported.automations[0].id,'disabled');
  assert.equal(reads,1);
});
test('unchanged IDs do not hide a deleted automation during import', async () => {
  const f=fixture();
  f.plan.automations[0].after=structuredClone(f.plan.automations[0].before);
  f.hass.callApi=async()=>{throw Error('not found');};
  await assert.rejects(applyPlan(f.hass,f.plan,async()=>{}),/not found/);
  assert.deepEqual(f.writes,[]);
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
