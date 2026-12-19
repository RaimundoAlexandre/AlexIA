const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const app = fs.readFileSync(path.join(__dirname, '../frontend/assets/app.js'), 'utf8');
const start = app.indexOf('// A recuperação consulta somente o histórico; nunca repete um POST.');
const end = app.indexOf('\nasync function sendMessage(', start);
assert.ok(start >= 0 && end > start);
const ctx = vm.createContext({});
vm.runInContext(app.slice(start, end), ctx);
const { classifyReplyRecovery: classify, recoverReplyFromHistory: recover } = ctx;
const user = (id, status, content = 'Pergunta') => ({id, role:'user', generation_status:status, content});
const assistant = id => ({id, role:'assistant', generation_status:'completed'});
const lookup = {afterId:10, content:'Pergunta'};

test('completed reply must have an adjacent persisted assistant', () => {
  assert.equal(classify([user(11,'completed'), assistant(12)], lookup), 'completed');
  assert.equal(classify([user(11,'completed'), user(12,'completed','Outra'), assistant(13)], lookup), 'unknown');
  assert.equal(classify([user(11,'completed')], lookup), 'unknown');
});
test('pending and failed are distinct', () => {
  assert.equal(classify([user(11,'pending')], lookup), 'pending');
  assert.equal(classify([user(11,'failed')], lookup), 'failed');
});
test('old messages, ambiguous matches and malformed history are not confirmation', () => {
  assert.equal(classify([user(10,'completed'), assistant(12)], lookup), 'unknown');
  assert.equal(classify([user(11,'completed'), assistant(12), user(13,'pending')], lookup), 'unknown');
  assert.equal(classify(null, lookup), 'unknown');
  assert.equal(classify([user(11,'completed','Outra'), assistant(12)], lookup), 'unknown');
});
test('retry uses the original ID, never equal content alone', () => {
  assert.equal(classify([user(11,'failed'), user(13,'completed'), assistant(14)], {messageId:11}), 'failed');
  assert.equal(classify([user(13,'completed'), assistant(14)], {messageId:11}), 'unknown');
});
test('bounded reads recover a reply that commits during polling', async () => {
  let calls = 0; const delays = [];
  const result = await recover(1, lookup, {available:()=>true, wait:async ms=>delays.push(ms),
    read:async()=>({messages: ++calls < 3 ? [user(11,'pending')] : [user(11,'completed'), assistant(12)]})});
  assert.equal(result,'completed'); assert.equal(calls,3); assert.deepEqual(delays,[250,500]);
});
test('network errors do not authorize a resend and reads remain bounded', async () => {
  let calls=0;
  const result=await recover(1,lookup,{available:()=>true,wait:async()=>{},read:async()=>{calls++;throw Error('offline')}});
  assert.equal(result,'unknown'); assert.equal(calls,4);
});
test('navigation or loss of session stops polling before another read', async () => {
  let enabled=true,calls=0;
  const result=await recover(1,lookup,{available:()=>enabled,wait:async()=>{enabled=false},read:async()=>{calls++;return {messages:[user(11,'pending')]}}});
  assert.equal(result,'pending'); assert.equal(calls,1);
});
test('known failure is returned without polling again', async () => {
  let calls=0;
  const result=await recover(1,lookup,{available:()=>true,wait:async()=>{},read:async()=>{calls++;return {messages:[user(11,'failed')]}}});
  assert.equal(result,'failed'); assert.equal(calls,1);
});

test('pending status is followed until terminal state without resubmission', async () => {
  let reads = 0; const delays = [];
  const result = await ctx.pollPendingStatus(async () => ({status: ++reads < 4 ? 'pending' : 'completed'}),
    () => true, async ms => delays.push(ms), 5);
  assert.equal(result, 'completed');
  assert.equal(reads, 4);
  assert.deepEqual(delays, [2000, 2000, 2000]);
});
test('pending status stops after navigation and temporary failures remain bounded', async () => {
  let active = true; let reads = 0;
  const result = await ctx.pollPendingStatus(async () => { reads++; throw Error('offline'); },
    () => active, async () => { active = false; }, 5);
  assert.equal(result, 'cancelled');
  assert.equal(reads, 1);
  assert.equal(await ctx.pollPendingStatus(async () => ({status:'pending'}), () => true, async()=>{}, 2), 'pending');
});
