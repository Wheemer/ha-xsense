import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

globalThis.HTMLElement = class {};
const source = await readFile(new URL('../custom_components/xsense/frontend/migration-panel.js', import.meta.url), 'utf8');
const {applyPlan, references, collectAutomations} = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);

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
test('registry restore and automation device remapping complete before settings', async () => {
  const f = fixture();
  await applyPlan(f.hass, f.plan, async () => {
    assert.deepEqual(f.config, f.plan.automations[0].after);
    assert.deepEqual(f.writes, ['apply']);
  });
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
test('export includes disabled registry-only automations and deduplicates loaded ones', async () => {
  const reads = [];
  const hass = {states:{'automation.loaded':{entity_id:'automation.loaded',attributes:{id:'a'}}},
    callWS:async()=>[
      {entity_id:'automation.loaded',unique_id:'a'},
      {entity_id:'automation.disabled',unique_id:'b',disabled_by:'user'},
      {entity_id:'sensor.unrelated',unique_id:'sensor'}],
    callApi:async(method,path)=>{reads.push(path);return {triggers:[{device_id:'old'}]};}};
  const exported = await collectAutomations(hass,['old']);
  assert.deepEqual(exported.map(item=>item.id),['a','b']);
  assert.equal(reads.length,2);
});
test('unchanged IDs do not hide a deleted automation during import', async () => {
  const f=fixture();
  f.plan.automations[0].after=structuredClone(f.plan.automations[0].before);
  f.hass.callApi=async()=>{throw Error('not found');};
  await assert.rejects(applyPlan(f.hass,f.plan,async()=>{}),/not found/);
  assert.deepEqual(f.writes,[]);
});
test('unrelated package automations do not prevent export', async () => {
  const hass={states:{},callApi:async()=>{throw Error('not found');},
    callWS:async request=>request.type==='config/entity_registry/list'
      ? [{entity_id:'automation.package',unique_id:'p'}]
      : {config:{actions:[{target:{entity_id:'light.kitchen'}}]}}};
  assert.deepEqual(await collectAutomations(hass,['old']),[]);
  hass.callWS=async request=>request.type==='config/entity_registry/list'
    ? [{entity_id:'automation.package',unique_id:'p'}] : {config:{triggers:[{device_id:'old'}]}};
  await assert.rejects(collectAutomations(hass,['old']),/YAML\/package-managed/);
});
test('a lost reply never claims that the failed operation was rolled back', async()=>{
  const f=fixture();
  f.hass.callWS=async()=>{throw Error('connection lost');};
  await assert.rejects(applyPlan(f.hass,f.plan,async()=>{}),/failed request may have reached Home Assistant/);
});
