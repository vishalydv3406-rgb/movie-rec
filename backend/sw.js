const cacheName="rangmanch-v40";
self.addEventListener("install",event=>event.waitUntil(caches.open(cacheName).then(cache=>cache.add("/assets/stage.svg"))));
self.addEventListener("activate",event=>event.waitUntil(Promise.all(["rangmanch-v3","rangmanch-v31","rangmanch-v32"].map(key=>caches.delete(key)))));
self.addEventListener("fetch",event=>{
  const url=new URL(event.request.url);
  if(url.origin!==location.origin||event.request.method!=="GET")return;
  if(url.pathname.startsWith("/assets/")){
    event.respondWith(fetch(event.request).catch(async()=>await caches.match(event.request)||Response.error()));
  }else if(event.request.mode==="navigate"&&url.pathname==="/"){
    event.respondWith(fetch(event.request).catch(()=>new Response('<meta name="viewport" content="width=device-width"><body style="background:#050505;color:#ffd086;padding:10%;font:20px system-ui"><img src="/assets/stage.svg" width="72"><h1>Vishal Rangmanch</h1><p>Reconnect to browse your library and search.</p><a style="color:white" href="/">Retry</a>',{headers:{"Content-Type":"text/html"}})));
  }
});
