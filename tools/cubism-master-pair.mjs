import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { maintainSessions } from './cubism-sessions.mjs';

const [server, reference, work] = process.argv.slice(2);
const digest = async file => createHash('sha256').update(await readFile(file)).digest('hex');
const same = (left,right) => typeof left==='string' && path.win32.normalize(left).toLowerCase()===path.win32.normalize(right).toLowerCase();
const [refHash,workHash] = await Promise.all([digest(reference),digest(work)]);
if (refHash===workHash) throw new Error('Referenz und Arbeitsmaterial sind identisch.');
const child = spawn(process.execPath,[server],{windowsHide:true,stdio:['pipe','pipe','inherit']});
const lines = createInterface({input:child.stdout})[Symbol.asyncIterator]();
let sequence = 0;
const write = value => child.stdin.write(JSON.stringify(value)+'\n');

async function request(method,params) {
  const id = ++sequence;
  write({jsonrpc:'2.0',id,method,params});
  let timer;
  const timeout = new Promise((_,reject) => {timer = setTimeout(()=>reject(new Error('Cubism-MCP antwortet nicht.')),125000);});
  try {
    while (true) {
      const line = await Promise.race([lines.next(),timeout]);
      if (line.done) throw new Error('Cubism-MCP hat die Verbindung beendet.');
      const answer = JSON.parse(line.value);
      if (answer.id!==id) continue;
      if (answer.error) throw new Error(answer.error.message);
      return answer.result;
    }
  } finally { clearTimeout(timer); }
}
async function call(name,args) {
  const reply = await request('tools/call',{name,arguments:args});
  if (reply.isError) throw new Error(reply.content[0].text);
  return JSON.parse(reply.content[0].text);
}
async function cmo(file) {
  const result = await call('cubism_open_document',{expected_document:file});
  if (!same(result.document,file) || !result.pid) throw new Error('Cubism-Dokumentbindung fehlt.');
  return {...result,status:'document-visible',file,hwnd:Number(result.handle)};
}

try {
  await request('initialize',{protocolVersion:'2024-11-05',capabilities:{},clientInfo:{name:'APEX 2D Creator',version:'1'}});
  write({jsonrpc:'2.0',method:'notifications/initialized'});
  const before = await call('cubism_list_windows',{});
  const ref = await cmo(reference);
  let model;
  if (path.extname(work).toLowerCase()==='.psd') {
    let active = await call('cubism_import_psd',{source_psd:work});
    if (!same(active.source_psd,work) || !active.pid || active.pid===ref.pid) throw new Error('PSD-Fenster nicht eindeutig zugeordnet.');
    if (active.status==='dialog_pending' && !active.name && active.dialogs.length===1 && /^model settings$/i.test(active.dialogs[0])) {
      active = await call('cubism_confirm_new_psd',{source_psd:work,window:active.window_id});
    }
    if (!same(active.source_psd,work)) throw new Error('PSD-Quelle hat sich beim Import geändert.');
    const status = {model_visible:'document-visible',opening:'awaiting-document',dialog_pending:'dialog-pending'}[active.status];
    if (!status) throw new Error('Das PSD-Fenster zeigt inzwischen ein anderes Dokument.');
    model = {...active,status,file:work,hwnd:active.handle ? Number(active.handle) : null};
  } else {
    model = await cmo(work);
  }
  if (!model.pid || ref.pid===model.pid || refHash!==await digest(reference)) throw new Error('Das Referenzfenster ist nicht getrennt bestätigt.');
  if (workHash!==await digest(work)) throw new Error('Die Arbeitsdatei hat sich während des Öffnens geändert.');
  const pair = {reference:{...ref,sha256:refHash},work:{...model,sha256:workHash},control:'master-mcp'};
  try {
    pair.sessions = await maintainSessions(call, pair, before);
  } catch (error) {
    pair.sessions = {stopped:'cleanup_unconfirmed', message:error.message};
  }
  if (pair.sessions.stopped) console.error('Cubism-Fensterbereinigung angehalten:', pair.sessions.stopped);
  console.log(JSON.stringify(pair));
} finally {
  child.stdin.end();
  // Closing this client's pipes releases its registrations; Cubism owns the separate editor windows.
  const timer = setTimeout(()=>child.kill(),1000);
  timer.unref();
}
