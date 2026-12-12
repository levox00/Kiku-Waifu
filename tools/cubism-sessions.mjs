// Only the Master can close a Cubism window. Keep a receipt for each APEX-launched lab window.
import {createHash} from 'node:crypto';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

export const projectRoot = fileURLToPath(new URL('../', import.meta.url));
const norm = file => path.win32.normalize(file).toLowerCase();
const same = (left, right) => typeof left === 'string' && typeof right === 'string' && norm(left) === norm(right);
const hash = async file => createHash('sha256').update(await readFile(file)).digest('hex');
const validId = id => typeof id === 'string' && /^\d+-\d+-\d+-[a-f0-9]{16}$/i.test(id);
const directory = root => path.join(root, 'lab', '.cubism-sessions');

function experiment(root, file) {
  if (!file || !path.isAbsolute(file)) return null;
  const rel = path.relative(path.join(root, 'lab', 'experiments'), file).replaceAll('\\', '/');
  return /^(E-\d{4,})\/work\/APEX-[^/]+\.(?:cmo3|psd)$/i.exec(rel)?.[1]?.toUpperCase();
}

function selected(rows, item) {
  if (!item || item.status !== 'document-visible' || !item.file) return null;
  const matches = rows.filter(r => same(r.document || r.source_psd, item.file));
  if (matches.length !== 1) return null;
  const row = matches[0];
  const base = path.basename(item.file);
  const names = row.document ? [base] : [base, path.parse(base).name];
  if (!validId(row.window_id) || row.windows_in_process !== 1 || row.pid !== item.pid ||
      String(row.handle) !== String(item.handle) || row.dialogs?.length !== 0 ||
      !names.some(n => n.toLowerCase() === row.name?.toLowerCase()) ||
      !row.title || row.title.includes('*') || row.dirty || row.modified || row.unsaved ||
      (row.document && row.source_psd) || !Number.isFinite(Date.parse(row.process_started_at))) return null;
  if (item.window_id) return item.window_id === row.window_id ? row : null;
  return item.born && row.window_id.startsWith([item.pid,item.born,item.handle,''].join('-')) ? row : null;
}

function checkPair(root, pair, rows) {
  if (pair.control !== 'master-mcp' || !experiment(root, pair.work?.file)) return null;
  const ref = selected(rows, pair.reference);
  const work = selected(rows, pair.work);
  if (!ref?.document || !work || ref.pid === work.pid) return null;
  return {ref, work};
}

async function createOnce(file, data) {
  try {
    await writeFile(file, JSON.stringify(data, null, 2)+'\n', {flag:'wx'});
    return true;
  } catch (e) {
    if (e.code === 'EEXIST') return false;
    throw e;
  }
}

// Historical receipts can be adopted only with the pre-launch inventory and matching live identity.
export async function rememberLaunch(root, pair, before, rows) {
  const match = checkPair(root, pair, rows);
  if (!match || !Array.isArray(before)) return false;
  const {work, ref} = match;
  if (before.some(r => r.pid === work.pid || same(r.document || r.source_psd, pair.work.file))) return false;
  if (work.document ? pair.work.started !== true : !pair.work.confirmation?.ok && pair.work.started !== true) return false;
  if (await hash(pair.work.file) !== pair.work.sha256 || await hash(ref.document) !== pair.reference.sha256) return false;
  await mkdir(directory(root), {recursive:true});
  return createOnce(path.join(directory(root), work.window_id+'.json'), {
    ...pair.work, window_id:work.window_id, reference:ref.document, referenceHash:pair.reference.sha256,
    title:work.title, process_started_at:work.process_started_at
  });
}

async function loadReceipt(root, row) {
  if (!validId(row.window_id)) return null;
  try {
    return JSON.parse(await readFile(path.join(directory(root), row.window_id+'.json'), 'utf8'));
  } catch (e) {
    if (e.code === 'ENOENT') return null;
    throw e;
  }
}

export async function maintainSessions(call, pair, before, root=projectRoot, keep=process.env.APEX_CUBISM_KEEP_WINDOWS || '') {
  const active = experiment(root, pair.work?.file);
  const result = {tracked:false, requests:[]};
  if (!active || pair.work.status !== 'document-visible') return result;
  let rows = await call('cubism_list_windows', {});
  const current = checkPair(root, pair, rows);
  if (!current) return {...result, stopped:'pair_unconfirmed'};
  result.tracked = await rememberLaunch(root, pair, before, rows);
  const protectedIds = new Set([current.ref.window_id, current.work.window_id, ...keep.split(',').map(s=>s.trim())]);
  const ledger = await readFile(path.join(root, 'state', 'ITERATIONS.md'), 'utf8');
  const queue = await readFile(path.join(root, 'state', 'QUEUE.md'), 'utf8');
  const finished = new Set(ledger.split(/\r?\n/).map(s => /^\| (E-\d+) \|/.exec(s)?.[1]).filter(Boolean));
  const candidates = [];
  for (const row of rows) {
    if (protectedIds.has(row.window_id)) continue;
    const saved = await loadReceipt(root, row);
    if (!saved || saved.window_id !== row.window_id || !same(saved.reference, pair.reference.file) ||
        saved.referenceHash !== pair.reference.sha256) continue;
    const id = experiment(root, saved.file);
    if (!id || !finished.has(id) || Number(id.slice(2)) >= Number(active.slice(2))) continue;
    if (queue.split(/\r?\n/).some(line => line.includes(id) && /\bRUNNING\b/.test(line))) continue;
    if (Date.parse(saved.process_started_at) >= Date.parse(current.work.process_started_at)) continue;
    if (row.dialogs?.length) return {...result, stopped:'dialog_pending', window:row.window_id};
    candidates.push(saved);
  }
  // An imported PSD can require a save decision. Process such windows last.
  candidates.sort((a,b) => Number(!!a.source_psd) - Number(!!b.source_psd));
  for (const saved of candidates) {
    const row = selected(rows, saved);
    if (!row || row.title !== saved.title || row.process_started_at !== saved.process_started_at ||
        row.api_ports?.length !== 0 || row.unverified_ports?.length !== 0) continue;
    if (!checkPair(root,pair,rows) || await hash(pair.reference.file) !== pair.reference.sha256 ||
        await hash(pair.work.file) !== pair.work.sha256) return {...result, stopped:'pair_changed'};
    if (await hash(saved.file) !== saved.sha256) continue;
    // Claim a single close attempt across concurrent launches. Never repeat a save prompt.
    const marker = path.join(directory(root), row.window_id+'.requested.json');
    if (!await createOnce(marker, {successor:current.work.window_id, time:new Date().toISOString()})) continue;
    const replies = await call('cubism_close_windows', {windows:[row.window_id]});
    const reply = Array.isArray(replies) && replies.length === 1 ? replies[0] : null;
    rows = await call('cubism_list_windows', {});
    const remaining = rows.find(r => r.pid === row.pid);
    const status = reply?.window_id === row.window_id ? reply.status : 'unconfirmed';
    const closed = !remaining && ['closed','close_requested'].includes(status);
    result.requests.push({window:row.window_id, file:saved.file, status, closed});
    if (!closed) return {...result, stopped:remaining?.dialogs?.length ? 'dialog_pending' : status};
    if (!checkPair(root,pair,rows)) return {...result, stopped:'pair_changed'};
  }
  return result;
}
