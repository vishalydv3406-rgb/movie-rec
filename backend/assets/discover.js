"use strict";
const el = id => document.getElementById(id);
const labels = {films:"Film archive", cinema:"More movies", series:"Series", anime:"Anime", music:"Music", novels:"Novels"};
const examples = {cinema:"Dune",series:"Dark",anime:"Naruto",music:"Adele",novels:"Dune"};
const sources = {cinema:"Cinemeta",series:"TVmaze",anime:"Kitsu",music:"Apple",novels:"Open Library"};
const input = el("search").elements.q;
const key = item => item.kind + ":" + item.id;
let kind="all", items=[], selected, page=0, browsingLibrary=false, registration=false;
let sequence=0, busy=false, profile=null, renewal;
let entries=new Map();
const guestKey="matinee.guest.library.v1";
let deviceOnly=document.body.dataset.device==="true";
let features={};
const ready=api("features").then(data=>{
  features=data;
  deviceOnly=!features.cloud;
}).catch(()=>{});
let vault=null;
const storage = {
  get(k){try{return localStorage.getItem(k)}catch{return null}},
  set(k,v){try{localStorage.setItem(k,v);return true}catch{return false}}
};
function guests(){
  try{return new Map(JSON.parse(storage.get(guestKey)||"[]"))}catch{return new Map()}
}
entries=guests();
let journal=readJournal();
function readJournal(){
  try{return new Map(JSON.parse(storage.get("rangmanch.journal."+(profile?"user."+profile:"guest"))||"[]"))}
  catch{return new Map()}
}

// Device profiles never send credentials to the API. The key exists only in this tab.
const utf8=new TextEncoder();
async function lockRecords(info,records,history=journal){
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const bytes=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:utf8.encode(info.name)},
      info.key,utf8.encode(JSON.stringify({records:[...records],journal:[...history]})));
  const next=JSON.stringify({iv:[...iv],salt:[...info.salt],data:[...new Uint8Array(bytes)]});
  if(storage.get(info.name)!==info.version)throw new Error("Library changed in another tab. Sign in again.");
  if(!storage.set(info.name,next))throw new Error("Browser storage unavailable or full.");
  info.version=next;
}
async function unlockDevice({username,password}){
  if(!crypto.subtle)throw new Error("Use HTTPS to unlock a device profile.");
  const name="matinee.vault.v1."+username.toLowerCase();
  const version=storage.get(name);
  if(registration && version)throw new Error("That device profile already exists.");
  if(!registration && !version)throw new Error("No such profile in this browser. Create one here first.");
  const old=version?JSON.parse(version):null;
  const salt=old?new Uint8Array(old.salt):crypto.getRandomValues(new Uint8Array(16));
  const base=await crypto.subtle.importKey("raw",utf8.encode(password),"PBKDF2",false,["deriveKey"]);
  const key=await crypto.subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",iterations:600000,salt},base,
    {name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  const info={name,key,salt,version};
  let records=new Map();
  let history=new Map();
  if(old){
    try{
      const clear=await crypto.subtle.decrypt({name:"AES-GCM",iv:new Uint8Array(old.iv),additionalData:utf8.encode(name)},
        key,new Uint8Array(old.data));
      const data=JSON.parse(new TextDecoder().decode(clear));
      records=new Map(data.records||data);
      history=new Map(data.journal||[]);
    }catch{throw new Error("Incorrect password or damaged profile.")}
  }else await lockRecords(info,records,history);
  journal=history;
  vault=info;
  entries=records;
  profile=username;
  el("login").textContent=username;
}

async function api(path,body,method=body?"POST":"GET",retry=true){
  const response=await fetch("/api/v1/"+path,{
    method, headers:{"X-Matinee":"browser","Content-Type":"application/json"},
    body:body?JSON.stringify(body):undefined,cache:method==="GET"&&/^(features$|destinations\/|watch\/|discover\/|trailer\/|explore\/film\/)/.test(path)?"default":"no-store"
  });
  if(response.status===401 && retry && !path.startsWith("browser/") && !path.startsWith("auth/")){
    renewal ??= api("browser/refresh",{}).finally(()=>{renewal=null});
    await renewal;
    return api(path,body,method,false);
  }
  if(!response.ok){
    const msg={401:"Check your login or sign in again.",409:"This username is taken.",422:"Check the username and password requirements.",
      429:"Too many requests. Try again shortly.",502:"This catalog is temporarily unavailable.",
      503:"Account storage is unavailable. Guest saves still work on this device."};
    const error=new Error(msg[response.status]||"Unable to complete this request.");
    error.status=response.status;
    throw error;
  }
  return response.json();
}
function film(row){
  return {kind:"films",id:String(row.tmdb_id),title:row.title,subtitle:(row.release_date||"").slice(0,4),
    poster:row.poster_url||"",backup:row.backup||"",rating:row.vote_average};
}
async function collect(path){
  const all=[];
  for(;;){
    const data=await api(path+"?limit=100&offset="+all.length);
    all.push(...data.items);
    if(!data.more || !data.items.length)return all;
  }
}
async function loadAccount(){
  const [me,ratings,saved,media,synced]=await Promise.all([api("users/me"),collect("ratings"),collect("watchlists"),collect("media"),api("club/progress")]);
  const list=new Map(media.map(m=>[key(m),m]));
  for(const row of ratings){
    const item=film(row);
    if(row.score)list.set(key(item),{...item,score:row.score});
  }
  for(const row of saved){
    const item=film(row);
    list.set(key(item),{...item,...list.get(key(item)),saved:true});
  }
  entries=list;
  profile=me.username;
  journal=readJournal();
  if(synced)journal=new Map([...journal,...synced.items]);
  el("login").textContent=me.display_name;
  storage.set("matinee.member","yes");
}
function authView(){
  el("accountTitle").textContent=profile?"Signed in as "+profile:registration?"Create account":"Sign in";
  el("submitAuth").textContent=registration?"Create account":"Sign in";
  el("switch").textContent=registration?"Already registered? Sign in":"Create account";
  el("credentials").elements.password.autocomplete=registration?"new-password":"current-password";
  el("credentials").hidden=el("switch").hidden=!!profile;
  el("logout").hidden=!profile;
  el("message").textContent=profile?"Your library is private.":"Guest saves stay separate from your account.";
  if(deviceOnly)el("message").textContent="Device profile · Your password unlocks this browser’s encrypted library. Reloading locks it. No sync or password recovery. Clearing site data deletes it.";
}
el("login").onclick=async()=>{await ready;authView();accountOptions();el("account").showModal()};
el("switch").onclick=()=>{registration=!registration;authView()};
document.querySelectorAll(".close").forEach(b=>b.onclick=()=>b.closest("dialog").close());
el("account").onclose=()=>el("credentials").reset();
el("credentials").onsubmit=async event=>{
  event.preventDefault();
  const data=Object.fromEntries(new FormData(event.target));
  el("submitAuth").disabled=true;
  try{
    if(deviceOnly){
      await unlockDevice(data);
      el("account").close();
      refresh();
      return;
    }
    if(registration){
      await api("auth/register",data);
      registration=false;
      authView();
    }
    await api("browser/login",data);
    await loadAccount();
    el("account").close();
    refresh();
  }catch(e){el("message").textContent=e.message}
  finally{el("submitAuth").disabled=false}
};
el("logout").onclick=async()=>{
  try{
    if(!deviceOnly)await api("browser/logout",{});
    storage.set("matinee.member","no");
    location.replace("/");
  }catch(e){el("message").textContent=e.message}
};

function node(tag,value,cls){
  const n=document.createElement(tag);
  n.textContent=value;
  if(cls)n.className=cls;
  return n;
}
const loadedCovers=new Map();
function titleArt(item){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  const h=item.kind==="music"?240:360;
  svg.setAttribute("viewBox","0 0 240 "+h);
  function shape(tag,attrs,value=""){
    const s=document.createElementNS(svg.namespaceURI,tag);
    for(const [name,v] of Object.entries(attrs))s.setAttribute(name,v);
    s.textContent=value;svg.append(s);
  }
  const tint=[...item.title].reduce((a,c)=>(a*31+c.codePointAt(0))%360,0);
  shape("rect",{width:240,height:h,fill:"hsl("+tint+",34%,19%)"});
  for(let i=0;i<13;i++)shape("circle",{cx:180-i*6,cy:18+i*5,r:90-i*4,stroke:"#ffda92","stroke-opacity":.52,fill:"none"});
  shape("rect",{x:10,y:10,width:220,height:h-20,stroke:"#ffe5b0",fill:"none"});
  const label={x:22,fill:"#fff1cc","font-family":"sans-serif","font-size":10,"letter-spacing":1};
  shape("text",{...label,y:34},labels[item.kind]?.toUpperCase()||"RANGMANCH");
  const lines=item.title.match(/.{1,15}(?:\s|$)|.{1,15}/gu)||[];
  lines.slice(0,4).forEach((line,n)=>shape("text",{x:22,y:h-46-(Math.min(lines.length,4)-n-1)*24,fill:"#fff6df","font-size":line.length>12?17:22,"font-weight":"bold","font-family":"Georgia,serif"},line.trim()));
  shape("text",{...label,y:h-22},"VISHAL RANGMANCH");
  return "data:image/svg+xml;charset=utf-8,"+encodeURIComponent(new XMLSerializer().serializeToString(svg));
}
function coverImage(item,lazy=false){
  const src=item.poster||"";
  const urls=[loadedCovers.get(key(item)),src];
  if(item.kind==="music")urls.push(src.replace("300x300bb","100x100bb"));
  urls.push(item.backup);
  const imdb=/^tt\d+$/.test(item.id)?item.id:src.match(/\/(tt\d+)\/img/)?.[1];
  if(imdb)urls.push("https://images.metahub.space/poster/small/"+imdb+"/img","https://images.metahub.space/poster/medium/"+imdb+"/img");
  if(item.kind==="anime")urls.push(src.replace("/medium.","/small."));
  if(imdb && ["series","cinema"].includes(item.kind))urls.push("https://images.metahub.space/background/small/"+imdb+"/img");
  if(item.kind==="novels")urls.push(src.replace("-M.jpg","-S.jpg"));
  const choices=[...new Set(urls.filter(url=>url?.startsWith("https://")))];
  const img=new Image();
  img.alt="";img.decoding="async";img.loading=lazy?"lazy":"eager";
  let timer,backup,settled=false;
  function stop(){
    clearTimeout(timer);
    if(backup)backup.onload=backup.onerror=null;
    backup=null;
  }
  function fallback(){
    stop();settled=true;
    img.onerror=img.onload=null;
    img.dataset.fallback="title";img.title="Original artwork unavailable";
    img.src=titleArt(item);
  }
  function watch(){
    if(settled||!img.isConnected)return;
    const rect=img.getBoundingClientRect();
    if(img.loading==="lazy"&&(rect.top>innerHeight+240||rect.bottom<0)){
      timer=setTimeout(watch,1500);return;
    }
    if(choices.length){
      backup=new Image();
      backup.onload=()=>{
        if(backup.naturalWidth<8||backup.naturalHeight<8)return;
        const url=backup.src;
        stop();img.src=url;
      };
      backup.src=choices.shift();
    }
    timer=setTimeout(fallback,6000);
  }
  function next(){
    if(settled)return;
    if(backup)choices.unshift(backup.src);
    stop();
    if(!choices.length){fallback();return}
    img.src=choices.shift();
    timer=setTimeout(watch,item.kind==="novels"?1700:2600);
  }
  img.onerror=next;
  img.onload=()=>{
    if(img.naturalWidth<8||img.naturalHeight<8){next();return}
    stop();settled=true;
    if(loadedCovers.size>=500)loadedCovers.delete(loadedCovers.keys().next().value);
    loadedCovers.set(key(item),img.src);
  };
  next();
  return img;
}
function card(item,i){
  const btn=node("button","","film "+item.kind);
  const cover=node("div","","art");
  cover.append(node("em",item.title));
  const img=coverImage(item,i>=6);
  img.fetchPriority=i<6?"high":"low";
  if(img)cover.append(img);
  btn.append(cover,node("strong",item.title),
    node("small",[item.approximate?"Close match":"",(kind==="all" || browsingLibrary)?labels[item.kind]:"",item.subtitle,item.rating?"★ "+Number(item.rating).toFixed(1)+"/10":""].filter(Boolean).join(" · ")),
    node("span","","tag"));
  if(item.kind==="music"&&window.bachClips?.[item.id])btn.append(node("small","▶ 30s preview","clipLabel"));
  btn.onclick=()=>openItem(item);
  btn.media=item;
  if(item.why)btn.append(node("small",item.why,"why"));
  return btn;
}
function badges(){
  Array.from(el("grid").children).forEach((btn,i)=>{
    const tag=btn.querySelector(".tag");
    if(!tag || !items[i])return;
    const entry=entries.get(key(items[i]));
    tag.textContent=[entry?.saved?"✓ Saved":"",entry?.score?"You "+entry.score+"/5":""].filter(Boolean).join(" · ");
  });
}
function refresh(){
  window.dispatchEvent(new Event('librarychange'));
  if(browsingLibrary){showLibrary();return}
  badges();
}
function draw(){
  el("grid").replaceChildren(...items.map(card));
  badges();
  el("surprise").hidden=!items.length;
}
function showLibrary(){
  window.resultsMode?.();
  el("connections").replaceChildren();
  sequence++;
  browsingLibrary=true;
  items=[...entries.values()].reverse();
  el("heading").textContent=profile?"My library":"Guest library";
  el("note").textContent=(vault?"Encrypted device profile. ":profile?"Synced with your account. ":"Stored in this browser. ")+(items.length?"Saved and rated titles across all catalogs.":"Open a title to rate or save it.");
  el("minimum").hidden=el("more").hidden=true;
  draw();
  const req=sequence;
  const older=items.filter(i=>i.kind==="films"&&!i.poster?.includes("images.metahub.space"));
  if(older.length)repairArtwork(req,older);
}
async function repairArtwork(req,older){
  for(let i=0;i<older.length&&req===sequence;i+=500){
    const group=older.slice(i,i+500);
    try{
      const data=await api("explore/taste",{ids:group.map(f=>+f.id)});
      if(req!==sequence)return;
      const byId=new Map(data.items.map(f=>[key(f),f]));
      for(const item of group){
        const updated=byId.get(key(item));
        if(!updated)continue;
        item.poster=updated.poster;item.backup=updated.backup;
        const img=coverImage(item,true);
        const cover=el("grid").children[items.indexOf(item)]?.querySelector(".art");
        if(img&&cover){cover.querySelector("img")?.remove();cover.append(img)}
      }
    }catch{return}
  }
}
el("library").onclick=showLibrary;

function stars(){
  const entry=entries.get(key(selected));
  const rating=entry?.score||0;
  el("stars").replaceChildren(...[1,2,3,4,5].map(value=>{
    const b=node("button","★",value<=rating?"on":"");
    b.setAttribute("aria-label",value===rating?"Clear rating":"Rate "+value+" out of 5");
    b.onclick=()=>change({score:value===rating?null:value});
    return b;
  }));
  el("score").textContent=rating?"Your rating · "+rating+"/5 · Tap again to clear":"Your rating · Select a star";
  el("save").textContent=entry?.saved?"Remove from saved":"Save to library";
}
async function change(update,item=selected){
  if(busy)return;
  busy=true;
  const id=key(item), old=entries.get(id);
  const record={...item,saved:old?.saved||false,score:old?.score||null,...update};
  delete record.why;
  el("saveStatus").textContent="Saving…";
  try{
    if(profile && !vault){
      if(item.kind==="films"){
        const movie_id=Number(item.id);
        if("score" in update)await api("ratings",{movie_id,score:update.score});
        else if(update.saved)await api("watchlists",{movie_id});
        else await api("watchlists/"+movie_id,null,"DELETE");
      }else{
        const {kind,id,title,subtitle,poster,score,saved}=record;
        await api("media",{kind,id,title,subtitle,poster,score,saved});
      }
    }
    const next=new Map(entries);
    if(record.saved || record.score)next.set(id,record);
    else next.delete(id);
    if(vault)await lockRecords(vault,next);
    entries=next;
    const persisted=!!profile || storage.set(guestKey,JSON.stringify([...entries]));
    if(selected===item){
      stars();
      el("saveStatus").textContent=vault?"Device profile updated.":profile?"Account updated.":persisted?"Updated on this device.":"Available until you leave this page.";
    }
    refresh();
    window.notice?.(update.score?"Rated "+item.title+" · "+update.score+"/5":update.saved?"Added to library":"score" in update?"Rating removed":"Removed from library");
  }catch(e){el("saveStatus").textContent=e.message;window.notice?.(e.message)}
  finally{busy=false}
}
el("save").onclick=()=>change({saved:!entries.get(key(selected))?.saved});
function openItem(item){
  selected=item;
  window.present?.(item);
  enhanceDetail(item);
  el("kind").textContent=labels[item.kind].toUpperCase();
  el("title").textContent=item.title;
  el("meta").textContent=[item.subtitle,item.rating?"Audience ★ "+item.rating+"/10":""].filter(Boolean).join(" · ");
  el("saveStatus").textContent=profile?"Private to your account.":"Guest mode · Saved on this device.";
  stars();
  el("related").hidden=item.kind!=="films";
  el("related").href="/?similar="+encodeURIComponent(item.id);
  const suffix={music:"official music video",novels:"book review",anime:"anime official trailer",series:"TV series official trailer"}[item.kind]||"official trailer";
  const link=el("play");
  const seasonLabel=item.kind==="series"&&item.subtitle?.match(/^Season \d+/)?.[0];
  link.href="https://www.youtube.com/results?search_query="+encodeURIComponent([item.title,seasonLabel||item.subtitle,suffix].join(" "));
  link.textContent="Search YouTube · "+(item.kind==="music"?"Music video":item.kind==="novels"?"Book review":"Trailer");
  function direct(url){
    if(selected===item && /^https:\/\/www\.youtube\.com\/watch\?v=[\w-]{11}$/.test(url)){
      link.href=url; link.textContent="Watch trailer on YouTube ↗";
      embedTrailer(url.slice(-11));
      if(item===window.playRequest)queueMicrotask(()=>{
        if(selected===item&&detail.open&&!el("video").querySelector("iframe"))el("video").querySelector("button")?.click();
      });
    }
  }
  if(item.video)direct("https://www.youtube.com/watch?v="+item.video);
  if(["films","cinema","series"].includes(item.kind)){
    api("trailer/"+item.kind+"/"+encodeURIComponent(item.id)).then(async data=>{
      if(selected===item)showCredits(item,data);
      if(data.video)direct("https://www.youtube.com/watch?v="+data.video);
      else if(item.kind==="films"&&!item.video){
        const response=await fetch("/movie/id/"+item.id);
        if(response.ok)direct((await response.json()).trailer_url);
      }
    }).catch(()=>{});
  }
  if(!el("detail").open)el("detail").showModal();
  el("detail").scrollTop=0;
}
el("surprise").onclick=()=>{if(items.length)openItem(items[Math.floor(Math.random()*items.length)])};

let suggestTimer;
input.oninput=()=>{
  clearTimeout(suggestTimer);
  const q=input.value.trim();
  el("suggestions").replaceChildren();
  if(q.length<2)return;
  const source=kind==="all"?"films":kind;
  suggestTimer=setTimeout(async()=>{
    try{
      const data=await lookupCatalog("discover/"+source+"?"+(source==="films"?"limit=7&fuzzy=false&":"")+"q="+encodeURIComponent(q));
      if(input.value.trim()===q && source===(kind==="all"?"films":kind) && document.activeElement===input)
        el("suggestions").replaceChildren(...data.items.slice(0,6).map(item=>action(item.title+" · "+item.subtitle,()=>{
          input.value=item.title;el("suggestions").replaceChildren();el("spot").close();openItem(item);
        },item)));
    }catch{/* Suggestions are optional. */}
  },230);
};
function fallback(q){
  const link=node("a","Search the web ↗");
  link.href="https://www.google.com/search?q="+encodeURIComponent(q);
  link.target="_blank";
  link.rel="noopener noreferrer";
  el("note").append(" ",link);
}
const searches=new Map();
function lookupCatalog(path){
  if(path.startsWith("discover/series?"))path+="&seasons=1";
  const old=searches.get(path);
  if(old&&old.until>Date.now())return old.promise.then(structuredCloneSafe);
  if(searches.size>=48)searches.delete(searches.keys().next().value);
  const promise=api(path).catch(err=>{searches.delete(path);throw err});
  searches.set(path,{promise,until:Date.now()+300000});
  return promise.then(structuredCloneSafe);
}
function structuredCloneSafe(result){
  return {...result,items:result.items.map(item=>({...item}))};
}
async function acrossCatalogs(q,req){
  const catalogs=Object.keys(labels);
  let remaining=catalogs.length;
  const failed=[], seen=new Set();
  el("heading").textContent="Search results";
  await Promise.all(catalogs.map(async source=>{
    try{
      const result=await lookupCatalog("discover/"+source+"?q="+encodeURIComponent(q));
      if(sequence!==req)return;
      for(const item of result.items.slice(0,8)){
        const uid=["films","cinema"].includes(source)?item.title.toLowerCase()+"|"+item.subtitle:key(item);
        if(seen.has(uid))continue;
        seen.add(uid);
        if(result.approximate)item.approximate=true;
        el("grid").append(card(item,items.length));
        items.push(item);
      }
      badges();
    }catch{failed.push(labels[source])}
    finally{
      if(req===sequence){
        remaining--;
        el("surprise").hidden=!items.length;
        el("note").textContent=remaining?"Searching "+remaining+" more catalogs…":
          (items.length?items.length+" matches · Choose a catalog for more results.":"No matches. Try a shorter title.")+
          (failed.length?" Unavailable · "+failed.join(", "):"");
        if(!remaining)fallback(q);
      }
    }
  }));
}
async function browse(more=false){
  if(!more)window.resultsMode?.(input.value.trim());
  el("connections").replaceChildren();
  clearTimeout(suggestTimer);
  el("suggestions").replaceChildren();
  if(!more && kind==="all" && /\b((under|within|less than|up to)\s+(\d|(?:one|two|three) hours?)|(?:movies|films|something) like |feeling lonely|hostel friends|psychological thrillers|suggest (?:me |a )|similar to |i just watched |recommend me |mind.bending movies)/i.test(input.value))
    return recommend({query:input.value});
  const req=++sequence;
  const q=input.value.trim();
  browsingLibrary=false;
  if(!more){items=[];page=0;el("grid").replaceChildren()}
  el("more").hidden=el("surprise").hidden=true;
  el("minimum").hidden=kind!=="films" && (kind!=="all" || !!q);
  el("heading").textContent=labels[kind]||"Audience favourites";
  el("note").textContent="Searching…";
  if(kind==="all" && q)return acrossCatalogs(q,req);
  const catalog=kind==="all"?"films":kind;
  if(catalog==="music"&&(!q||q.toLowerCase()==="bach previews")&&window.bachClips){
    items=Object.entries(window.bachClips).map(([id,c])=>({
      id,kind:"music",title:c.title,subtitle:"Kimiko Ishizaka",minutes:c.minutes,genres:["Classical"],
      poster:"https://is1-ssl.mzstatic.com/image/thumb/Music62/v4/a8/8a/62/a88a62ce-14e7-b7df-9d2c-77a8dd8c82f9/713757180337.jpg/300x300bb.jpg"
    })).sort((a,b)=>window.bachClips[a.id].number-window.bachClips[b.id].number);
    el("heading").textContent="Bach · Goldberg Variations";
    el("note").textContent=items.length+" piano previews · Kimiko Ishizaka · Select a movement to listen";
    draw();return;
  }
  if(!q && catalog!=="films"){
    el("note").textContent="Search "+sources[kind]+" by title. ";
    const sample=node("button","Try “"+examples[kind]+"”");
    sample.onclick=()=>{input.value=examples[kind];browse()};
    el("note").append(sample);
    return;
  }
  try{
    const params=new URLSearchParams({q});
    if(catalog==="films"){params.set("offset",page);params.set("minimum",el("minimum").value)}
    const data=await lookupCatalog("discover/"+catalog+"?"+params);
    if(req!==sequence)return;
    items.push(...data.items);
    page=items.length;
    el("note").textContent=page?("Showing "+page+" of "+data.total.toLocaleString()+" · "+(sources[kind]||"Archive")+" · Select a title to rate or save"):"No matches. Try another title or catalog.";
    el("more").hidden=page>=data.total;
    if(data.approximate)el("heading").textContent="Close matches";
    if(!page && q)fallback(q);
    draw();
  }catch(error){
    if(req===sequence){
      el("note").textContent=error.message+" ";
      const retry=node("button","Try again");
      retry.onclick=()=>browse(more);
      el("note").append(retry);
    }
  }
}
el("previewShelf").onclick=()=>{
  input.value="Bach previews";
  el("spot").close();browse();
};
document.querySelectorAll("[data-kind]").forEach(button=>button.onclick=()=>{
  kind=button.dataset.kind;
  el("previewShelf").hidden=kind!=="music"||!window.bachClips;
  const host={series:"static.tvmaze.com",novels:"covers.openlibrary.org",music:"is1-ssl.mzstatic.com",anime:"media.kitsu.app"}[kind];
  if(host&&!el("connect-"+kind)){
    const hint=document.createElement("link");hint.id="connect-"+kind;hint.rel="preconnect";
    hint.href="https://"+host;document.head.append(hint);
  }
  document.querySelectorAll("[data-kind]").forEach(b=>b.setAttribute("aria-pressed",String(b===button)));
  input.placeholder=kind==="all"?"Search all catalogs…":"Search "+labels[kind].toLowerCase()+"…";
  el("suggestions").replaceChildren();
  if(el("spot").open){input.focus();input.oninput();return}
  browse();
});
el("search").onsubmit=event=>{event.preventDefault();browse()};
el("more").onclick=()=>browse(true);
el("minimum").onchange=()=>browse();
for(const link of document.querySelectorAll("#grid .film")){
  const item={kind:"films",id:link.dataset.id,title:link.querySelector("strong").textContent,
    subtitle:Number(link.dataset.year)?link.dataset.year:"",poster:link.querySelector("img")?.src||"",backup:link.querySelector("img")?.dataset.backup||"",rating:Number(link.dataset.rating)};
  items.push(item);
  link.media=item;
  const art=link.firstElementChild;
  art.className="art";
  const original=art.querySelector("img");
  if(!original)art.append(coverImage(item,true));
  else original.onerror=()=>original.replaceWith(coverImage(item,true));
  link.querySelector("small").textContent=[item.subtitle,"★ "+item.rating+"/10"].filter(Boolean).join(" · ");
  link.append(node("span","","tag"));
  link.onclick=event=>{event.preventDefault();openItem(item)};
}
page=items.length;
el("more").hidden=location.search.includes("similar=")||page<12;
el("note").textContent="Select a title for ratings, trailers and similar films.";
badges();
window.addEventListener("pageshow",e=>{if(e.persisted && profile)location.reload()});
if(location.hash==="#signed-in"){
  storage.set("matinee.member","yes");
  history.replaceState(null,"","/");
}
const restored=ready.then(async()=>{
  if(!deviceOnly && storage.get("matinee.member")==="yes")await loadAccount().then(refresh).catch(e=>{
    el("note").textContent="Unable to restore your account. Sign in again. Guest mode is active.";
    if(e.status===401)storage.set("matinee.member","no");
  });
});
