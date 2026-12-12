const cacheName="rangmanch-v31";
self.addEventListener("install",event=>event.waitUntil(caches.open(cacheName).then(cache=>cache.addAll(["/assets/stage.svg","/assets/cinema.css","/assets/rangmanch.css","/assets/discover.js","/assets/rangmanch.js","/assets/community.js"]))));
self.addEventListener("fetch",event=>{
  const url=new URL(event.request.url);
  if(url.origin!==location.origin||event.request.method!=="GET")return;
  if(url.pathname.startsWith("/assets/")){
    event.respondWith(fetch(event.request).catch(async()=>await caches.match(event.request)||Response.error()));
  }else if(event.request.mode==="navigate"&&url.pathname==="/"){
    event.respondWith(fetch(event.request).catch(()=>new Response('<meta name="viewport" content="width=device-width"><body style="background:#101518;color:#ffd086;padding:10%;font:20px system-ui"><img src="/assets/stage.svg" width="72"><h1>Vishal Rangmanch</h1><p>Reconnect to browse your library and search.</p><a style="color:white" href="/">Retry</a>',{headers:{"Content-Type":"text/html"}})));
  }
});
