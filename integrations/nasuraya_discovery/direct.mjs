/*
 * Offline-compatible logic used unchanged by the direct n8n workflow.
 * Input from the network and data table is data only.
 */
export function collect(get) {
  function read(name) {
    const x = get(name);
    let value = x.body ?? x.data;
    const http = Number(x.statusCode) || 0;
    if (typeof value === 'string') {
      try { value = JSON.parse(value); } catch { value = null; }
    }
    return {http, value:http === 200 ? value : null};
  }
  const ref = read('GitHub main'), branch = read('GitHub branch');
  const valid = s => typeof s === 'string' && /^[a-f0-9]{40}$/.test(s);
  const a = ref.value?.object, b = branch.value;
  const main = ref.value?.ref === 'refs/heads/main' && a?.type === 'commit' && valid(a.sha)
    ? a.sha : null;
  const tip = b?.name === 'main' && valid(b.commit?.sha) ? b.commit.sha : null;
  const check = !main || !tip ? 'incomplete' : (main === tip ? 'agree' : 'different');
  const sources = {}, found = new Map();
  for (const name of ['Crossref','OpenAlex']) {
    const {value,http} = read(name);
    const rows = name === 'Crossref' ? value?.message?.items : value?.results;
    sources[name] = {http, rows:Array.isArray(rows) ? rows.length : null};
    if (!Array.isArray(rows)) continue;
    for (const item of rows.slice(0,10)) {
      const doi = String(item?.DOI ?? item?.doi ?? '').trim().toLowerCase()
        .replace(/^https?:\/\/doi\.org\//, '');
      const raw = Array.isArray(item?.title) ? item.title[0] : item?.title;
      if (typeof raw !== 'string' || !/^10\.\d{4,9}\/[-a-z0-9._;()/:]{1,160}$/.test(doi)) continue;
      const title = raw.replace(/<[^>]*>/g, ' ').replace(/[\x00-\x1f\u202a-\u202e\u2066-\u2069]/g, ' ')
        .replace(/\s+/g,' ').trim().slice(0,220);
      if (/^[=+@-]/.test(title) || !/\bmemor(y|ies)\b/i.test(title) ||
          !/\b(agent(s|ic)?|llms?|language models?)\b/i.test(title)) continue;
      if (!found.has(doi)) found.set(doi,{doi,title,via:[]});
      const paper = found.get(doi);
      if (!paper.via.includes(name)) paper.via.push(name);
    }
  }
  const reading_list = [...found.values()].sort((a,b)=>a.doi.localeCompare(b.doi));
  const ok = Object.values(sources).filter(s=>s.rows !== null).length;
  return {route:'github_direct', check, main, branch:tip, http:[ref.http,branch.http],
    coverage:['unavailable','partial','both'][ok],sources,
    schema:'zohraya.discovery.v1', unique_dois:reading_list.length, reading_list};
}

export function indexRows(rows) {
  const prior = new Map();
  for (const row of rows) {
    if (!Object.keys(row).length) continue; // n8n alwaysOutputData, empty table
    if (!row.doi || prior.has(row.doi)) throw Error('Invalid or duplicate DOI in memory');
    prior.set(row.doi,row);
  }
  if (prior.size > 2000) throw Error('Table limit exceeded. Archive or paginate before continuing.');
  return prior;
}

export function compare(report, previous) {
  const fresh = [], writes = [];
  for (const paper of report.reading_list) {
    const old = previous.get(paper.doi);
    if (!old) fresh.push(paper.doi);
    const prior = old?.via?.split('|') || [];
    const via = [...new Set([...prior,...paper.via])].sort().join('|');
    // Keep an existing title stable. When the same DOI appears elsewhere,
    // the provider set may grow but it never loses a provider on an outage.
    const row = {doi:paper.doi,title:old?.title || paper.title,via};
    if (!old || old.via !== via || old.title !== row.title) writes.push(row);
  }
  return {report, before:previous.size, fresh, writes};
}

export function receipt(plan, after) {
  const {before, fresh, writes, report} = plan;
  if (after.size !== before + fresh.length || writes.some(row =>
      after.get(row.doi)?.via !== row.via || after.get(row.doi)?.title !== row.title)) {
    throw Error('Read-back failed. Inspect table before rerunning.');
  }
  const state = {agree:'همسان',different:'متفاوت',incomplete:'نامشخص'}[report.check];
  const coverage = {unavailable:'پاسخی نرسید',partial:'فقط یک منبع',both:'هر دو منبع'}[report.coverage];
  return {report_fa:'گیت‌هاب مستقیم — '+state+' | منابع — '+coverage+' | تازه در این جدول — '+
      fresh.length+' | کل جدول — '+after.size,
    route:report.route, check:report.check, main:report.main, branch:report.branch, http:report.http,
    coverage:report.coverage, sources:report.sources, found:report.unique_dois, before,
    new_count:fresh.length, written:writes.length, stored:after.size,
    new_links:fresh.map(doi=>'https://doi.org/'+doi)};
}
