"use strict";
// Small DOM helpers keep interactive controls and accessible names together.
const spot = el("spot"),
  menu = el("menu"),
  stage = el("stage"),
  reduce = matchMedia("(prefers-reduced-motion: reduce)");
const homeItems = items.slice(),
  archiveHeading = el("heading").textContent;
const historyTitles = [],
  recent = [],
  recommendations = [],
  credits = new Map(),
  night = [];
let owner,
  toastTimer,
  hoverTimer,
  hoverPanel,
  activeItem,
  backdropVersion = 0;
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#v-" + name);
  svg.classList.add("line");
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}
function symbol(b, name) {
  b.querySelector("svg")?.remove();
  b.dataset.icon = name;
  b.prepend(icon(name));
}
function tool(name, label, fn, show = false) {
  const b = action(show ? label : "", fn);
  b.title = label;
  b.ariaLabel = label;
  if (!show) b.className = "round";
  symbol(b, name);
  return b;
}
document
  .querySelectorAll("[data-icon]")
  .forEach((b) => symbol(b, b.dataset.icon));
function notice(message) {
  clearTimeout(toastTimer);
  const box = el("toast");
  (document.querySelector("dialog[open]") || document.body).append(box);
  box.hidden = false;
  box.textContent = message;
  toastTimer = setTimeout(() => (box.hidden = true), 2400);
}
function resultsMode(q) {
  hideHover();
  spot.close();
  menu.hidden = true;
  document.body.classList.remove("home");
  el("grid").classList.remove("rail");
  el("mainnav").querySelector("a").removeAttribute("aria-current");
  if (q && historyTitles[0] !== q) {
    historyTitles.unshift(q);
    historyTitles.splice(6);
  }
  window.scrollTo({ top: 0, behavior: "instant" });
}
if (
  document.body.classList.contains("home") &&
  !location.hash.startsWith("#films=")
) {
  document.body.classList.add("home");
  el("grid").classList.add("rail");
}
function openSearch(k = "all") {
  menu.hidden = true;
  studio.close();
  hideHover();
  if (!spot.open) spot.showModal();
  input.value = "";
  el("history").replaceChildren(
    ...historyTitles.map((t) => action(t, () => choose(k, t))),
  );
  document.querySelector('[data-kind="' + k + '"]').click();
  input.placeholder =
    k === "all"
      ? "Search a title, artist or mood…"
      : "Search " + labels[k].toLowerCase() + "…";
  input.focus();
}
document
  .querySelectorAll("[data-open]")
  .forEach((b) => (b.onclick = () => openSearch(b.dataset.open)));
document.querySelectorAll("[data-act]").forEach(
  (b) =>
    (b.onclick = () => {
      spot.close();
      el(b.dataset.act).click();
    }),
);
el("accountMenu").onclick = () => {
  menu.hidden = !menu.hidden;
  el("accountMenu").setAttribute("aria-expanded", String(!menu.hidden));
  el("theme").lastChild.textContent = "Theme · " + document.body.dataset.theme;
  if (!menu.hidden) el("login").focus();
};
el("exit").onclick = () => el("logout").click();
document.addEventListener("click", (e) => {
  if (!e.target.closest("#accountMenu,[data-act=accountMenu]")) {
    menu.hidden = true;
    el("accountMenu").setAttribute("aria-expanded", "false");
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    menu.hidden = true;
    hideHover();
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    detail.close();
    el("account").close();
    openSearch();
  }
});
const scrollHeader = () => {
  document.body.classList.toggle("scrolled", scrollY > 35);
  hideHover();
};
addEventListener("scroll", scrollHeader, { passive: true });
scrollHeader();
el("past").onclick = () => {
  modal("Viewing history");
  const watched = [...journal.values()]
    .filter((r) => r.done)
    .sort((a, b) => b.done - a.done)
    .map((r) => r.item);
  panel.append(
    node(
      "p",
      watched.length
        ? "Completed titles"
        : "Mark a title finished in Progress & collections to see it here.",
    ),
    strip(watched),
  );
  if (recent.length)
    panel.append(node("h3", "Explored this session"), strip(recent));
};
const highlights = [
  [
    157336,
    "tt0816692",
    "Interstellar",
    "2014",
    8.1,
    169,
    "Sci-Fi · Adventure",
    el("pitch").textContent,
    "82 101 131",
  ],
  [
    129,
    "tt0245429",
    "Spirited Away",
    "2001",
    8.3,
    125,
    "Animation · Fantasy",
    "A wrong turn takes Chihiro into a bathhouse of spirits. To save her parents, she must find work and hold on to her name.",
    "139 53 31",
  ],
  [
    603,
    "tt0133093",
    "The Matrix",
    "1999",
    7.9,
    136,
    "Sci-Fi · Action",
    "A hacker follows a stranger into a hidden world, where the rules of reality are waiting to be rewritten.",
    "24 91 65",
  ],
  [
    120467,
    "tt2278388",
    "The Grand Budapest Hotel",
    "2014",
    8,
    99,
    "Comedy · Drama",
    "At a mountain hotel between the wars, a concierge and his lobby boy become entangled in a dispute over a priceless painting.",
    "135 60 84",
  ],
].map(([id, imdb, title, subtitle, rating, minutes, genre, pitch, tint]) => ({
  kind: "films",
  id: String(id),
  imdb,
  title,
  subtitle,
  rating,
  minutes,
  genre,
  pitch,
  tint,
  poster: "https://images.metahub.space/poster/small/" + imdb + "/img",
}));
let current = 0,
  paused = reduce.matches,
  tick = performance.now(),
  elapsed = 0;
const front = () => highlights[current];
const duration = (m) =>
  m
    ? (
        (m >= 60 ? Math.floor(m / 60) + "h " : "") +
        (m % 60 ? (m % 60) + "m" : "")
      ).trim()
    : "";
function backdrop(i) {
  const id =
    i.imdb ||
    i.poster?.match(/tt\d{6,12}/)?.[0] ||
    (/^tt\d+$/.test(i.id) ? i.id : "");
  return id
    ? "https://images.metahub.space/background/" + (matchMedia("(max-width:680px)").matches ? "small/" : "medium/") + id + "/img"
    : i.poster;
}
function ambient(img) {
  if (!img.complete || !img.naturalWidth || !img.classList.contains("current"))
    return;
  try {
    const c = document.createElement("canvas");
    c.width = c.height = 8;
    const ctx = c.getContext("2d");
    ctx.drawImage(img, 0, 0, 8, 8);
    const data = ctx.getImageData(0, 0, 8, 8).data;
    const rgb = [0, 1, 2].map((j) =>
      Math.round(
        data.reduce((sum, n, i) => (i % 4 === j ? sum + n : sum), 0) / 64,
      ),
    );
    stage.style.setProperty("--ambient", rgb.join(" "));
  } catch {
    /* Artwork without CORS keeps the curated accent. */
  }
}
function updateSaved() {
  const saved = entries.get(key(front()))?.saved;
  const b = el("add");
  symbol(b, saved ? "check" : "plus");
  b.title = b.ariaLabel = saved ? "Remove from library" : "Add to library";
  const seed = [...entries.values()].find(
    (i) =>
      i.kind === "films" &&
      i.id !== front().id &&
      i.score >= 4 &&
      i.genres?.some((g) => front().genre.includes(g)),
  );
  el("reason").textContent = seed
    ? "You liked " +
      seed.title +
      " · More " +
      seed.genres.find((g) => front().genre.includes(g))
    : "";
}
function feature(index) {
  current = (index + highlights.length) % highlights.length;
  elapsed = 0;
  const i = front(),
    seq = ++backdropVersion;
  const old = el("scenes").querySelector(".current");
  if ((old.currentSrc || old.src) !== backdrop(i) && !(seq === 1 && old.srcset)) {
    const img = new Image();
    img.alt = "";
    img.crossOrigin = "anonymous";
    img.classList.toggle("reverse", current === 0);
    img.onload = () => {
      if (seq !== backdropVersion) return;
      el("scenes").append(img);
      requestAnimationFrame(() => {
        img.classList.add("current");
        old.classList.remove("current");
        ambient(img);
        setTimeout(() => old.remove(), 920);
      });
    };
    img.onerror = () => {
      if (seq === backdropVersion) {
        img.removeAttribute("crossorigin");
        if(img.src===i.poster){img.onerror=null;img.src=titleArt(i)}
        else img.src=i.poster;
      }
    };
    img.src = backdrop(i);
  } else {
    ambient(old);
    old.onload = () => ambient(old);
    const sources = [backdrop(i), i.poster, titleArt(i)];
    function recover(){
      if(seq!==backdropVersion || !sources.length)return;
      old.removeAttribute("srcset");
      old.removeAttribute("crossorigin");
      old.src=sources.shift();
    }
    old.onerror=recover;
    if(old.complete&&!old.naturalWidth)recover();
  }
  el("feature").textContent = i.title;
  el("feature").classList.toggle("long", i.title.length > 17);
  el("facts").replaceChildren(
    node("strong", "★ " + i.rating),
    i.subtitle,
    node("i", ""),
    duration(i.minutes),
    node("i", ""),
    i.genre,
  );
  el("pitch").textContent = i.pitch;
  el("counter").textContent = "0" + (current + 1);
  Array.from(el("markers").children).forEach((m, n) => {
    m.classList.toggle("active", n === current);
    m.setAttribute("aria-pressed", String(n === current));
  });
  stage.style.setProperty("--elapsed", "0%");
  updateSaved();
}
function playFilm(i) {
  window.playRequest = i;
  openItem(i);
  if (!el("video").childElementCount) el("video").append(node("p", "Looking for a trailer…"));
  setTimeout(() => {
    if (window.playRequest === i && el("video").querySelector("p"))
      el("video").replaceChildren(
        node("p", "Use the YouTube link above to find a trailer."),
      );
  }, 6000);
}
function saveFilm(i) {
  change({ saved: !entries.get(key(i))?.saved }, i);
}
function similarFilm(i) {
  recommend({ query: "Movies like " + i.title, seeds: [+i.id] });
}
highlights.forEach((i, n) => {
  const b = action("", () => feature(n));
  b.ariaLabel = "Show " + i.title;
  el("markers").append(b);
});
el("prev").onclick = () => feature(current - 1);
el("next").onclick = () => feature(current + 1);
el("trailer").onclick = () => playFilm(front());
el("info").onclick = () => openItem(front());
el("add").onclick = () => saveFilm(front());
el("similar").onclick = () => similarFilm(front());
function pause() {
  symbol(el("pause"), paused ? "play" : "pause");
  el("pause").ariaLabel = paused ? "Play slideshow" : "Pause slideshow";
  stage.classList.toggle("paused", paused);
}
el("pause").onclick = () => {
  paused = !paused;
  pause();
};
pause();
feature(0);
let touchX;
stage.addEventListener("touchstart", (e) => (touchX = e.touches[0].clientX), {
  passive: true,
});
stage.addEventListener(
  "touchend",
  (e) => {
    const d = e.changedTouches[0].clientX - touchX;
    if (Math.abs(d) > 55) feature(current - Math.sign(d));
  },
  { passive: true },
);
setInterval(() => {
  const now = performance.now(),
    delta = now - tick;
  tick = now;
  if (
    paused ||
    document.hidden ||
    !document.body.classList.contains("home") ||
    scrollY > stage.offsetHeight ||
    document.querySelector(
      "dialog[open],#stage button:hover,#stage :focus-visible",
    )
  )
    return;
  elapsed += Math.min(delta, 200);
  stage.style.setProperty("--elapsed", elapsed / 90 + "%");
  if (elapsed >= 9000) feature(current + 1);
}, 90);
function controls(rail, box, label, list) {
  const step = (dir) =>
    rail.scrollBy({
      left: dir * rail.clientWidth * 0.85,
      behavior: reduce.matches ? "instant" : "smooth",
    });
  const view = action("View all", () => {
    const rows = list().slice();
    resultsMode();
    sequence++;
    browsingLibrary = false;
    items = rows;
    el("heading").textContent = label;
    el("note").textContent = rows.length + " titles";
    el("minimum").hidden = el("more").hidden = true;
    el("connections").replaceChildren();
    draw();
  });
  view.className = "view";
  box.append(
    view,
    tool("chevron-left", "Previous · " + label, () => step(-1)),
    tool("chevron-right", "Next · " + label, () => step(1)),
  );
  rail.tabIndex = 0;
  rail.ariaLabel = label;
}
controls(el("grid"), el("firstControls"), archiveHeading, () => homeItems);
document.addEventListener("keydown", (e) => {
  const r = e.target.closest(".rail");
  if (!r || !["ArrowRight", "ArrowLeft"].includes(e.key)) return;
  e.preventDefault();
  const next = e.key === "ArrowRight";
  const target =
    e.target === r
      ? r.firstElementChild
      : next
        ? e.target.nextElementSibling
        : e.target.previousElementSibling;
  target?.focus();
});
let drag;
document.addEventListener("pointerdown", (e) => {
  const r = e.target.closest(".rail");
  if (r && e.pointerType === "mouse" && e.button === 0)
    drag = { r, x: e.clientX, left: r.scrollLeft };
});
document.addEventListener("dragstart", (e) => {
  if (e.target.closest(".rail")) e.preventDefault();
});
document.addEventListener("pointermove", (e) => {
  if (!drag || (Math.abs(e.clientX - drag.x) < 6 && !drag.moved)) return;
  drag.moved = true;
  hideHover();
  drag.r.classList.add("dragging");
  drag.r.scrollLeft = drag.left + drag.x - e.clientX;
});
function endDrag() {
  drag?.r.classList.remove("dragging");
  drag = null;
}
document.addEventListener("pointerup", () => setTimeout(endDrag, 0));
document.addEventListener("pointercancel", endDrag);
document.addEventListener(
  "click",
  (e) => {
    if (drag?.moved) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  },
  true,
);
function shelf(name, list) {
  const section = node("section", "", "shelf"),
    heading = node("div", "", "bar"),
    box = node("div", "", "controls");
  const rail = node("div", "", "rail");
  heading.append(node("h2", name), box);
  rail.append(...list.map((i, n) => card(i, n + 6)));
  controls(rail, box, name, () => list);
  section.append(heading, rail);
  return section;
}
const shelves = el("shelves"),
  personal = node("div", ""),
  catalogRows = node("div", ""),
  recents = node("div", "");
function band(label, title, actions, cls = "") {
  const box = node("section", "", "band " + cls),
    buttons = node("div", "", "actions");
  buttons.append(...actions);
  box.append(node("small", label), node("h2", title), buttons);
  return box;
}
shelves.append(
  personal,
  band("EVERY MOOD HAS A STORY", "What’s on tonight?", [
    tool("shuffle", "Roulette", () => games(false), true),
    tool("eye-off", "Mystery screening", () => games(true), true),
    tool("users", "Group picks", () => ask(true), true),
    tool("calendar-days", "Release calendar", () => calendar(), true),
    tool("calendar-days", "Plan a night", () => planner(), true),
  ]),
  catalogRows,
  band(
    "YOUR TASTE, IN DETAIL",
    "Entertainment DNA",
    [tool("dna", "See my DNA", dna, true)],
    "dnaBand",
  ),
  recents,
);
let lastSeeds = "";
function personalize() {
  if (owner !== profile) {
    owner = profile;
    recent.length =
      historyTitles.length =
      recommendations.length =
      night.length =
        0;
    credits.clear();
    recents.replaceChildren();
    lastSeeds = "";
  }
  el("avatar").textContent = (profile || "V").charAt(0).toUpperCase();
  el("exit").hidden = !profile;
  updateSaved();
  const saved = [...entries.values()].filter((i) => i.saved);
  const seeds = [...entries.values()]
    .filter((i) => i.kind === "films" && i.score >= 4)
    .slice(-20);
  const signature = JSON.stringify([owner, saved.map(key), seeds.map(key)]);
  if (lastSeeds === signature) return;
  lastSeeds = signature;
  personal.replaceChildren();
  if (saved.length)
    personal.append(shelf("Your watchlist", saved.slice().reverse()));
  if (seeds.length)
    api("explore", {
      seeds: seeds.map((i) => +i.id),
      exclude: saved
        .filter((i) => i.kind === "films")
        .slice(-500)
        .map((i) => +i.id),
    })
      .then((d) => {
        if (signature === lastSeeds && d.items.length)
          personal.prepend(
            shelf(
              seeds.length === 1
                ? "Because you loved " + seeds[0].title
                : "Made for you",
              d.items,
            ),
          );
      })
      .catch(() => {});
}
restored.then(personalize);
addEventListener("librarychange", personalize);
const shelfObserver = new IntersectionObserver(
  (events) => {
    if (!events.some((e) => e.isIntersecting)) return;
    shelfObserver.disconnect();
    api("explore/shelves")
      .then((data) => {
        for (const [title, list] of Object.entries(data))
          catalogRows.append(shelf(title, list));
      })
      .catch(() =>
        catalogRows.append(
          action("Retry collections", () => shelfObserver.observe(shelves)),
        ),
      );
  },
  { rootMargin: "500px" },
);
shelfObserver.observe(shelves);

function hideHover() {
  clearTimeout(hoverTimer);
  hoverPanel?.remove();
  hoverPanel = null;
}
function quickPanel(btn) {
  const item = btn.media;
  if (
    !item ||
    drag ||
    !btn.matches(":hover") ||
    document.querySelector("dialog[open]")
  )
    return;
  hideHover();
  const box = (hoverPanel = node("aside", "", "preview"));
  const rect = btn.getBoundingClientRect();
  const photo = action("", () => openItem(item));
  photo.ariaLabel = "More about " + item.title;
  photo.style.backgroundImage =
    "url(" + JSON.stringify(backdrop(item) || "") + ")";
  photo.append(node("strong", item.title));
  const row = node("div", "", "actions");
  const quick = (name, label, fn) =>
    tool(name, label, () => {
      hideHover();
      fn();
    });
  row.append(
    quick("play", "Watch trailer", () => playFilm(item)),
    quick(
      entries.get(key(item))?.saved ? "check" : "plus",
      "Toggle watchlist",
      () => saveFilm(item),
    ),
    quick("heart", "Love · Rate 5 stars", () => change({ score: 5 }, item)),
    quick("thumbs-down", "Dislike · Rate 1 star", () =>
      change({ score: 1 }, item),
    ),
  );
  if (item.kind === "films")
    row.append(quick("sparkles", "Find similar", () => similarFilm(item)));
  row.append(quick("info", "More details", () => openItem(item)));
  box.append(
    photo,
    row,
    node(
      "p",
      [
        item.subtitle,
        item.rating ? "★ " + item.rating : "",
        duration(item.minutes),
        item.why || item.genres?.slice(0, 2).join(" · "),
      ]
        .filter(Boolean)
        .join(" · "),
    ),
  );
  document.body.append(box);
  box.style.left =
    Math.max(
      12,
      Math.min(
        innerWidth - box.offsetWidth - 12,
        rect.left + rect.width / 2 - box.offsetWidth / 2,
      ),
    ) + "px";
  box.style.top =
    Math.max(
      10,
      Math.min(
        innerHeight - box.offsetHeight - 14,
        rect.top + (rect.height - box.offsetHeight) / 2,
      ),
    ) + "px";
  box.onmouseleave = hideHover;
}
document.addEventListener("mouseover", (e) => {
  const b = e.target.closest(".film");
  if (
    !b ||
    b.contains(e.relatedTarget) ||
    !matchMedia("(hover:hover) and (min-width:900px)").matches
  )
    return;
  clearTimeout(hoverTimer);
  hoverTimer = setTimeout(() => quickPanel(b), 260);
});
addEventListener("resize", hideHover);
document.addEventListener(
  "scroll",
  (e) => {
    if (e.target.classList?.contains("rail")) hideHover();
  },
  true,
);
let detailOrigin;
function present(i) {
  hideHover();
  spot.close();
  studio.close();
  if (!detail.open) {
    detailOrigin = document.activeElement
      ?.closest(".film")
      ?.getBoundingClientRect();
    if (!location.hash.startsWith("#films="))
      history.pushState({ overlay: true }, "", location.href);
  }
  if (history.state?.overlay)
    history.replaceState(
      { overlay: true },
      "",
      location.pathname +
        location.search +
        (i.kind === "films" ? "#films=" + i.id : ""),
    );
  const origin = detailOrigin;
  detail.style.transformOrigin = origin
    ? origin.left +
      origin.width / 2 -
      innerWidth / 2 +
      "px " +
      (origin.top - innerHeight / 2) +
      "px"
    : "center";
  if (!reduce.matches && !detail.open)
    detail.animate(
      [
        { opacity: 0, transform: "translateY(22px) scale(.86)" },
        { opacity: 1, transform: "none" },
      ],
      { duration: 340, easing: "cubic-bezier(.16,.8,.28,1)" },
    );
  el("vista").style.backgroundImage =
    "url(" + JSON.stringify(backdrop(i) || "") + ")";
  el("story").textContent = i.pitch || "";
  el("why").textContent = i.why ? "Why this pick · " + i.why : "";
  const at = recent.findIndex((r) => key(r) === key(i));
  if (at >= 0) recent.splice(at, 1);
  recent.unshift(i);
  recent.splice(16);
  recents.replaceChildren(shelf("Recently explored", recent));
  el("nightAdd")?.remove();
  if (i.kind === "films") {
    const b = tool(
      "calendar-days",
      "Plan a night",
      () => {
        detail.close();
        planner(i);
      },
      true,
    );
    b.id = "nightAdd";
    el("related").after(b);
  }
}
function dismissFeature() {
  window.playRequest = null;
  if (history.state?.overlay) history.back();
  else if (location.hash.startsWith("#films="))
    history.replaceState(null, "", location.pathname + location.search);
}
addEventListener("popstate", () => {
  if (detail.open) detail.close();
});
function rememberCredits(i) {
  credits.set(key(i), { director: i.director, cast: i.cast });
  if (!i.director) return;
  const others = recent.filter(
    (r) => i.director === r.director && key(i) !== key(r),
  );
  if (others.length)
    el("credits").append(node("h3", "More from " + i.director), strip(others));
  const a = node("a", "Explore " + i.director + "’s filmography ↗");
  a.href =
    "https://www.imdb.com/find/?s=nm&q=" + encodeURIComponent(i.director);
  a.rel = "noopener noreferrer";
  a.target = "_blank";
  el("credits").append(a);
}
function recordPicks(result, request) {
  if (result.items.length)
    recommendations.unshift({
      mood: result.mood,
      title:
        request.query ||
        request.genre ||
        result.mood ||
        result.participants.join(" + ") ||
        "For you",
      items: result.items,
    });
  recommendations.splice(5);
  if (result.participants.length) {
    const row = node("div", "", "consensus");
    result.participants.forEach((t) => row.append(node("span", t)));
    if (result.sharedGenres?.length)
      row.append(
        node("small", "Shared interests · " + result.sharedGenres.join(", ")),
      );
    row.append(node("small", "55% group average · 45% lowest similarity"));
    el("connections").append(row);
  }
}
function insights(box, list, values) {
  const top = values[0][0];
  const names = {
    Drama: "The emotional explorer",
    Mystery: "The clue collector",
    Thriller: "The plot twist addict",
    Comedy: "The mood lifter",
    Romance: "The hopeless romantic",
    "Science Fiction": "The sci-fi visionary",
    Adventure: "The world wanderer",
    Fantasy: "The dreamer",
  };
  const identity = names[top] || "The " + top.toLowerCase() + " enthusiast";
  const counts = new Map();
  for (const f of list)
    for (const g of f.genres) counts.set(g, (counts.get(g) || 0) + 1);
  const stats = node("div", "", "insights");
  const languages = new Intl.DisplayNames(["en"], {
    type: "language",
    fallback: "code",
  });
  function metric(label, values) {
    const c = new Map();
    for (const s of values.filter(Boolean)) c.set(s, (c.get(s) || 0) + 1);
    const sorted = [...c].sort((a, b) => b[1] - a[1]);
    if (!sorted.length) return;
    const b = node("div", "");
    b.append(node("small", label), node("strong", sorted[0][0]));
    const meter = node("progress", "");
    meter.max = values.length;
    meter.value = sorted[0][1];
    meter.ariaLabel = label;
    b.append(
      meter,
      node(
        "p",
        sorted
          .slice(0, 3)
          .map(([k, n]) => k + " × " + n)
          .join(" · "),
      ),
    );
    stats.append(b);
  }
  metric(
    "Languages",
    list.map((f) =>
      /^[a-z]{2,3}$/.test(f.language) ? languages.of(f.language) : null,
    ),
  );
  metric(
    "Decades",
    list.map((f) =>
      +f.subtitle ? Math.floor(+f.subtitle / 10) * 10 + "s" : null,
    ),
  );
  metric(
    "Archive popularity",
    list.map((f) => (f.archiveVotes >= 1000 ? "1,000+ votes" : "Under 1,000 votes")),
  );
  metric(
    "Moods this session",
    recommendations.map((r) => r.mood),
  );
  const stored = list.map((f) => credits.get(key(f)) || entries.get(key(f)));
  metric(
    "Directors with credits",
    stored.map((f) => f?.director),
  );
  metric(
    "Cast with credits",
    stored.flatMap((f) => f?.cast?.split(", ") || []),
  );
  const text =
    list.length +
    " films · " +
    counts.size +
    " genres · " +
    new Set(list.map((f) => f.language).filter(Boolean)).size +
    " languages";
  box.prepend(node("h3", identity, "personality"), node("p", text));
  box.append(
    stats,
    action("Download taste card", () => {
      const c = document.createElement("canvas");
      c.width = 1080;
      c.height = 1080;
      const ctx = c.getContext("2d"),
        grad = ctx.createLinearGradient(0, 0, 900, 1000);
      grad.addColorStop(0, "#64121f");
      grad.addColorStop(1, "#08080a");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, 1080, 1080);
      ctx.fillStyle = "#eaca94";
      ctx.font = "bold 30px Inter";
      ctx.fillText("VISHAL RANGMANCH    /    MY DNA", 86, 118);
      ctx.fillStyle = "white";
      ctx.font = "86px Anton";
      ctx.fillText(identity.toUpperCase(), 86, 306, 910);
      ctx.font = "32px Inter";
      ctx.fillText(text, 86, 395, 910);
      values.slice(0, 5).forEach(([g, v], n) => {
        ctx.fillStyle = "#fafafa";
        ctx.fillText(g, 86, 530 + n * 95);
        ctx.fillStyle = "#f44152";
        ctx.fillRect(86, 551 + n * 95, (900 * v) / values[0][1], 12);
      });
      const link = node("a", "");
      link.href = c.toDataURL();
      link.download = "rangmanch-dna.png";
      link.click();
    }),
  );
  if (recommendations.length)
    box.append(
      node("h3", "Recent picks"),
      strip(recommendations.flatMap((r) => r.items.slice(0, 3))),
    );
}
let extrasModule;
function loadTools() {
  return (extrasModule ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/assets/night.js?v=40";
    script.onload = resolve;
    script.onerror = () => {
      extrasModule = null;
      notice("Couldn’t load tools. Try again.");
      reject(Error("Tools unavailable"));
    };
    document.head.append(script);
  }));
}
function planner(i) {
  loadTools()
    .then(() => showPlan(i))
    .catch(() => {});
}
function games(mystery) {
  loadTools()
    .then(() => showGame(mystery))
    .catch(() => {});
}
el("releases").onclick = () => calendar();
el("plan").onclick = () => planner();
el("surprise").onclick = () => games(false);
el("moods").replaceChildren(
  action("For you", () => recommend({})),
  ...[
    "Happy",
    "Sad",
    "Romantic",
    "Nostalgic",
    "Thrilled",
    "Motivated",
    "Relaxed",
    "Mind-blown",
  ].map((m, i) =>
    action(m, () => {
      document.body.style.setProperty(
        "--mood",
        [
          "#c27808",
          "#465684",
          "#ae294e",
          "#8e6337",
          "#cd232d",
          "#7953ce",
          "#39877b",
          "#4946cd",
        ][i],
      );
      recommend({ mood: m });
    }),
  ),
);
