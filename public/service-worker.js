/* Build replaces the asset list; no private jobs, originals or API responses cache here. */
const SHELL_VERSION='__SHELL_VERSION__';
const APP_ASSETS=/*__APP_ASSETS__*/['/','/index.html','/core/catalog.json','/models/manifest.json','/scientific/catalog.json','/scientific/experiment-templates.json','/scientific/mechanics.json'];
const CACHE='paper2lab-shell-'+SHELL_VERSION;
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(c=>c.addAll(APP_ASSETS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('paper2lab-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
 const request=event.request,url=new URL(request.url);
 if(request.method!=='GET'||url.origin!==self.location.origin)return;
 const asset=/^\/api\/diagram-lab\/assets\/[a-f0-9]{64}\.glb$/.test(url.pathname);
 if(url.pathname.startsWith('/api/')&&!asset)return;
 event.respondWith((async()=>{
  const cached=await caches.match(request);if(cached)return cached;
  try{const response=await fetch(request);if(response.ok&&response.type==='basic')await(await caches.open(CACHE)).put(request,response.clone());return response;}
  catch(error){if(request.mode==='navigate'){const shell=await caches.match('/index.html');if(shell)return shell;}throw error;}
 })());
});
