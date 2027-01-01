// n8n Code node, one item per run. Use only named HTTP responses.
function read(name) {
  const x = $(name).first().json;
  const code = Number(x.statusCode) || 0;
  let value = x.body ?? x.data;
  if (typeof value === 'string') {
    try { value = JSON.parse(value); } catch { /* e.g. the starter Worker */ }
  }
  return {code, value: code === 200 ? value : null};
}
const repo = 'zurvanproject/zohraya';
const gh = read('GitHub main'), cf = read('Cloudflare Worker');
const cr = read('Crossref'), oa = read('OpenAlex');
const valid = s => typeof s === 'string' && /^[a-f0-9]{40}$/.test(s);
const head = gh.value?.ref === 'refs/heads/main' && gh.value?.object?.type === 'commit'
  && valid(gh.value.object.sha) ? gh.value.object.sha : null;
const w = cf.value;
let bridge = 'unavailable';
if (typeof w === 'string' && w.trim() === 'Hello World!') bridge = 'starter';
else if (cf.code === 200) {
  if (w?.schema !== 'zohraya.ref.v1' || w.repo !== repo || w.ref !== 'refs/heads/main' ||
      !valid(w.sha)) bridge = 'invalid';
  else if (!head) bridge = 'unverified';
  else bridge = w.sha === head ? 'matched' : 'mismatch';
}

const seen = new Map(), sources = {};
function add(source, data) {
  sources[source] = {http: data.code, rows: null, relevant: 0};
  const items = source === 'Crossref' ? data.value?.message?.items : data.value?.results;
  if (!Array.isArray(items)) return;
  sources[source].rows = items.length;
  for (const paper of items.slice(0, 12)) {
    const raw = Array.isArray(paper?.title) ? paper.title[0] : paper?.title;
    if (typeof raw !== 'string') continue;
    const title = raw.replace(/<[^>]*>/g, ' ').replace(/[\x00-\x1f\u202a-\u202e\u2066-\u2069]/g, ' ')
      .replace(/\s+/g,' ').trim().slice(0,220);
    const doi = String(paper?.DOI ?? paper?.doi ?? '').trim().toLowerCase().replace(/^https?:\/\/doi\.org\//, '');
    if (!/^10\.\d{4,9}\/[-a-z0-9._;()/:]{1,160}$/.test(doi) ||
        !/\bmemor(y|ies)\b/i.test(title) ||
        !/\b(agent(s|ic)?|llms?|language models?)\b/i.test(title)) continue;
    sources[source].relevant++;
    if (!seen.has(doi)) seen.set(doi,{title, doi, url: 'https://doi.org/'+doi, via:[]});
    const item = seen.get(doi);
    if (!item.via.includes(source)) item.via.push(source);
  }
}
add('Crossref', cr);
add('OpenAlex', oa);
const papers = [...seen.values()].sort((a,b) => b.via.length-a.via.length || a.doi.localeCompare(b.doi));
const summary = {
  starter:'هنوز پاسخ اولیهٔ کلادفلر است', matched:'شناسهٔ شاخه با گیت‌هاب یکسان است',
  mismatch:'دو شناسه متفاوت‌اند. بعد از انقضای کش دوباره بررسی شود',
  invalid:'قالب پاسخ معتبر نیست', unverified:'مقایسه بدون پاسخ معتبر گیت‌هاب ممکن نیست',
  unavailable:'پاسخ موفقی از پل نرسید'
};
return [{json:{
  report_fa: 'وضعیت پل — '+summary[bridge]+' | تعداد نامزدهای مطالعه با شناسهٔ یکتا — '+papers.length,
  bridge, main:head, worker_http:cf.code, github_http:gh.code, sources, unique_dois:papers.length,
  reading_list:papers, schema:'zohraya.discovery.v1'
}}];
