import { spawn, spawnSync } from 'node:child_process';
import { mkdir, mkdtemp, writeFile, readFile } from 'node:fs/promises';
import { homedir, tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { performance } from 'node:perf_hooks';

const here = await mkdtemp(join(tmpdir(), 'adt-pi-benchmark-'));
const bundled = dirname(fileURLToPath(import.meta.url));
const piLauncher = process.env.PI_BENCH_LAUNCHER || join(bundled, 'launcher.ts');
const codex = process.env.PI_BENCH_CODEX;
const agy = process.env.PI_BENCH_AGY;
const account = process.env.PI_BENCH_ACCOUNT;
const piRoot = process.env.AGENT_LAUNCHER_PI_ROOT;
const model = process.env.PI_BENCH_MODEL || 'gpt-6.2-sol';
const agyModel = process.env.PI_BENCH_AGY_MODEL || 'gemini-4-neon-high';
if (!account || !piRoot || !codex || !agy) {
  throw new Error('Set PI_BENCH_ACCOUNT, AGENT_LAUNCHER_PI_ROOT, PI_BENCH_CODEX and PI_BENCH_AGY before running.');
}
const tasks = [
  {
    name: 'retry-policy',
    request: 'Fix retry.mjs. retryDelay(attempt, options) returns null after maxAttempts or if not transient. Attempts are 1-based. Valid retry uses min(capMs, baseMs * 2 ** (attempt - 1)), but a valid nonnegative numeric retryAfterMs takes precedence and is capped. Invalid attempts (noninteger, <1, non-number) throw RangeError. Defaults are baseMs 100, capMs 1000, maxAttempts 4, transient true. Add a targeted test and run node --test. Keep the export. Edit only this scratch project.',
    fixture: ['retry.mjs', 'export function retryDelay(attempt, {baseMs=100,capMs=1000,maxAttempts=4,transient=true,retryAfterMs}={}) { if (attempt > maxAttempts) return null; return retryAfterMs || baseMs * 2 ** attempt; }\n'],
    tests: `import {retryDelay as f} from './retry.mjs'; import assert from 'node:assert/strict';
assert.equal(f(1),100); assert.equal(f(4),800); assert.equal(f(5),null); assert.equal(f(1,{transient:false}),null);
assert.equal(f(4,{capMs:500}),500); assert.equal(f(1,{retryAfterMs:0}),0); assert.equal(f(1,{retryAfterMs:9999}),1000);
for (const x of [-1,0,1.2,'1',Infinity]) assert.throws(()=>f(x),RangeError);
for (const x of [-1,Infinity,'30',NaN]) assert.equal(f(1,{retryAfterMs:x}),100);`,
  },
  {
    name: 'session-index',
    request: 'Fix history.mjs. newestSessions(lines, limit=20) accepts iterable JSONL strings. Skip malformed JSON and invalid rows. Valid rows have a nonempty string id, nonblank string title, and a parseable ISO timestamp in updatedAt. Keep the newest record per id, using the later row on exact timestamp ties, and return sorted by newest first, with id ascending for ties. Preserve the original row fields. Nonpositive or non-integer limits return an empty array. Add a targeted test and run node --test. Edit only this scratch project.',
    fixture: ['history.mjs', "export function newestSessions(lines, limit=20) {return [...lines].map(JSON.parse).slice(0,limit);}\n"],
    tests: `import {newestSessions as f} from './history.mjs'; import assert from 'node:assert/strict';
const row = (id,title,day) => ({id,title,updatedAt:'2026-12-0'+day+'T00:00:00.000Z',marker:42});
const input = [row('b','b',3),row('a','old',1),row('a','first',3),row('a','last',3),row('c',' ',4),row('','bad',5),row('z','z',2)].map(JSON.stringify);
input.splice(1,0,'garbage', 'null', '{}');
assert.deepEqual(f(input,2),[row('a','last',3),row('b','b',3)]); assert.equal(f(input).length,3);
for (const limit of [0,-1,1.5,'2']) assert.deepEqual(f(input,limit),[]);`,
  },
];
const agents = [
  {name:'Pi', model:model + ' high', cmd:process.execPath, args:(p) => [piLauncher,'pi','-b','--account',account,'--on-limit','off','--','--model','openai-codex/' + model,'--thinking','high','--mode','json','--no-session',p], env:process.env},
  {name:'Codex', model:model + ' high', cmd:codex, args:(p) => ['exec','--json','--skip-git-repo-check','--dangerously-bypass-approvals-and-sandbox','-m',model,'-c','model_reasoning_effort="high"',p], env:{...process.env,CODEX_HOME:process.env.PI_BENCH_CODEX_HOME || process.env.CODEX_HOME || join(homedir(),'.codex')}},
  {name:'Antigravity', model:agyModel, cmd:agy, args:(p) => ['--no-server','--dangerously-skip-permissions','--model',agyModel,'--output-format','stream-json','--print',p],env:process.env},
];
const active = agents;
function tokensFor(agent, rows) {
  if(agent==='Codex') return rows.findLast(r=>r.type==='turn.completed')?.usage;
  if(agent==='Pi') {
    const assistants = rows.filter(r=>r.type==='message_end' && r.message?.role==='assistant');
    if(!assistants.length) return undefined;
    return assistants.reduce((a,{message:{usage={}}})=>({
      input_tokens:a.input_tokens+(usage.input??0),output_tokens:a.output_tokens+(usage.output??0),
      cached_input_tokens:a.cached_input_tokens+(usage.cacheRead??0),cache_write_tokens:a.cache_write_tokens+(usage.cacheWrite??0),
    }),{input_tokens:0,output_tokens:0,cached_input_tokens:0,cache_write_tokens:0});
  }
  return rows.findLast(r=>r.event==='result')?.result?.usage;
}
async function attempt(agent, task) {
  const id = agent.name+'-'+task.name;
  const cwd = join(here,'bench',id);
  await mkdir(cwd,{recursive:true});
  await writeFile(join(cwd,task.fixture[0]),task.fixture[1]);
  const start=performance.now();
  let firstActivity;
  let stdout='',stderr='';
  const child=spawn(agent.cmd,agent.args(task.request),{cwd,env:agent.env,windowsHide:true,stdio:['ignore','pipe','pipe']});
  child.stdout.setEncoding('utf8'); child.stderr.setEncoding('utf8');
  child.stdout.on('data',chunk=>{
    if (firstActivity === undefined && /"type":"tool_execution_start"|"type":"item\.started"|"event":"step_update"/.test(chunk)) firstActivity=performance.now()-start;
    stdout+=chunk;
  });
  child.stderr.on('data',chunk=>stderr+=chunk);
  const timer=setTimeout(()=>child.kill(),240000);
  const exit=await new Promise(resolve=>{child.once('error',err=>{stderr+=err.message;resolve(-1);});child.once('close',resolve);});
  clearTimeout(timer);
  const elapsed=performance.now()-start;
  await writeFile(join(cwd,'response.jsonl'),stdout);
  await writeFile(join(cwd,'stderr.txt'),stderr);
  const rows=stdout.split(/\r?\n/).flatMap(line=>{try {return [JSON.parse(line)];}catch{return [];}});
  const hidden=spawnSync(process.execPath,['--input-type=module','-e',task.tests],{cwd,encoding:'utf8'});
  const reported=(await readFile(join(cwd,task.fixture[0]),'utf8'))!==task.fixture[1];
  const row={task:task.name,agent:agent.name,model:agent.model,wallMs:Math.round(elapsed),firstActivityMs:firstActivity===undefined?null:Math.round(firstActivity),exit,changed:reported,hiddenPass:hidden.status===0,usage:tokensFor(agent.name,rows)??null};
  process.stdout.write(JSON.stringify(row) + '\n');
  return row;
}
const outcome=[];
for(const task of tasks) outcome.push(...await Promise.all(active.map(agent=>attempt(agent,task))));
await writeFile(join(here,'benchmark.json'),JSON.stringify(outcome,null,2));
process.stdout.write('Benchmark evidence: ' + here + '\n');
