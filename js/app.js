(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const { pct, fmt } = window.UMCharts;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ------------------------------------------------------------------ i18n */
  const T = {
    en: {
      eyebrow: "a tiny data toy about museum storage",
      lede: "Most of a museum lives in the basement. Drop the claw to pull out a work that is <strong>not on any gallery wall</strong> right now.",
      rescued: "rescued from storage",
      drop: "Drop the claw",
      dropping: "Grabbing…",
      again: "Drop again",
      hint: "Press the pink button. Every prize is a public-domain artwork that is in storage today.",
      loading: "Loading the basement…",
      see: "See it on metmuseum.org",
      wallTitle: "Wall vs. Storage",
      table: "Show the numbers as a table",
      unknownMaker: "Unknown maker",
      unseen: (d, y) => `🗄️ <b>Not on the walls.</b> No gallery listed for this work as of ${d}.` + (y ? ` It has been in the Met's collection since ${y}.` : ""),
      bigText: (n) => `of the Met's ${n} open-access objects have a gallery number, which means they are on view. The rest are in storage.`,
      gTitle: "Who made it", gSub: "share of each group on view",
      rTitle: "Where it's from", rSub: "share of each region on view",
      eTitle: "When it was made", eSub: "share of each era on view",
      cap: "Dot = share on view · bar = 95% interval · grey line = whole collection",
      group: "Group", sampled: "Sampled", onView: "On view", wallShare: "share of wall", storeShare: "share of storage",
      gender: { "Woman artist": "Woman artist", "Named artist (not flagged female)": "Other named artist", "No named artist": "No named artist" },
      region: {}, era: {},
    },
    zh: {
      eyebrow: "一个关于博物馆库房的小数据玩具",
      lede: "博物馆的大部分藏品都在库房里。按下按钮，夹出一件此刻<strong>没有挂在任何展厅</strong>的作品。",
      rescued: "已从库房救出",
      drop: "放下爪子",
      dropping: "抓取中…",
      again: "再来一次",
      hint: "按粉色按钮。每个奖品都是一件今天仍在库房里的公有领域作品。",
      loading: "正在打开库房…",
      see: "在 metmuseum.org 查看",
      wallTitle: "展厅 vs. 库房",
      table: "以表格查看数字",
      unknownMaker: "佚名",
      unseen: (d, y) => `🗄️ <b>不在展墙上。</b>截至 ${d}，这件作品没有展厅编号。` + (y ? `它自 ${y} 年起就是大都会的藏品。` : ""),
      bigText: (n) => `的大都会开放藏品（${n} 件）有展厅编号，也就是正在展出；其余都在库房。`,
      gTitle: "谁创作的", gSub: "各组正在展出的比例",
      rTitle: "来自哪里", rSub: "各地区正在展出的比例",
      eTitle: "什么时候创作的", eSub: "各时期正在展出的比例",
      cap: "圆点 = 展出比例 · 横条 = 95% 区间 · 灰线 = 全部藏品",
      group: "组别", sampled: "样本数", onView: "展出比例", wallShare: "占展墙", storeShare: "占库房",
      gender: { "Woman artist": "女性艺术家", "Named artist (not flagged female)": "其他署名艺术家", "No named artist": "无署名" },
      region: { "Europe": "欧洲", "North America": "北美", "East Asia": "东亚", "South & Southeast Asia": "南亚与东南亚",
        "West Asia & North Africa": "西亚与北非", "Sub-Saharan Africa": "撒哈拉以南非洲", "Latin America & Caribbean": "拉美与加勒比",
        "Oceania": "大洋洲", "Unknown": "未知" },
      era: { "Before 1 CE": "公元前", "Unknown": "未知", "1950–today": "1950 至今" },
    },
  };
  let lang = "en";
  try { if (localStorage.getItem("um-lang") === "zh") lang = "zh"; } catch (e) {}
  const t = () => T[lang];
  const tr = (kind, g) => (t()[kind] && t()[kind][g]) || T.en[kind][g] || g;

  function applyLang() {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.querySelectorAll("[data-i18n]").forEach((n) => {
      const v = t()[n.dataset.i18n];
      if (typeof v === "string") n.innerHTML = v;
    });
    document.querySelectorAll("[data-i18n-zh]").forEach((n) => (n.hidden = lang === "zh"));
    $("langBtn").textContent = lang === "zh" ? "English" : "中文";
    $("langBtn").setAttribute("aria-pressed", String(lang === "zh"));
    if (!pool.length) $("hint").textContent = t().loading;
    if (current) renderPrize(current);
    if (stats) renderStats();
    if (!busy && pool.length) $("dropBtn").querySelector(".drop-label").textContent = drops ? t().again : t().drop;
  }
  $("langBtn").addEventListener("click", () => {
    lang = lang === "en" ? "zh" : "en";
    try { localStorage.setItem("um-lang", lang); } catch (e) {}
    applyLang();
  });

  /* ------------------------------------------------------------- state */
  let poolDate = null, pool = [], order = [], cursor = 0, stats = null, current = null, busy = false, drops = 0;
  let rescued = 0;
  try { rescued = parseInt(localStorage.getItem("um-rescued") || "0", 10) || 0; } catch (e) {}
  $("count").textContent = rescued;

  const COLORS = [["#f7b6c8", "#fff"], ["#bfe8d8", "#fff"], ["#d9c8f2", "#fff"], ["#ffe7a3", "#fff"],
                  ["#bfdcf5", "#fff"], ["#ffcfb3", "#fff"], ["#f7b6c8", "#d9c8f2"], ["#bfe8d8", "#bfdcf5"]];
  let colorI = 0;
  function makeCapsule() {
    const c = document.createElement("div");
    c.className = "capsule";
    const [a, b] = COLORS[colorI++ % COLORS.length];
    c.style.setProperty("--c1", a);
    c.style.setProperty("--c2", b);
    return c;
  }

  const slots = [];
  function layoutPile() {
    const pile = $("pile");
    pile.innerHTML = "";
    slots.length = 0;
    const w = $("glass").clientWidth;
    const left = 92, right = w - 52, n = Math.max(4, Math.floor((right - left) / 44) + 1);
    for (let row = 0; row < 2; row++) {
      for (let i = 0; i < n - row; i++) {
        const x = left + (i + row * 0.5) * ((right - left) / (n - 1)) + (row ? 0 : (i % 2) * 3);
        const y = row ? 48 : 6 + (i % 3) * 4;
        const c = makeCapsule();
        c.style.left = x - 23 + "px";
        c.style.bottom = y + "px";
        c.style.zIndex = row ? 1 : 2;
        pile.appendChild(c);
        slots.push({ x, y, row, el: c });
      }
    }
  }

  /* ------------------------------------------------------------ animation */
  async function anim(node, frames, ms, easing = "ease-in-out") {
    const dur = reduceMotion ? 1 : ms;
    const a = node.animate(frames, { duration: dur, easing, fill: "forwards" });
    await a.finished;
    Object.assign(node.style, frames[frames.length - 1]);
    a.cancel();
  }
  const wait = (ms) => new Promise((r) => setTimeout(r, reduceMotion ? 0 : ms));
  const HOME_X = 14;

  function sparkle() {
    if (reduceMotion) return;
    const box = $("sparkles");
    for (let i = 0; i < 9; i++) {
      const s = document.createElement("span");
      s.className = "sparkle";
      s.textContent = ["✦", "✧", "♡"][i % 3];
      s.style.left = 30 + Math.random() * 20 + "px";
      s.style.top = $("glass").clientHeight - 80 + "px";
      s.style.setProperty("--dx", (Math.random() * 120 - 30) + "px");
      s.style.setProperty("--dy", -(40 + Math.random() * 90) + "px");
      box.appendChild(s);
      setTimeout(() => s.remove(), 1000);
    }
  }

  function nextObject() {
    if (cursor >= order.length) { shuffle(order); cursor = 0; }
    return pool[order[cursor++]];
  }
  function shuffle(a) {
    for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  }
  function preload(src) {
    return new Promise((res) => {
      const img = new Image();
      const done = (ok) => res(ok);
      img.onload = () => done(true);
      img.onerror = () => done(false);
      img.src = src;
      setTimeout(() => done(false), 8000);
    });
  }

  async function drop() {
    if (busy || !pool.length) return;
    busy = true;
    const btn = $("dropBtn");
    btn.disabled = true;
    btn.querySelector(".drop-label").textContent = t().dropping;
    $("machine").classList.add("running");

    // Start loading the prize image while the claw moves; retry on a broken image.
    let obj = nextObject();
    let loaded = preload(obj.img);

    const claw = $("claw"), cable = $("cable"), held = $("held");
    const glass = $("glass");
    const topRow = slots.filter((s) => s.row === 1);
    const slot = topRow[Math.floor(Math.random() * topRow.length)];
    const targetX = slot.x - 28;

    await anim(claw, [{ transform: `translateX(${HOME_X}px)` }, { transform: `translateX(${targetX}px)` }], 750);
    const gRect = glass.getBoundingClientRect();
    const cRect = slot.el.getBoundingClientRect();
    const depth = cRect.top - gRect.top - 12 - 22;
    await anim(cable, [{ height: "26px" }, { height: depth + "px" }], 850, "cubic-bezier(.5,0,.6,1)");
    claw.classList.add("closed");
    await wait(300);

    // pick up the capsule
    const cap = slot.el;
    cap.style.left = ""; cap.style.bottom = "";
    held.appendChild(cap);
    const fresh = makeCapsule();
    fresh.style.left = slot.x - 23 + "px";
    fresh.style.bottom = slot.y + "px";
    fresh.style.zIndex = 1;
    fresh.style.opacity = "0";
    $("pile").appendChild(fresh);
    slot.el = fresh;

    await anim(cable, [{ height: depth + "px" }, { height: "26px" }], 850, "cubic-bezier(.4,0,.5,1)");
    await anim(claw, [{ transform: `translateX(${targetX}px)` }, { transform: `translateX(${HOME_X}px)` }], 750);
    claw.classList.remove("closed");
    await anim(cap, [{ transform: "translateY(0)", opacity: 1 }, { transform: "translateY(150px)", opacity: 0 }], 450, "ease-in");
    cap.remove();
    fresh.style.opacity = "1";
    sparkle();

    let ok = await loaded;
    for (let tries = 0; !ok && tries < 3; tries++) { obj = nextObject(); ok = await preload(obj.img); }

    current = obj;
    renderPrize(obj);
    rescued += 1; drops += 1;
    $("count").textContent = rescued;
    try { localStorage.setItem("um-rescued", String(rescued)); } catch (e) {}

    $("machine").classList.remove("running");
    btn.disabled = false;
    btn.querySelector(".drop-label").textContent = t().again;
    busy = false;
  }

  function renderPrize(o) {
    const card = $("prize");
    const img = $("prizeImg");
    if (img.getAttribute("src") !== o.img) {
      img.src = o.img;
      img.loading = "lazy";
    }
    img.alt = `${o.title}${o.artist ? ", by " + o.artist : ""}`;
    $("prizeTag").textContent = [o.dept, o.culture].filter(Boolean).join(" · ");
    $("prizeTitle").textContent = o.title;
    $("prizeWho").textContent = o.artist || t().unknownMaker;
    $("prizeMeta").textContent = [o.date, o.medium].filter(Boolean).join(" · ");
    $("prizeUnseen").innerHTML = t().unseen(dateLabel(poolDate), o.accessionYear && /^\d{4}/.test(o.accessionYear) ? o.accessionYear.slice(0, 4) : "");
    $("prizeLink").href = o.url;
    if (card.hidden) card.hidden = false;
    else { card.style.animation = "none"; void card.offsetWidth; card.style.animation = ""; }
  }

  const snapshotLabel = () => dateLabel(stats && stats.snapshot_date);
  function dateLabel(iso) {
    const d = iso ? new Date(iso + "T12:00:00") : null;
    if (!d) return "the data snapshot";
    return lang === "zh"
      ? `${d.getFullYear()} 年 ${d.getMonth() + 1} 月 ${d.getDate()} 日`
      : d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
  }

  /* ----------------------------------------------------------------- stats */
  function rowsFor(kind, list, minN = 0) {
    const map = kind === "gender" ? "gender" : kind;
    return list.filter((r) => r.n_sample >= minN).map((r) => ({ ...r, label: tr(map, r.group) }));
  }

  function findingText() {
    const s = stats, L = lang;
    const g = Object.fromEntries(s.gender_named_only.map((r) => [r.group, r]));
    const w = g["Woman artist"];
    const adj = s.women_named && s.women_named.dept_adjusted;
    const dept = s.department.filter((r) => r.n_sample >= 1000).sort((a, b) => b.share_on_view - a.share_on_view);
    const dHi = dept[0];
    const dLo = s.department.find((r) => r.group === "Drawings and Prints") || dept[dept.length - 1];
    const e = Object.fromEntries(s.era.map((r) => [r.group, r]));
    const anc = e["Before 1 CE"], modern = e["1950–today"];
    const ratio = adj ? adj.ratio : null;
    if (L === "zh") {
      return `大都会只有约 ${pct(s.overall.share_on_view, 0)} 的藏品挂在展厅里，其余都在库房。` +
        `在有署名艺术家的藏品中，被标注为女性的只占 ${pct(w.n_sample / (s.gender_named_only[0].n_sample + s.gender_named_only[1].n_sample))}，在展墙上也只占 ${pct(w.share_of_wall)}。` +
        (ratio ? `但如果在同一个部门内比较，女性作品的展出率和其他署名艺术家差不多（实际/预期 = ${ratio.toFixed(2)}）：差距主要来自"收藏了什么"，而不是"挂了什么"。女性作品集中在版画、服装和摄影部门，这些作品怕光，几乎不会长期展出（${dLo.group} 只有 ${pct(dLo.share_on_view)} 在展，${dHi.group} 却有 ${pct(dHi.share_on_view)}）。` : "") +
        (anc && modern ? `时间上也一样：公元前的文物有 ${pct(anc.share_on_view, 0)} 在展，1950 年以后的作品只有 ${pct(modern.share_on_view)}。` : "");
    }
    return `Only about ${pct(s.overall.share_on_view, 0)} of the Met's collection is on a wall; the rest is in storage. ` +
      `Among works with a named artist, only ${pct(w.n_sample / (s.gender_named_only[0].n_sample + s.gender_named_only[1].n_sample))} are by artists the Met flags as women, and they get ${pct(w.share_of_wall)} of that wall space. ` +
      (ratio ? `But compare within a department and women's works are shown about as often as anyone else's (observed ÷ expected = ${ratio.toFixed(2)}). The gap is mostly about what was collected, not what gets hung: women's work sits mainly in prints, costume and photography, which fade in light and rarely leave storage (${pct(dLo.share_on_view)} of ${dLo.group} is on view, against ${pct(dHi.share_on_view)} of ${dHi.group}). ` : "") +
      (anc && modern ? `Age works the same way: ${pct(anc.share_on_view, 0)} of objects from before 1 CE are on view, but only ${pct(modern.share_on_view)} of works made since 1950.` : "");
  }

  function renderStats() {
    const s = stats, L = t();
    $("bigNumber").textContent = pct(s.overall.share_on_view);
    $("bigText").textContent = L.bigText(fmt(s.sample.n_objects));
    $("finding").textContent = findingText();
    const labels = { wallShare: L.wallShare, storeShare: L.storeShare, group: L.group, sampled: L.sampled, onView: L.onView };
    const ov = s.overall.share_on_view;
    const gender = rowsFor("gender", s.gender);
    const region = rowsFor("region", s.region, 30);
    const era = rowsFor("era", s.era, 30);
    UMCharts.dotCI($("chartGender"), { title: L.gTitle, sub: L.gSub, rows: gender, overall: ov, caption: L.cap, labels });
    const adj = s.women_named && s.women_named.dept_adjusted;
    if (adj) {
      const note = document.createElement("p");
      note.className = "callout";
      note.innerHTML = lang === "zh"
        ? `<b>同部门比较：</b>女性作品实际有 ${fmt(adj.observed_on_view)} 件在展，按同部门其他艺术家的展出率预期为 ${fmt(Math.round(adj.expected_on_view_at_others_rate))} 件（${adj.ratio.toFixed(2)}×）。`
        : `<b>Same department, same odds:</b> ${fmt(adj.observed_on_view)} works by women are on view; at other named artists' rates in the same departments we'd expect ${fmt(Math.round(adj.expected_on_view_at_others_rate))} (${adj.ratio.toFixed(2)}×).`;
      $("chartGender").appendChild(note);
    }
    UMCharts.dotCI($("chartRegion"), { title: L.rTitle, sub: L.rSub, rows: region, overall: ov, caption: L.cap, labels });
    UMCharts.dotCI($("chartEra"), { title: L.eTitle, sub: L.eSub, rows: era, overall: ov, caption: L.cap, labels });
    const tables = $("tables");
    tables.innerHTML = "";
    UMCharts.table(tables, L.gTitle, gender, labels);
    UMCharts.table(tables, L.rTitle, rowsFor("region", s.region), labels);
    UMCharts.table(tables, L.eTitle, rowsFor("era", s.era), labels);
    UMCharts.table(tables, lang === "zh" ? "部门" : "Department", s.department.map((r) => ({ ...r, label: r.group })), labels);
    $("method").innerHTML = lang === "zh"
      ? `方法：统计覆盖大都会开放数据（MetObjects.csv，${snapshotLabel()} 版本）中的全部 ${fmt(s.sample.n_objects)} 件藏品，不是抽样。"展出" = 有展厅编号。横条是 95% Wilson 区间，主要提醒小组别的数字不稳定。大都会只标注"女性"，没有标注的署名艺术家不一定是男性。地区是按国籍/文化关键词粗略归类。抓娃娃机的作品来自 API 随机抽样（${dateLabel(poolDate)} 抓取），只包含公有领域、有图片、且当天不在展的作品。`
      : `Method: every one of the ${fmt(s.sample.n_objects)} objects in the Met's open-access file (MetObjects.csv, ${snapshotLabel()} version), not a sample. "On view" means the object has a gallery number. Bars are 95% Wilson intervals, mainly a warning for small groups. The Met only ever flags "Female", so "other named artist" is not the same as "male". Regions come from a coarse keyword match on nationality / culture. Claw prizes come from a random API sample (fetched ${dateLabel(poolDate)}) of public-domain works with an image and no gallery number that day.`;
  }

  /* ------------------------------------------------------------------ boot */
  async function boot() {
    applyLang();
    layoutPile();
    let resizeT;
    window.addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => { if (!busy) layoutPile(); }, 200); });
    $("dropBtn").addEventListener("click", drop);
    try {
      const [p, s] = await Promise.all([
        fetch("data/claw_pool.json").then((r) => r.json()),
        fetch("data/stats.json").then((r) => r.json()),
      ]);
      pool = p.items; poolDate = p.fetched; stats = s;
      order = pool.map((_, i) => i); shuffle(order);
      renderStats();
      $("hint").textContent = t().hint;
      $("dropBtn").disabled = false;
    } catch (e) {
      $("hint").textContent = "Couldn't load data. Serve this folder with `python -m http.server` and open http://localhost:8000.";
      console.error(e);
    }
  }
  boot();
})();
