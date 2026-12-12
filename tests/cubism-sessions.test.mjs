import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, mkdir, writeFile, rm, realpath} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {rememberLaunch, maintainSessions} from '../tools/cubism-sessions.mjs';

async function setup(t) {
  const temp = await realpath(tmpdir());
  const root = await mkdtemp(path.join(temp,'apex-cubism-test-'));
  t.after(async () => {
    const target = await realpath(root);
    assert.equal(path.dirname(target),temp);
    assert.ok(path.basename(target).startsWith('apex-cubism-test-'));
    await rm(target,{recursive:true});
  });
  const put = async (file,contents) => {
    const dest = path.join(root,file);
    await mkdir(path.dirname(dest),{recursive:true});
    await writeFile(dest,contents);
    return dest;
  };
  await put('state/ITERATIONS.md','| E-0001 | T100 | test |\n| E-0002 | T100 | test |\n');
  await put('state/QUEUE.md','No active trials');
  async function window(pid, file, psd=false) {
    const dest = await put(file,file);
    const name=psd?path.parse(file).name:path.basename(file);
    return {window_id:pid+'-22-33-0123456789abcdef',pid,handle:'33',name,title:'Editor - '+name,
      document:psd?null:dest,source_psd:psd?dest:null,api_ports:[],unverified_ports:[],windows_in_process:1,dialogs:[],
      process_started_at:'2026-01-0'+pid+'T00:00:00Z',file:dest,status:'document-visible',started:true,
      sha256:createHash('sha256').update(file).digest('hex')};
  }
  const ref = await window(1,'lab/cases/Case/src/Ref.cmo3');
  const current = await window(5,'lab/experiments/E-0003/work/APEX-new.cmo3');
  const old = await window(2,'lab/experiments/E-0001/work/APEX-earlier.cmo3');
  const psd = await window(3,'lab/experiments/E-0002/work/APEX-model.psd',true);
  const external = await window(4,'lab/experiments/E-0002/work/APEX-manual.cmo3');
  const rows=[ref,psd,external,old,current];
  const pair=work=>({control:'master-mcp',reference:ref,work});
  const requests=[];
  const call=async (tool,args)=>{
    if (tool==='cubism_list_windows') return structuredClone(rows);
    assert.equal(tool,'cubism_close_windows');
    assert.equal(args.windows.length,1);
    const [id]=args.windows;
    requests.push(id);
    const i=rows.findIndex(r=>r.window_id===id);
    assert.ok(i>=0);
    rows.splice(i,1);
    return [{window_id:id,status:'closed'}];
  };
  const launch = async (w=old) => assert.equal(await rememberLaunch(root,pair(w),[ref],rows),true);
  const run = (keep='',handler=call) => maintainSessions(handler,pair(current),rows,root,keep);
  return {root,put,ref,current,old,psd,external,rows,pair,call,requests,launch,run};
}

test('retire only two confirmed launches with exact IDs, CMO3 before PSD',async t=>{
  const f=await setup(t);
  await f.launch(); await f.launch(f.psd);
  const result=await f.run();
  assert.deepEqual(f.requests,[f.old.window_id,f.psd.window_id]);
  assert.ok(result.requests.every(r=>r.closed));
  assert.deepEqual(f.rows,[f.ref,f.external,f.current]);
  assert.equal((await f.run()).requests.length,0);
});

test('manual windows, earlier ownership, missing successor and pending work are protected',async t=>{
  const f=await setup(t);
  assert.equal(await rememberLaunch(f.root,f.pair(f.old),f.rows,f.rows),false);
  await f.launch();
  assert.equal((await f.run(f.old.window_id)).requests.length,0);
  await f.put('state/QUEUE.md','Iteration E-0001 RUNNING');
  await f.run();
  await f.put('state/QUEUE.md','');
  await f.put('state/ITERATIONS.md','');
  await f.run();
  await f.put('state/ITERATIONS.md','| E-0001 | T010 |');
  f.current.status='dialog-pending';
  await f.run();
  f.current.status='document-visible';
  f.rows.splice(f.rows.indexOf(f.ref),1);
  await f.run();
  assert.deepEqual(f.requests,[]);
});

test('changes to an old window or file never authorize closing', async t=>{
  const f=await setup(t); await f.launch();
  const saved=structuredClone(f.old);
  for (const change of [{title:'Document *'},{dirty:true},{handle:'44'},{pid:90},{name:'another tab'},
        {dialogs:['Save']},{windows_in_process:2},{api_ports:[22039]},{unverified_ports:[22040]},
        {window_id:'2-30-33-0123456789abcdef'},{process_started_at:'2026-10-01T00:00:00Z'}]) {
    Object.assign(f.old,change);
    await f.run();
    for (const k of Object.keys(change)) delete f.old[k];
    Object.assign(f.old,saved);
  }
  await writeFile(f.old.file,'saved by user');
  await f.run();
  assert.deepEqual(f.requests,[]);
});

test('stop on a save prompt, never dismiss it or repeat the request',async t=>{
  const f=await setup(t); await f.launch(); await f.launch(f.psd);
  const pending=async (name,args)=>{
    if (name==='cubism_list_windows') return structuredClone(f.rows);
    assert.equal(name,'cubism_close_windows');
    f.requests.push(args.windows[0]);
    f.old.dialogs=['Save'];
    return [{status:'dialog_pending',window_id:args.windows[0]}];
  };
  assert.equal((await f.run('',pending)).stopped,'dialog_pending');
  assert.equal((await f.run('',pending)).stopped,'dialog_pending');
  assert.deepEqual(f.requests,[f.old.window_id]);
  f.old.dialogs=[];
  await f.run(f.psd.window_id,pending);
  assert.deepEqual(f.requests,[f.old.window_id]);
});

test('do not cross cases or touch a different active document',async t=>{
  const f=await setup(t);
  await f.launch();
  f.ref.document=f.ref.file=await f.put('lab/cases/Other/src/Ref.cmo3','lab/cases/Case/src/Ref.cmo3');
  await f.run();
  assert.deepEqual(f.requests,[]);
});
