"use strict";
const panel=el("panel"),studio=el("studio"),detail=el("detail");
function action(text,fn,item){
  const b=node("button",text);
  b.type="button";b.onclick=fn;
  if(item?.poster){const img=coverImage(item);if(img)b.prepend(img)}
  return b;
}
function modal(title){
  el("spot").close();studio.dataset.view=title;
  el("feedback").textContent="";
  panel.replaceChildren(node("h2",title));
  studio.showModal();studio.scrollTop=0;
}
function field(container,label,control){
  const wrap=node("label",label);wrap.append(control);container.append(wrap);return control;
}
function options(label,map,wrap){
  const select=node("select","");
  for(const [value,name] of Object.entries(map))select.add(new Option(name,value));
  return field(wrap,label,select);
}
function choose(k,q){
  detail.close();studio.close();input.value=q;
  document.querySelector('[data-kind="'+k+'"]').click();
}
document.addEventListener("click",e=>{if(e.target!==input)el("suggestions").replaceChildren()});
input.addEventListener("keydown",e=>{if(e.key==="Escape")el("suggestions").replaceChildren()});
const themes=["dark","light","amoled"];
function theme(name){
  document.body.dataset.theme=name;
  el("theme").title=name+" · Change theme";
}
theme(storage.get("rangmanch.theme")||"dark");
el("theme").onclick=()=>{
  theme(themes[(themes.indexOf(document.body.dataset.theme)+1)%3]);
  storage.set("rangmanch.theme",document.body.dataset.theme);
};
const moods=["Happy","Sad","Nostalgic","Thrilled","Motivated","Relaxed","Mind-blown","Feel good","Mind bending","Romantic","Adrenaline","Emotional","Spooky","Otherworldly"];
el("moods").append(action("✦ For you",()=>recommend({})),...moods.map(m=>action(m,()=>recommend({mood:m}))));
let previous=null;
function ask(group=false,refine=false){
  modal(group?"Group picks":"Ask Rangmanch");
  if(!group)panel.append(action("Start a conversation",chat));
  panel.append(node("p",group?"Enter 2–6 archive favourites, one per line or separated by commas. Include a year to distinguish remakes.":"Describe a film, a feeling or a time limit. This assistant searches the film archive."));
  const q=node(group?"textarea":"input","");
  q.maxLength=300;q.placeholder=group?"Interstellar\nToy Story":"Mind-bending films under 2 hours";
  q.ariaLabel=group?"Group favourites":"Your request";
  const last=previous?.owner===entries?previous:null;
  if(!group&&last&&!refine&&!last.request.people?.length){
    panel.append(node("p","Last request · "+last.label),action("Refine those results",()=>ask(false,true)));
  }
  const grid=node("div","","filters");
  const genre=options("Genre",Object.fromEntries(["","Comedy","Action","Adventure","Drama","Family","Animation","Horror","Mystery","Romance","Science Fiction","Thriller","Crime","Documentary"].map(g=>[g,g||"Any genre"])),grid);
  const mood=options("Mood",Object.fromEntries(["",...moods].map(m=>[m,m||"Any mood"])),grid);
  const lang=options("Language",{"":"Any language",hi:"Hindi",en:"English",ko:"Korean",ja:"Japanese",ta:"Tamil",te:"Telugu",mr:"Marathi",ml:"Malayalam",es:"Spanish",fr:"French"},grid);
  const country=options("Production",{"":"Any country",IN:"India",US:"United States",JP:"Japan",KR:"South Korea",GB:"United Kingdom",FR:"France"},grid);
  const time=field(grid,"Minutes available",node("input",""));
  time.type="number";time.min=1;time.max=1440;time.placeholder="Any length";
  const rating=options("Minimum rating",{0:"All ratings",6:"6+",7:"7+",8:"8+"},grid);
  const model=options("Ranking",{semantic:"Semantic",genre:"Genre only"},grid);
  if(group)model.disabled=true;
  const family=field(grid,"Family genre only",node("input",""));family.type="checkbox";
  const range=node("input","");range.type="range";range.ariaLabel="How unexpected should picks be?";range.value=50;
  if(refine&&last){
    const r=last.request;
    q.value=group?r.people.join("\n"):r.query||"";genre.value=r.genre||"";
    mood.value=r.mood||"";lang.value=r.language||"";country.value=r.country||"";
    time.value=r.minutes||"";rating.value=r.minimum||0;model.value=r.model||"semantic";
    family.checked=!!r.family;range.value=r.novelty??50;
  }
  const value=node("small","");
  range.oninput=()=>value.textContent="Familiar ↔ Unexpected · "+range.value+"%";range.oninput();
  const form=node("form",""),run=node("button","Find picks","gold"),msg=node("p","");
  run.type="submit";msg.setAttribute("role","alert");
  if(group){
    const find=node("input",""),matches=node("div","","stack");
    find.placeholder="Search to add a favourite…";find.ariaLabel="Add a group favourite";
    let timer;
    find.oninput=()=>{
      clearTimeout(timer);matches.replaceChildren();
      const term=find.value.trim();
      if(term.length<2)return;
      timer=setTimeout(async()=>{
        try{
          const rows=await lookupCatalog("discover/films?limit=4&q="+encodeURIComponent(term));
          if(find.value.trim()!==term)return;
          matches.replaceChildren(...rows.items.map(f=>{
            const title=f.title+(f.subtitle?" ("+f.subtitle+")":"");
            return action("+ "+title,()=>{
              const lines=q.value.trim()?q.value.trim().split(/\n/):[];
              if(lines.length>=6||lines.includes(title)){msg.textContent="Choose up to six different titles.";return}
              q.value=[...lines,title].join("\n");msg.textContent="";find.value="";matches.replaceChildren();find.focus();
            });
          }));
          if(!rows.items.length)matches.textContent="No archive matches";
        }catch{if(find.value.trim()===term)matches.textContent="Search unavailable. Enter the title below."}
      },200);
    };
    panel.append(find,matches);
  }
  form.append(q,grid,value,range,run,msg);panel.append(form);q.focus();
  form.onsubmit=e=>{
    e.preventDefault();
    const people=group?q.value.trim().split(q.value.trim().includes("\n")?/\n/:/[,;]/).map(t=>t.trim()).filter(Boolean):[];
    if(group&&(people.length<2||people.length>6)){msg.textContent="Enter 2–6 titles, for example Interstellar, Toy Story.";msg.scrollIntoView({block:"nearest"});return}
    recommend({genre:genre.value,query:group?"":q.value,mood:mood.value,language:lang.value,country:country.value,minutes:+time.value,minimum:+rating.value,model:model.value,family:family.checked,novelty:+range.value,people});
  };
}
el("ask").onclick=()=>chat();el("group").onclick=()=>ask(true);
async function recommend(request){
  window.resultsMode?.(request.query);
  el("connections").replaceChildren();
  studio.close();detail.close();
  const req=++sequence;
  browsingLibrary=false;items=[];kind="all";
  document.querySelectorAll("[data-kind]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.kind===kind)));
  input.value=request.query||"";
  el("suggestions").replaceChildren();
  el("more").hidden=el("minimum").hidden=el("surprise").hidden=true;
  const films=[...entries.values()].filter(i=>i.kind==="films");
  const seeds=films.filter(i=>i.score>=4||(!i.score&&i.saved)).slice(-20).map(i=>+i.id);
  const exclude=films.slice(-500).map(i=>+i.id);
  el("heading").textContent=request.people?.length?"Group picks":request.mood||"Picked for you";
  el("grid").replaceChildren(...Array.from({length:6},()=>node("div","","skeleton")));
  el("note").textContent="Matching themes across the archive…";
  const heading=el("heading");
  heading.tabIndex=-1;
  heading.focus({preventScroll:true});
  heading.scrollIntoView({block:"start"});
  const refine=()=>ask(!!request.people?.length,true);
  previous={owner:entries,label:request.query||request.people?.join(" + ")||"Your filters",request};
  try{
    const result=await api("explore",{seeds,exclude,...request});
    if(sequence!==req)return;
    items=result.items;draw();window.recordPicks?.(result,request);
    const label=[request.query,request.genre,result.mood,result.language,request.country,result.minutes?result.minutes+" min max":"",
      result.participants.join(" + ")||(!result.anchor&&seeds.length?seeds.length+" library favourites":"")].filter(Boolean).join(" · ");
    previous={owner:entries,label:label||"Audience favourites",request};
    for(const link of result.connections||[]){
      const b=action(labels[link.kind]+" · "+link.query,()=>choose(link.kind,link.query));
      b.title=link.why;el("connections").append(b);
    }
    el("note").textContent=items.length?items.length+" picks · "+(label||"Rate archive films to personalise these picks."):"No matches. Try a longer runtime or fewer filters.";
    el("note").append(" ",action("Refine",refine));
    if(!items.length)el("note").append(" ",action("Clear filters",()=>recommend({})));
  }catch(e){
    if(req!==sequence)return;
    draw();
    el("note").textContent=e.status===422?(request.people?.length?"One or more titles weren’t found in the film archive. Check spelling or try another favourite.":"Check your filters and try again."):"Picks couldn’t load. "+e.message;
    el("note").append(" ",action("Edit picks",refine));
    if(e.status!==422)el("note").append(" ",action("Retry",()=>recommend(request)));
  }
}

function embedTrailer(id){
  const box=el("video");
  box.replaceChildren(action("▶ Play here",()=>{
    const player=node("iframe","");
    player.src="https://www.youtube-nocookie.com/embed/"+id+"?autoplay=0";
    player.allow="fullscreen";player.title="Trailer";
    box.replaceChildren(player);player.scrollIntoView({block:"center"});
  }));
}
detail.onclose=()=>{if(!detail.open){el("video").replaceChildren();selected=null;window.dismissFeature?.()}};
function showCredits(item,data){
  if(data.director)item.director=data.director;
  if(data.cast)item.cast=data.cast;
  if(data.description)el("story").textContent=data.description;
  window.rememberCredits?.(item);
  const text=[data.director&&"Directed by "+data.director,data.cast&&"Starring "+data.cast,data.country,data.runtime,data.genres];
  el("credits").replaceChildren(...text.filter(Boolean).map(t=>node("p",t)));
}
async function share(button,list){
  const url=location.origin+"/#films="+list.slice(0,40).map(i=>i.id).join(",");
  try{
    if(navigator.share)await navigator.share({title:"Vishal Rangmanch",url});
    else{await navigator.clipboard.writeText(url);button.textContent="Link copied"}
  }catch(e){if(e.name!=="AbortError")prompt("Copy film link",url)}
}
function poster(item){
  const box=el("portrait");box.replaceChildren();
  const img=coverImage(item);if(img)box.append(img);
  if(item.genres?.length||item.minutes)el("meta").textContent=[item.subtitle,item.rating?"★ "+item.rating+"/10":"",item.genres?.join(" · "),item.language?.toUpperCase(),item.minutes?item.minutes+" min"+(["anime","series"].includes(item.kind)?" / episode":""):""].filter(Boolean).join(" · ");
}
function enhanceDetail(item){
  for(const id of ["video","credits","universe","extras"])el(id).replaceChildren();
  const box=el("extras"),id=key(item),record=journal.get(id)||{};
  const row=node("div","","actions");
  if(item.kind==="films")row.append(action("Share film",e=>share(e.currentTarget,[item])));
  if(!["music","novels"].includes(item.kind)){
    const watch=node("a","Check JustWatch ↗");
    watch.target="_blank";watch.rel="noopener noreferrer";
    watch.href="https://www.justwatch.com/in/search?q="+encodeURIComponent(item.title);row.append(watch);
  }
  const track=node("details",""),form=node("form","","filters"),status=node("p",record.done?"Completed · "+new Date(record.done).toLocaleDateString():profile&&!vault?"Progress syncs to your account.":"Progress stays in this browser.");
  track.append(node("summary","Progress & collections"),form,status);
  function number(label,name,max){
    const n=field(form,label,node("input",""));n.type="number";n.min=0;n.max=max;n.value=record[name]||0;return n;
  }
  const progress=number("Progress (%)","progress",100);
  let season,episode;
  if(["series","anime"].includes(item.kind)){
    season=number("Season","season",999);episode=number("Episode","episode",99999);
      if(!record.season&&item.season)season.value=item.season;
  }
  const list=field(form,"Collection",node("input",""));
  list.placeholder="Weekend picks";list.maxLength=48;list.value=record.list||"";
  const save=node("button","Update","gold");
  form.append(save,action("Finish",()=>{progress.value=100;form.requestSubmit()}));
  form.onsubmit=async e=>{
    e.preventDefault();if(busy)return;busy=true;
    try{
      const next=new Map(journal);
      next.set(id,{item:{...item},progress:+progress.value,season:+season?.value||0,episode:+episode?.value||0,
        done:+progress.value===100?record.done||Date.now():null,list:list.value.trim()});
      if(vault)await lockRecords(vault,entries,next);
      else if(profile&&features.cloud)await syncRecord(next.get(id));
      else if(!storage.set("rangmanch.journal."+(profile?"user."+profile:"guest"),JSON.stringify([...next])))throw Error("Browser storage unavailable.");
      journal=next;Object.assign(record,next.get(id));status.textContent="Progress saved · "+progress.value+"%";
    }catch(err){status.textContent=err.message}
    finally{busy=false}
  };
  box.append(row,track);
  if(item.kind==="films"&&profile&&!vault&&features.cloud)row.append(action("Discuss",()=>{detail.close();discussion(item)}));
  queueMicrotask(()=>poster(item));
  if(item.kind!=="films")return;
  const universe=el("universe");
  universe.append(node("p","Finding connections…"));
  api("explore/film/"+item.id).then(data=>{
    if(selected!==item)return;
    const {similar,links,tagline,...film}=data;
    Object.assign(item,film);poster(item);if(!el("story").textContent)el("story").textContent=tagline||"";
    const map=node("div","","map");
    for(const link of links)map.append(action(labels[link.kind]+" · "+link.query,()=>choose(link.kind,link.query)));
    const rail=node("div","","rail");rail.append(...similar.map(card));
    universe.replaceChildren(node("h3","Explore the universe"),node("p","A curated path through "+links[0].why),node("strong",item.title,"hub"),map,node("h3","Related films"),rail);
  }).catch(()=>{universe.textContent="Connections unavailable."});
}
function collections(container){
  const groups=new Map();
  for(const entry of journal.values()){
    const name=entry.list||"Unsorted";
    if(!groups.has(name))groups.set(name,[]);
    groups.get(name).push(entry);
  }
  for(const [name,group] of groups){
    const rail=node("div","","rail");
    container.append(node("h3",name));
    for(const r of group){
      const btn=card(r.item,rail.children.length);
      btn.append(node("small",r.progress+"%"+(r.episode?" · S"+r.season+" E"+r.episode:"")));
      btn.onclick=()=>{studio.close();openItem(r.item)};rail.append(btn);
    }
    const films=group.map(r=>r.item).filter(i=>i.kind==="films");
    container.append(rail);
    if(films.length)container.append(action("Share "+Math.min(40,films.length)+" archive films",e=>share(e.currentTarget,films)));
  }
}
function radar(container,values){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","-110 -110 220 220");svg.setAttribute("aria-label","Relative preference by genre");
  const point=(i,r)=>[Math.sin(i*2*Math.PI/values.length)*r,-Math.cos(i*2*Math.PI/values.length)*r];
  function polygon(r){
    const line=document.createElementNS(svg.namespaceURI,"polygon");
    line.setAttribute("points",values.map(([,v],i)=>point(i,r||85*v/values[0][1]).join(",")).join(" "));
    line.setAttribute("fill",r?"none":"#39bc9870");line.setAttribute("stroke",r?"var(--muted)":"var(--gold)");svg.append(line);
  }
  [25,55,85,0].forEach(polygon);
  values.forEach(([genre],i)=>{
    const t=document.createElementNS(svg.namespaceURI,"text"),[x,y]=point(i,98);
    t.setAttribute("x",x);t.setAttribute("y",y+3);t.setAttribute("text-anchor","middle");t.textContent=i+1;
    t.onclick=()=>recommend({query:genre});svg.append(t);
  });
  container.append(svg);
}
function exportLibrary(){
  const a=node("a","");
  a.download="rangmanch.json";
  a.href=URL.createObjectURL(new Blob([JSON.stringify({library:[...entries.values()],journal:[...journal.values()]},null,2)],{type:"application/json"}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
async function dna(){
  modal("Entertainment DNA");
  const owner=entries,box=node("div","Reading your library…"),stats=node("div","");
  panel.append(box,node("h3","Rangmanch Wrapped"));
  function wrapped(month){
    const now=new Date(),start=new Date(now.getFullYear(),month?now.getMonth():0,1);
    const done=[...journal.values()].filter(r=>r.done>=start);
    const mins=done.reduce((n,r)=>n+(["films","cinema"].includes(r.item.kind)?r.item.minutes||0:0),0);
    const ratings=done.map(r=>entries.get(key(r.item))?.score).filter(Boolean);
    const creators=new Map();
    for(const {item} of done){
      const creator=item.director||(["music","novels"].includes(item.kind)&&item.subtitle);
      if(creator)creators.set(creator,(creators.get(creator)||0)+1);
    }
    const top=[...creators].sort((a,b)=>b[1]-a[1])[0];
    stats.replaceChildren(node("small",month?"THIS MONTH":"THIS YEAR"),node("p",done.length+" completed · "+(mins/60).toFixed(1)+" known film hours · "+new Set(done.map(r=>r.item.kind)).size+" formats"+(ratings.length?" · ★ "+(ratings.reduce((a,b)=>a+b)/ratings.length).toFixed(1)+"/5":"")+(top?" · Top creator · "+top[0]:"")));
  }
  wrapped(false);
  panel.append(action("Month",()=>wrapped(true)),action("Year",()=>wrapped(false)),stats,node("h3","Collections & progress"),node("p","Use Progress & collections on a title to log it here."));
  if(profile&&!vault&&features.cloud&&readJournal().size)panel.append(action("Import older browser progress",importProgress));
  collections(panel);
  panel.append(action("Export library & progress · unencrypted JSON",exportLibrary));
  const liked=[...entries.values()].filter(i=>i.kind==="films"&&(i.score>=4||(!i.score&&i.saved))).slice(-500);
  box.textContent="Save archive films or rate them 4–5 stars to build your taste profile.";
  if(!liked.length){box.prepend(node("h3","Your story starts here","personality"));box.append(action("Explore films to get started",()=>{studio.close();window.openSearch("films")}));return}
  try{
    const data=await api("explore/taste",{ids:liked.map(i=>+i.id)});
    if(owner!==entries)return;
    const genres=new Map();let total=0;
    for(const item of data.items){
      const weight=entries.get(key(item)).score||2;
      for(const genre of item.genres){genres.set(genre,(genres.get(genre)||0)+weight);total+=weight}
    }
    const values=[...genres].sort((a,b)=>b[1]-a[1]).slice(0,7);
    if(!values.length)return;
    box.textContent="Top genres by weighted share · Select one to explore";
    const chart=node("div","","chart"),legend=node("div","");
    if(values.length>=3)radar(chart,values);
    values.forEach(([g,v],i)=>legend.append(action((i+1)+" · "+g+" "+Math.round(v/total*100)+"%",()=>recommend({query:g}))));
    chart.append(legend);box.append(chart);window.insights?.(box,data.items,values);
  }catch{box.textContent="Genre profile unavailable."}
}
el("dna").onclick=dna;
if(/^#films=\d{1,10}(,\d{1,10}){0,39}$/.test(location.hash)){
  const req=++sequence;
  api("explore/taste",{ids:location.hash.slice(7).split(",").map(Number)}).then(data=>{
    if(req!==sequence)return;
    window.resultsMode?.();items=data.items;el("heading").textContent="Shared films";
    el("more").hidden=el("minimum").hidden=true;draw();
    if(items.length===1)openItem(items[0]);
  }).catch(()=>el("note").textContent="Cannot load shared films.");
}
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
