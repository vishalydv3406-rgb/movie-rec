"use strict";
const feedback=el("feedback");
function run(fn){
  return async e=>{
    const b=e?.currentTarget;
    if(b)b.disabled=true;
    feedback.textContent="";
    try{await fn(e)}
    catch(err){feedback.textContent=err.status===404?"Private, missing or expired.":err.status===422?"Check your selection.":err.message}
    finally{if(b)b.disabled=false}
  };
}
function accountOptions(){
  el("options")?.remove();
  const box=node("div","","stack");box.id="options";
  el("accountTitle").after(box);
  if(!profile&&features.cloud){
    if(features.google&&!deviceOnly){
      const link=node("a","Continue with Google");
      link.href="/api/v1/google/start";link.className="google";box.append(link);
    }
    box.append(action(deviceOnly?"Use cloud account":"Unlock a device profile",()=>{
      deviceOnly=!deviceOnly;registration=false;authView();accountOptions();
    }));
  }
  if(profile){
    box.append(action("Export library · unencrypted JSON",exportLibrary));
    box.append(action(vault?"Delete device profile":"Delete account",async()=>{
      if(prompt("This permanently deletes this profile and its saved data. Type "+profile+" to confirm.")!==profile)return;
      try{
        if(vault)localStorage.removeItem(vault.name);
        else{
          await api("club/account?confirm="+encodeURIComponent(profile),null,"DELETE");
          localStorage.removeItem("rangmanch.journal.user."+profile);
        }
        storage.set("matinee.member","no");location.replace("/");
      }catch{el("message").textContent="Could not delete account."}
    }));
  }
}
function syncRecord(r){
  const {kind,id,title,subtitle,poster,minutes,director}=r.item;
  return api("club/progress",{kind,id:String(id),title,subtitle:String(subtitle||""),poster:poster||"",minutes,director:director||"",progress:r.progress,season:r.season,episode:r.episode,done:r.done,collection:r.list});
}
const importProgress=run(async()=>{
  const remote=new Map((await api("club/progress")).items);
  for(const [id,r] of readJournal())if(!remote.has(id))await syncRecord(r);
  localStorage.removeItem("rangmanch.journal.user."+profile);
  feedback.textContent="Imported browser progress. Existing cloud entries were preserved.";
});
function strip(list){
  const rail=node("div","","rail");
  list.forEach((i,n)=>{
    const b=card(i,n);b.onclick=()=>{studio.close();openItem(i)};rail.append(b);
  });
  return rail;
}
async function discussion(item){
  modal(item.title);
  const form=node("form","","stack"),body=node("textarea",""),spoiler=node("input","");
  spoiler.type="checkbox";body.required=true;body.maxLength=1200;body.placeholder="Write a review or join the discussion";
  form.append(body);field(form,"Contains spoilers",spoiler);
  form.append(node("button","Post as "+profile,"gold"));
  form.onsubmit=run(async e=>{
    e.preventDefault();
    await api("club/discussion/"+item.id,{body:body.value,spoiler:spoiler.checked});await discussion(item);
  });
  const posts=node("div","","stack");
  panel.append(node("p","Visible to all signed-in members. Your private notes stay separate."),form,posts);
  await run(async()=>{
    const result=await api("club/discussion/"+item.id);
    for(const post of result.items){
      const wrap=node("div","","thread");
      wrap.append(node("strong",post.username));
      const msg=node(post.spoiler?"details":"p","");
      if(post.spoiler)msg.append(node("summary","Reveal spoiler"));
      msg.append(post.body);wrap.append(msg);
      if(post.mine)wrap.append(action("Remove",run(async()=>{
        await api("club/post/"+post.id,null,"DELETE");wrap.remove();
      })));
      posts.append(wrap);
    }
  })();
}
function member(name){
  return run(async()=>{
    const path="club/members/"+encodeURIComponent(name);
    const person=await api(path);
    modal(person.avatar+" "+person.name);
    panel.append(action("← Club",club),node("p","@"+person.username));
    if(profile!==person.username)panel.append(action(person.following?"Unfollow":"Follow",run(async()=>{
      await api(path+"?enabled="+!person.following,{});member(name);
    })));
    panel.append(strip(person.items));
  })();
}
const club=run(async()=>{
  await restored;
  modal("Rangmanch Club");
  const box=node("div","","stack");
  panel.append(box);
  box.append(action("Discovery chat",chat),action("Group picks",()=>ask(true)));
  if(features.calendar)box.append(action("Release calendar",()=>calendar()));
  if(!profile||vault||!features.cloud){
    box.append(node("p",features.cloud?"Sign in with a cloud account for voting, discussions and public playlists.":"Cloud features are unavailable. Local profiles and group picks still work."));
    if(!profile)box.append(action("Sign in",()=>{studio.close();el("login").click()}));
    return;
  }
  const me=await api("club/profile");
  box.append(node("h3","@"+profile),node("p","Choose films to share on your profile. Other library entries stay private."));
  const avatar=options("Avatar",Object.fromEntries(["🎬","🎭","🎧","📚","🍿","🌌"].map(v=>[v,v])),box);
  avatar.value=me.avatar;
  const visible=node("input","");visible.type="checkbox";visible.checked=me.public;field(box,"Publish profile to members",visible);
  const selectedIds=new Set(me.playlist);
  const choices=node("details","");choices.append(node("summary","Playlist · choose up to 40 saved films"));
  const films=new Map([...entries.values()].filter(i=>i.kind==="films"&&i.saved).map(i=>[+i.id,i]));
  if(me.playlist.length)for(const i of (await api("explore/taste",{ids:me.playlist})).items)films.set(+i.id,i);
  for(const [id,i] of films){
    const c=node("input","");c.type="checkbox";c.checked=selectedIds.has(id);
    c.onchange=()=>c.checked?selectedIds.add(id):selectedIds.delete(id);field(choices,i.title,c);
  }
  box.append(choices,action("Save profile",run(async()=>{
    await api("club/profile",{avatar:avatar.value,public:visible.checked,playlist:[...selectedIds]});
    feedback.textContent="Profile saved.";
  })));
  const user=node("input","");user.placeholder="Find a public username";
  box.append(user,action("Find member",()=>member(user.value.trim())));
  for(const name of me.following)box.append(action("@"+name,()=>member(name)));
  const ids=items.filter(i=>i.kind==="films").slice(0,8).map(i=>+i.id);
  box.append(node("h3","Movie night"));
  if(ids.length>1)box.append(action("Start a vote on the first "+ids.length+" films in the current results",run(async()=>{
    const result=await api("club/rooms",{ids});room(result.code);
  })));
  const code=node("input","");code.placeholder="Room code";
  box.append(code,action("Join room",()=>room(code.value.trim())));
});
el("club").onclick=club;
let poll;
studio.addEventListener("close",()=>clearTimeout(poll));
function room(code){
  if(!/^[\w-]{32}$/.test(code)){feedback.textContent="Enter a valid room code.";return}
  modal("Movie night");
  const box=node("div","","stack");
  panel.append(node("p","Share this invite with friends. Anyone with the code and an account can vote for 24 hours. Totals refresh every 4 seconds."),node("small",code),action("Copy invite",run(async()=>{
    await navigator.clipboard.writeText(location.origin+"/#vote="+code);feedback.textContent="Invite copied.";
  })),box);
  let revision=0,last="";
  const update=run(async choice=>{
    const seq=++revision;
    clearTimeout(poll);
    const result=await api("club/rooms/"+code+(choice?"/"+choice:""),choice?{}:null);
    if(!box.isConnected||!studio.open||seq!==revision)return;
    const data=JSON.stringify(result);
    if(data!==last)box.replaceChildren(...result.items.map(i=>action((result.mine===+i.id?"✓ ":"")+i.title+" · "+i.votes,()=>update(i.id))));
    last=data;poll=setTimeout(()=>{if(box.isConnected&&studio.open)update()},4000);
  });
  update();
}
function invite(){
  const code=location.hash.match(/^#vote=([\w-]{32})$/)?.[1];
  if(code)sessionStorage.setItem("vr.vote",code);
  const pending=sessionStorage.getItem("vr.vote");
  if(pending&&profile&&!vault){
    sessionStorage.removeItem("vr.vote");history.replaceState(null,"","/");room(pending);
  }else if(code)club();
}
restored.then(invite);
el("account").addEventListener("close",()=>{if(profile)invite()});

function calendar(kind="movies"){
  modal("Release calendar");
  const controls=node("div","","actions");
  for(const [id,name] of [["movies","Movies"],["series","TV episodes"]]){
    const btn=action(name,()=>calendar(id));btn.setAttribute("aria-pressed",String(kind===id));
    if(kind===id)btn.classList.add("gold");
    controls.append(btn);
  }
  const box=node("div","Loading dates…","stack");
  box.role="status";
  panel.append(controls,node("p",kind==="movies"?"Selected upcoming films · Dates vary by region and may change.":"US broadcast schedule · Next four days · TVmaze"),box);
  run(async()=>{
    let releases;
    try{releases=await api("releases?kind="+kind)}
    catch{box.replaceChildren(node("p","Schedule temporarily unavailable."),action("Retry",()=>calendar(kind)));return}
    if(!box.isConnected)return;
    box.replaceChildren();
    if(!releases.length)box.textContent="No upcoming dates in this feed. Try the other schedule.";
    const sources=node("p","");
    for(const region of ["Hindi","American"]){
      for(const year of new Set(releases.filter(r=>r.source===region).map(r=>r.release_date.slice(0,4)))){
        const a=node("a",region+" "+year+" · Wikipedia ↗");
        a.href="https://en.wikipedia.org/wiki/List_of_"+region+"_films_of_"+year;
        a.target="_blank";a.rel="noopener noreferrer";sources.append(a,"  ");
      }
    }
    if(sources.childElementCount)box.append(sources);
    for(const i of releases){
      const row=node("div","","release");
      const date=new Date(i.release_date+"T12:00:00");
      row.append(node("small",date.toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"})+" · "+i.source+(i.snapshot?" · Saved listing":"")));
      const download=node("a","Add release reminder");
      const day=i.release_date.replaceAll("-","");
      const title=i.label.replace(/[\r\n,;\\]/g," ");
      const stamp=new Date().toISOString().replace(/[-:]/g,"").slice(0,15)+"Z";
      download.href="data:text/calendar;charset=utf-8,"+encodeURIComponent(["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Rangmanch//EN","BEGIN:VEVENT","UID:"+i.uid+"@rangmanch","DTSTAMP:"+stamp,"DTSTART;VALUE=DATE:"+day,"SUMMARY:"+title,"BEGIN:VALARM","ACTION:DISPLAY","TRIGGER:-P1D","DESCRIPTION:"+title,"END:VALARM","END:VEVENT","END:VCALENDAR",""].join("\r\n"));
      download.download="release-"+day+".ics";
      row.append(action(i.label,()=>choose(kind==="movies"?"cinema":"series",i.title)),download);box.append(row);
    }
  })();
}
async function chat(){
  modal("Ask Rangmanch");
  const waiting=node("p","Opening chat…");panel.append(waiting);
  await restored;
  if(!waiting.isConnected||!studio.open)return;
  waiting.remove();
  const log=node("div","","stack"),form=node("form","","stack"),q=node("input","");
  const turns=[];let context={},last=[];
  let worker,cancel;
  function dispose(){
    worker?.terminate();worker=null;cancel?.();cancel=null;
  }
  studio.addEventListener("close",dispose,{once:true});
  const catalog=options("Catalog",{auto:"Auto-detect",films:"Movies",series:"Series",anime:"Anime",music:"Music",novels:"Novels"},form);
  const choices={archive:"Archive matches",device:"On-device generative AI · 390 MB"};
  if(features.free_ai)choices.cloud="Free cloud AI";
  else if(features.ai&&profile&&!vault)choices.cloud="Cloud AI";
  const mode=options("Mode",choices,form);
  if(choices.cloud)mode.value="cloud";
  const examples={auto:"I liked Interstellar",films:"Hindi comedies under two hours",series:"Mirzapur 2",anime:"Naruto",music:"Arijit Singh",novels:"Harry Potter"};
  q.ariaLabel="Ask for a recommendation";
  catalog.onchange=()=>{
    q.placeholder=examples[catalog.value];
    last=[];context={};turns.length=0;
    const external=!["auto","films"].includes(catalog.value);
    if(external&&choices.cloud)mode.value="cloud";
    mode.onchange();
  };
  const hint=node("small","");form.append(hint);
  mode.onchange=()=>{
    dispose();
    turns.length=0;
    hint.textContent=mode.value==="device"?"First send downloads SmolLM2 (~390 MB, cached when possible). Search runs on Rangmanch. Your browser generates an English explanation locally. Best on desktop.":
      mode.value==="cloud"?"Sends public title details and filters to "+(features.free_ai?"APIAIFree":"the configured AI service")+". Title searches use the selected catalog.":"Instant results from the film archive.";
    send.textContent=mode.value==="device"?"Load model & send":"Send";
  };
  function explain(msg,text,pick){
    return new Promise((resolve,reject)=>{
      worker??=new Worker("/assets/local-ai.js?v=1",{type:"module"});
      cancel=reject;
      worker.onerror=reject;
      worker.onmessage=({data})=>{
        if(data.failed)reject();
        else if(data.answer)resolve(data.answer);
        else msg.textContent=data.writing?"Writing on this device…":"Loading model · "+data.progress+" MB";
      };
      worker.postMessage({query:text,film:[pick.title,pick.subtitle,...pick.genres,pick.minutes+" minutes"].join(", ")});
    });
  }
  q.maxLength=280;q.required=true;q.placeholder="Films like Interstellar";
  const send=node("button","Send","gold");
  catalog.onchange();form.append(q,send);panel.append(node("p","Tell me a film you liked for one pick in each catalog. Or select a single catalog below."),action("Advanced movie filters",()=>{dispose();ask()}),log,form);
  log.setAttribute("aria-live","polite");
  form.onsubmit=run(async e=>{
    e.preventDefault();if(send.disabled)return;
    const text=q.value.trim();if(!text)return;
    q.value="";
    if(text.toLowerCase()==="reset"){turns.length=0;last=[];context={};log.replaceChildren();return}
    send.disabled=true;mode.disabled=true;catalog.disabled=true;
    try{
      const more=/^(more|another|next)\b/i.test(text);
      const detected=/\b(anime|movies?|films?|series|tv shows?|shows?(?! me\b)|songs?|music|tracks?|albums?|novels?|books?)\b/i.exec(text)?.[0].toLowerCase();
      const inferred=!detected?context.kind||"films":detected==="anime"?"anime":/song|music|track|album/.test(detected)?"music":/novel|book/.test(detected)?"novels":/series|show/.test(detected)?"series":"films";
      const liked=/^(?:i\s+)?(?:really\s+)?(?:liked?|loved?|enjoyed|just watched|watched|my favou?rite (?:movie|film) is)\s+/i.test(text);
      const together=catalog.value==="auto"&&mode.value==="cloud"&&features.free_ai&&(liked||more&&context.mix);
      const target=together?"films":catalog.value==="auto"?inferred:catalog.value;
      if(target!==context.kind){context={};last=[];turns.length=0}
      turns.push(text);log.append(node("strong",text));
      if(target!=="films"){
        if(mode.value!=="cloud"||!features.free_ai){
          log.append(node("p","Choose Free cloud AI for other catalogs. Archive and device modes cover movies."));return
        }
        const prompt=more&&context.query?context.query:text;
        const msg=node("p","Finding picks in "+labels[target]+"…");log.append(msg);
        try{
          const data=await api("assistant/free",{kind:target,query:prompt,skip:more?last.slice(-40).map(i=>i.id):[]});
          context={kind:target,query:prompt};last=more?[...last,...data.items]:data.items;
          msg.textContent=data.answer?"Cloud AI · "+data.answer:!data.items.length?"No more matches. Try another title or theme.":data.busy?"AI is busy. Here are catalog matches.":"Cloud AI unavailable. Here are catalog matches.";
          if(data.items.length)log.append(strip(data.items));
        }catch(err){msg.textContent=err.status===429?"Please wait a minute before asking again.":"Catalog temporarily unavailable. Try again."}
        return
      }
      if(liked||/\b(watched|like|similar to|loved)\b/i.test(text)){context={};last=[]}
      const query=more?context.query||"":text;
      const body={...context,query,exclude:more?last.filter(i=>i.kind==="films").slice(-500).map(i=>+i.id):[]};
      delete body.mix;
      delete body.kind;
      if(/\d/.test(text))delete body.minutes;
      if(/\b(in|hindi|english|korean|japanese)\b/i.test(text))delete body.language;
      if(!more&&/[a-z]/i.test(text)&&!/(under|minutes|hours|^in )/i.test(text))delete body.mood;
      const result=await api("explore",body);
      if(together&&result.anchor&&result.items.length){
        const previous=more?last:[];
        const seen=[...entries.keys(),...previous.map(key)].slice(-600);
        const favorites=[...entries.values()].filter(i=>i.kind==="films"&&i.score>=4).slice(-30).map(i=>+i.id);
        const mix=await api("explore/mix",{anchor:result.anchor,candidates:result.items.map(i=>+i.id),favorites,seen});
        context={query,kind:"films",mix:true};last=[...previous,...mix.items];
        const group=node("section","","tasteMix");
        group.append(node("h3","Because you liked "+mix.title));
        for(const item of mix.items){
          const b=action("",()=>{
            const pos=studio.scrollTop;
            openItem(item);
            detail.addEventListener("close",()=>{
              if(panel.contains(group)&&!studio.open&&!detail.open){
                studio.showModal();studio.scrollTop=pos;b.focus({preventScroll:true});
              }
            },{once:true});
          });
          b.className="mixPick";
          const copy=node("span","");
          copy.append(node("small",item.kind==="films"?"Movie":labels[item.kind]),node("strong",item.title),node("small",[item.subtitle,item.connection].filter(Boolean).join(" · ")),node("span",item.reason));
          b.append(coverImage(item),copy);group.append(b);
        }
        log.append(group);
        group.scrollIntoView({block:"start"});
        const movie=mix.items[0];
        api("assistant/free",{kind:"films",ids:[+movie.id],anchor:result.anchor,query}).then(data=>{
          if(data.answer&&group.isConnected)group.append(node("p","Cloud AI · "+data.answer));
        }).catch(()=>{});
        return;
      }
      if(together&&!result.anchor)log.append(node("p","I couldn’t identify that film in the archive. Try the exact title and year. Here are search matches."));
      const picks=result.items.slice(0,5);
      context={kind:target,query,minutes:result.minutes,language:result.language,mood:result.mood,seeds:result.anchor?[result.anchor]:body.seeds||[]};
      last=more?[...last,...picks]:picks;
      const msg=node("p",picks.length?"Try "+picks[0].title+" · "+picks[0].why:"No matches. Try resetting your filters.");
      log.append(msg,strip(picks));
      if(mode.value==="device"&&picks.length&&form.isConnected&&studio.open){
        const original=msg.textContent;
        msg.textContent="Preparing on-device AI…";
        const stop=action("Cancel generation",dispose);log.append(stop);
        try{
          const answer=await explain(msg,text,picks[0]);
          msg.textContent=picks[0].title+" · On-device AI · "+answer;
          send.textContent="Send";
        }catch{dispose();msg.textContent=original+" · Local generation stopped or unavailable."}
        finally{cancel=null;stop.remove()}
      }else if(mode.value==="cloud"&&picks.length){
        const original=msg.textContent;msg.textContent="Writing your recommendation…";
        try{
          const ids=picks.map(i=>+i.id);
          const data=features.free_ai?await api("assistant/free",{kind:target,query,ids}):await api("assistant",{turns:turns.slice(-6),ids});
          msg.textContent=data.answer?"Cloud AI · "+data.answer:original+" · Cloud AI unavailable."
        }
        catch(err){msg.textContent=original+(err.status===429?" · AI limit reached. Try again in a minute.":" · Cloud AI unavailable. Try on-device generative AI.")}
      }
    }finally{send.disabled=false;mode.disabled=false;catalog.disabled=false;if(form.isConnected&&studio.open){q.focus({preventScroll:true});log.querySelector(":scope > strong:last-of-type")?.scrollIntoView({block:"start"})}}
  });q.focus();
}
