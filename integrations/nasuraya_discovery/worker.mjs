// Public read-only Cloudflare Worker. One upstream, no credentials or bindings.
const repo = 'zurvanproject/zohraya';
const ref = 'refs/heads/main';
const endpoint = 'https://api.github.com/repos/' + repo + '/git/ref/heads/main';

function json(value, status = 200) {
  const headers = {
    'cache-control': status === 200 ? 'public, max-age=120' : 'no-store',
    'x-content-type-options': 'nosniff'
  };
  if (status === 405) headers.allow = 'GET';
  return Response.json(value, {status, headers});
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method !== 'GET') return json({error: 'get_only'}, 405);
    if (url.pathname !== '/' || url.search) return json({error: 'not_found'}, 404);

    const cache = globalThis.caches?.default;
    const key = new Request(url.origin + '/_cache/zohraya-ref-v1');
    if (cache) {
      try {
        const hit = await cache.match(key);
        if (hit) return hit;
      } catch { /* An empty or unavailable cache is a miss. */ }
    }
    try {
      const result = await fetch(endpoint, {
        method: 'GET', redirect: 'error', signal: AbortSignal.timeout(6000),
        headers: {'User-Agent':'Zohraya-ref-reader/1.0', 'Accept':'application/vnd.github+json'}
      });
      if ([403,429].includes(result.status)) return json({error:'upstream_limited'},503);
      if (!result.ok) return json({error:'upstream_failed'},502);
      const data = await result.json();
      const sha = data?.object?.sha;
      if (data?.ref !== ref || data?.object?.type !== 'commit' ||
          typeof sha !== 'string' || !/^[a-f0-9]{40}$/.test(sha)) {
        return json({error:'invalid_ref'},502);
      }
      const out = json({schema:'zohraya.ref.v1',repo,ref,sha});
      if (cache && ctx?.waitUntil) {
        ctx.waitUntil(cache.put(key, out.clone()).catch(() => undefined));
      }
      return out;
    } catch {
      return json({error:'upstream_unavailable'},502);
    }
  }
};
