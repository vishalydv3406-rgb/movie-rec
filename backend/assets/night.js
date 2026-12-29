"use strict";
const nightSettings = { start: "19:00", pause: 15, budget: 360, count: 2 };
function showPlan(first) {
  modal("Movie night");
  const opts = node("div", "", "filters"),
    timeline = node("div", "", "timeline"),
    suggest = node("div", "", "stack");
  const start = field(opts, "Start time", node("input", ""));
  start.type = "time";
  start.value = nightSettings.start;
  const number = (label, k, min, max) => {
    const input = field(opts, label, node("input", ""));
    input.type = "number";
    input.min = min;
    input.max = max;
    input.value = nightSettings[k];
    input.required = true;
    input.oninput = () => {
      if (input.validity.valid) {
        nightSettings[k] = +input.value;
        render();
      }
    };
    return input;
  };
  const pause = number("Intermission · min", "pause", 0, 90);
  const budget = number("Total budget · min", "budget", 1, 1440);
  const count = number("Films for auto-plan", "count", 2, 6);
  start.oninput = () => {
    if (start.value) {
      nightSettings.start = start.value;
      render();
    }
  };
  function move(a, b) {
    if (a === b || a < 0 || b < 0 || a >= night.length || b >= night.length)
      return;
    night.splice(b, 0, night.splice(a, 1)[0]);
    render();
  }
  function render() {
    timeline.replaceChildren();
    const [h, m] = nightSettings.start.split(":").map(Number);
    const fmt = (t) =>
      [Math.floor(t / 60) % 24, t % 60]
        .map((v) => String(v).padStart(2, "0"))
        .join(":") + (t >= 1440 ? " +1" : "");
    let t = h * 60 + m;
    night.forEach((f, n) => {
      const row = node("div", "");
      row.draggable = true;
      row.ondragstart = (e) =>
        e.dataTransfer.setData("application/x-film", String(n));
      row.ondragover = (e) => e.preventDefault();
      row.ondrop = (e) => {
        e.preventDefault();
        const a = e.dataTransfer.getData("application/x-film");
        if (a !== "") move(+a, n);
      };
      const text = node("strong", f.title);
      text.append(
        node(
          "p",
          fmt(t) + " – " + fmt(t + f.minutes) + " · " + duration(f.minutes),
        ),
      );
      const up = tool("arrow-up", "Move earlier", () => move(n, n - 1)),
        down = tool("arrow-down", "Move later", () => move(n, n + 1));
      up.disabled = !n;
      down.disabled = n === night.length - 1;
      row.append(
        icon("grip-vertical"),
        coverImage(f),
        text,
        up,
        down,
        tool("x", "Remove " + f.title, () => {
          night.splice(n, 1);
          render();
        }),
      );
      timeline.append(row);
      t += f.minutes;
      if (n + 1 < night.length) {
        if (nightSettings.pause)
          timeline.append(node("small", nightSettings.pause + " min break"));
        t += nightSettings.pause;
      }
    });
    const total = t - h * 60 - m;
    timeline.append(
      node(
        "p",
        night.length
          ? duration(total) +
              " · Ends " +
              fmt(t) +
              (total > nightSettings.budget ? " · Over budget" : "")
          : "Add an opening film below.",
      ),
    );
    auto.disabled = !night.length;
  }
  const auto = action(
    "Build around first film",
    run(async () => {
      if (![pause, budget, count].every((n) => n.reportValidity())) return;
      if (
        night.length > 1 &&
        !confirm("Replace the rest of this lineup with recommendations?")
      )
        return;
      try {
        const result = await api("double-features/optimize", {
          opening_id: +night[0].id,
          budget: +budget.value,
          count: +count.value,
          intermission: +pause.value,
        });
        const list = await api("explore/taste", {
          ids: result.items.map((f) => f.tmdb_id),
        });
        night.splice(0, night.length, ...list.items);
        render();
      } catch (e) {
        feedback.textContent =
          e.status === 404
            ? "No lineup fits. Increase your budget or reduce the number of films."
            : e.message;
      } finally {
        setTimeout(render, 0);
      }
    }),
  );
  async function add(f) {
    if (night.some((x) => x.id === f.id)) {
      notice("Already in your lineup");
      return;
    }
    if (night.length >= 6) {
      notice("Choose up to six films");
      return;
    }
    if (!f.minutes) f = (await api("explore/taste", { ids: [+f.id] })).items[0];
    if (!f?.minutes) {
      notice("No runtime available for this film");
      return;
    }
    night.push(f);
    render();
    suggest.replaceChildren();
    search.value = "";
  }
  const search = node("input", "");
  search.placeholder = "Add an archive film…";
  search.ariaLabel = "Find a film for tonight";
  let timer;
  search.oninput = () => {
    clearTimeout(timer);
    suggest.replaceChildren();
    const q = search.value.trim();
    if (q.length < 2) return;
    timer = setTimeout(
      run(async () => {
        const rows = await lookupCatalog(
          "discover/films?limit=5&q=" + encodeURIComponent(q),
        );
        if (search.value.trim() !== q) return;
        suggest.replaceChildren(
          ...rows.items.map((f) =>
            action(
              "+ " + f.title + " · " + f.subtitle,
              run(() => add(f)),
            ),
          ),
        );
        if (!rows.items.length) suggest.textContent = "No films found";
      }),
      220,
    );
  };
  panel.append(
    node(
      "p",
      "Arrange up to six films. Drag or use the arrows to reorder. Your lineup lasts for this session.",
    ),
    opts,
    timeline,
    search,
    suggest,
    auto,
  );
  if (first) run(() => add(first))();
  else if (!night.length)
    panel.append(
      action(
        "Start with " + front().title,
        run(() => add(front())),
      ),
    );
  render();
}
function showGame(mystery) {
  modal(mystery ? "Mystery screening" : "Movie roulette");
  const filter = node("div", "", "filters"),
    out = node("div", "", "stack");
  const list = (label, values) =>
    options(
      label,
      Object.fromEntries(["", ...values].map((v) => [v, v || "Any"])),
      filter,
    );
  const genre = list("Genre", [
    "Comedy",
    "Drama",
    "Mystery",
    "Science Fiction",
    "Action",
    "Romance",
    "Thriller",
    "Horror",
    "Animation",
  ]);
  const mood = list("Mood", moods);
  const time = field(filter, "Max minutes", node("input", ""));
  time.type = "number";
  time.min = 1;
  time.max = 1440;
  time.placeholder = "Any length";
  const start = tool(
    "shuffle",
    mystery ? "Deal a mystery" : "Spin the reel",
    run(async () => {
      if (!time.reportValidity()) return;
      out.replaceChildren(node("p", "Picking a film…"));
      const data = await api("explore", {
        genre: genre.value,
        mood: mood.value,
        minutes: +time.value,
        novelty: 85,
        exclude: [...entries.values()]
          .filter((i) => i.kind === "films")
          .slice(-500)
          .map((i) => +i.id),
      });
      if (!out.isConnected) return;
      if (!data.items.length) {
        out.textContent = "No films fit. Try a longer runtime.";
        return;
      }
      const pool = data.items;
      const winner = pool[Math.floor(Math.random() * pool.length)];
      const reel = node("div", "", "reel");
      const reveal = () => {
        reel.replaceChildren(card(winner, 0));
        out.replaceChildren(
          reel,
          action("Add to movie night", () => planner(winner)),
        );
        out.scrollIntoView({ block: "nearest" });
      };
      if (mystery) {
        const clues = [
          winner.genres.join(" · "),
          "Released in " + winner.subtitle,
          duration(winner.minutes) + " · ★ " + winner.rating,
          "Starts with “" + winner.title[0] + "”",
        ];
        const next = action("Next clue", () => {
          if (!clues.length) {
            reveal();
            return;
          }
          out.insertBefore(node("p", clues.shift()), next);
          if (!clues.length) next.textContent = "Reveal film";
        });
        out.replaceChildren(next);
        next.click();
        return;
      }
      out.replaceChildren(reel);
      if (!reduce.matches) {
        for (let i = 0; i < 10; i++) {
          if (!studio.open || !out.isConnected) return;
          const img = coverImage(pool[i % pool.length]);
          img.style.width = "100%";
          img.style.aspectRatio = "2 / 3";
          reel.replaceChildren(img);
          await new Promise((r) => setTimeout(r, 76 + i * i * 4));
        }
      }
      reveal();
    }),
    true,
  );
  start.classList.add("gold");
  panel.append(
    node(
      "p",
      mystery
        ? "Follow the clues before revealing your film."
        : "Spin for an unexpected archive pick.",
    ),
    filter,
    start,
    action(mystery ? "Try roulette" : "Try a mystery", () =>
      showGame(!mystery),
    ),
    out,
  );
}
