"use strict";
/* The DocLens page. Text from documents and models is always inserted as text, never as HTML. */
const MAX_QUESTION = 2000, COUNTER_FROM = 1800;
const MODELS = {
  "gemini-3.5-flash-lite": ["Gemini Flash-Lite", "Tried first. Reads charts and describes new ones."],
  "gemini-3.8-flash": ["Gemini Flash", "Tried second. Reads charts."],
  "openai/gpt-oss-120b": ["Groq gpt-oss-120b", "Last resort. Reads text only."],
};
const STATUS = { indexed: "Ready to search", pending: "Waiting to be read", failed: "Could not be read" };
const statusOf = (doc) => doc.status === "pending" && scanning ? "Being read" : STATUS[doc.status] || doc.status;
const KINDS = { text: "text", table: "table", figure: "figure" };
const $ = (id) => document.getElementById(id);
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const mix = (a, b, t) => a + (b - a) * t;
const modelName = (m) => MODELS[m]?.[0] || m;

/** Let long file names wrap after - and _ instead of inside a word. */
const softBreaks = (name) => name.replaceAll(/[-_]/g, "$&\u200b");

/** Make an element. Text always goes in as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/* Motion on or off: follows Windows until the user chooses. */
const quiet = matchMedia("(prefers-reduced-motion: reduce)");
let saved = null;
try { saved = localStorage.getItem("motion"); } catch { /* storage can be blocked */ }
let motion = saved ? saved === "on" : !quiet.matches;
const pointer = { x: innerWidth * .3, y: innerHeight * .4, px: 0, py: 0, seen: -1e9 };

let scene = null; // the 3D objects, or null when the browser cannot draw them

/* Scrambled text. Screen readers get the plain words from a hidden copy or a label. */
const GLYPHS = "abcdefghkmnoprstuvxyzADGHKNRSVX0123456789%&?";
const glyph = () => GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
function scramble(node, text, ms = 700) {
  cancelAnimationFrame(node.scrambling);
  const put = (shown) => { node.textContent = shown.join(""); };
  const chars = [...text], start = performance.now();
  if (!motion) { put(chars); return; }
  let last = 0;
  (function tick(now) {
    const t = (now - start) / ms;
    if (now - last > 34 || t >= 1) {
      last = now;
      put(chars.map((c, i) => c === " " || t >= .25 + .75 * (i + 1) / chars.length ? c : glyph()));
    }
    if (t < 1) node.scrambling = requestAnimationFrame(tick);
  })(start);
}

/* Answer */
function showResult(title, nodes, sources = []) {
  $("result").hidden = false;
  $("result-title").replaceChildren(el("span", { className: "sr", textContent: title }), el("span", { ariaHidden: "true" }));
  $("answer").replaceChildren(...nodes);
  $("source-list").replaceChildren(...sources.map(sourceCard));
  $("sources").hidden = sources.length === 0;
  $("result").dataset.title = title;
}
function revealResult() {
  $("result").scrollIntoView({ behavior: motion ? "smooth" : "auto" });
  $("result-title").focus({ preventScroll: true });
  scramble($("result-title").lastChild, $("result").dataset.title, 900);
}
function showAsked({ question, understood, documents, follows }) {
  $("asked").textContent = question;
  const before = past.find((row) => row.id === follows), notes = [];
  if (understood) notes.push(el("p", { textContent: `Understood as: ${understood}` }));
  if (documents) notes.push(el("p", { textContent: `Searched only in ${documents.map((d) => d.filename).join(", ")}` }));
  if (before) {
    const back = el("button", { type: "button", textContent: `Follow-up to: ${before.understood || before.question}` });
    back.addEventListener("click", () => openPast(before));
    notes.push(back);
  }
  $("scope").replaceChildren(...notes);
}
/** Show a question that got a reply, new or from the past. */
function showAnswer(asked) {
  const a = asked.answer, more = el("button", { type: "button", className: "plain follow", textContent: "Ask a follow-up" });
  more.addEventListener("click", () => followUp(asked));
  showAsked(asked);
  if (!a.found) { showResult("No answer found", [el("p", { className: "message", textContent: a.text }), ...by(a), more]); return; }
  const text = el("div", { className: `answer-text${motion ? " reveal" : ""}` });
  const known = new Set(a.sources.map((s) => s.number));
  let n = 0;
  for (const paragraph of a.text.split(/\n{2,}/)) {
    const p = el("p");
    for (const part of paragraph.split(/(\[\d+\]|\s+)/).filter(Boolean)) {
      if (/^\s+$/.test(part)) { p.append(" "); continue; }
      const number = /^\[\d+\]$/.test(part) ? Number(part.slice(1, -1)) : null;
      let node = el("span", { className: "w", textContent: part });
      if (known.has(number)) {
        node = el("button", { type: "button", className: "cite w", textContent: number, ariaLabel: `Go to source ${number}` });
        node.addEventListener("click", () => selectSource(number));
      }
      node.style.setProperty("--n", n++);
      p.append(node);
    }
    text.append(p);
  }
  showResult("Answer", [text, ...(a.warning ? [el("p", { className: "warning", textContent: a.warning })] : []), ...by(a), more], a.sources);
}
const by = (a) => a.model ? [el("p", { className: "by", textContent: `Answered by ${modelName(a.model)}` })] : [];
function showProblem(question, message) { showAsked({ question }); showResult("No answer", [el("p", { className: "message", textContent: message })]); }

function selectSource(number) {
  for (const card of document.querySelectorAll(".source")) card.classList.toggle("selected", card.id === `source-${number}`);
  const card = $(`source-${number}`);
  card.focus({ preventScroll: true });
  scrollTo({ top: card.parentElement.getBoundingClientRect().top + scrollY - 100, behavior: motion ? "smooth" : "auto" });
}
function sourceCard({ number, piece }) {
  const where = `Page ${piece.page}, ${KINDS[piece.kind] || piece.kind}${piece.heading ? `, under “${piece.heading}”` : ""}`;
  const card = el("article", { className: "source", id: `source-${number}`, tabIndex: -1, ariaLabel: `Source ${number}` },
    el("div", { className: "source-number", textContent: number, ariaHidden: "true" }),
    el("div", { className: "sheet" }, el("h3", { textContent: softBreaks(piece.filename) }), el("p", { className: "where", textContent: where }), pageLink(piece), ...pieceContent(piece)));
  return el("li", { className: "depth" }, card);
}
/** An old answer can quote a PDF that was removed since, with its pictures. */
const inLibrary = (id) => !shown || shown.documents.some((doc) => doc.doc_id === id);
/** The browser's own PDF viewer goes to the page after #page=. */
function pageLink({ doc_id, filename, page }) {
  if (!inLibrary(doc_id)) return el("p", { className: "gone", textContent: "This PDF is no longer in your library." });
  return el("a", { className: "plain page-link", href: `/documents/${doc_id}/${encodeURIComponent(filename)}#page=${page}`, target: "_blank", rel: "noopener", textContent: `Open page ${page}`, ariaLabel: `Open page ${page} of ${filename} in a new tab` });
}
function pieceContent(piece) {
  if (piece.kind === "table") return markdownTable(piece);
  if (piece.kind === "figure") return [el("figure", {}, ...figureImage(piece), el("figcaption", { textContent: piece.text }))];
  return [el("p", { className: "passage", textContent: piece.text })];
}
function figureImage(piece) {
  return piece.image_path && inLibrary(piece.doc_id) ? [el("img", { src: `/figures/${piece.id}.png`, alt: `Figure on page ${piece.page} of ${piece.filename}` })] : [];
}
/** Markdown table to HTML table. Lines outside the table are kept as text. */
function markdownTable(piece) {
  const lines = piece.text.split("\n");
  const isRow = (line) => line !== undefined && line.trim().startsWith("|");
  const isRule = (line) => isRow(line) && /^[\s|:-]+$/.test(line) && line.includes("-");
  const head = lines.findIndex((line, i) => isRow(line) && isRule(lines[i + 1]));
  if (head < 0) return [el("p", { className: "passage", textContent: piece.text })];
  let end = head + 2;
  while (isRow(lines[end])) end += 1;

  const cells = (line) => line.trim().replace(/^\||(?<!\\)\|$/g, "")
    .split(/(?<!\\)\|/).map((cell) => cell.trim().replaceAll("\\|", "|"));
  const header = cells(lines[head]);
  const rows = lines.slice(head + 2, end).map(cells);
  const numeric = header.map((_, i) => rows.length > 0 && rows.every((row) => /^(-?[\d.,]+ ?%?)?$/.test(row[i] || "")));
  const cell = (tag, text, i) => el(tag, { className: numeric[i] ? "num" : "", textContent: text });

  const table = el("table", {},
    el("thead", {}, el("tr", {}, ...header.map((text, i) => Object.assign(cell("th", text, i), { scope: "col" })))),
    el("tbody", {}, ...rows.map((row) => el("tr", {}, ...row.map((text, i) => cell("td", text, i))))));
  const scroll = el("div", { className: "table-scroll", tabIndex: 0 }, table);
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", `Table from ${piece.filename}, page ${piece.page}`);

  const around = (part) => {
    const text = part.join("\n").trim();
    return text ? [el("p", { className: "passage", textContent: text })] : [];
  };
  return [...around(lines.slice(0, head)), scroll, ...around(lines.slice(end))];
}

/* Source sheets are lifted off the desk and laid down as you scroll */
function moveSources() {
  for (const li of $("source-list").children) {
    const box = li.getBoundingClientRect(), h = innerHeight;
    if (box.top > h * 1.6 || box.bottom < -h * .6) continue;
    const t = motion ? clamp((box.top - h * .45) / (h * .6)) : 0, e = t * t * (3 - 2 * t);
    const card = li.firstChild, side = [...li.parentElement.children].indexOf(li) % 2 ? 1 : -1;
    card.style.setProperty("--p", e.toFixed(3));
    card.style.transform = e ? `translate3d(${(side * e * 50).toFixed(1)}px, ${(e * 60).toFixed(1)}px, ${(e * 120).toFixed(1)}px) rotateX(${(e * 34).toFixed(2)}deg) rotateY(${(side * e * 9).toFixed(2)}deg) rotateZ(${(side * e * 3).toFixed(2)}deg)` : "none";
  }
}
let listView = false, captioned = -1;
/** Which booklet is in front, from 0, and how far the library still is from filling the window. */
function shelfPlace() {
  const box = $("library").getBoundingClientRect(), n = shown?.documents.length || 0;
  const raw = clamp(-box.top / Math.max(box.height - innerHeight, 1)) * Math.max(n - 1, 0), at = Math.round(raw), off = raw - at;
  if (at !== captioned && n) {
    captioned = at;
    const doc = shown.documents[at];
    $("caption").replaceChildren(el("strong", { textContent: softBreaks(doc.filename) }), el("span", { textContent: stateLines(doc).join(" ") }));
    $("remove-front").setAttribute("aria-label", `Remove ${doc.filename}`);
  }
  return { spot: at + Math.sign(off) * (Math.abs(off) * 2) ** 3 / 2, enter: clamp(box.top / innerHeight) }; // each booklet rests in front for a moment
}
function setView(list) {
  listView = list;
  const can = Boolean(scene) && motion && shown?.documents.length > 0;
  $("library").classList.toggle("flat", list || !can);
  $("view-button").textContent = list ? "Show in 3D" : "Show as list";
  $("view-button").hidden = !can;
  $("remove-front").hidden = list || !can;
}

/* A follow-up goes in the same question box, and stays in the same PDFs unless the user changes that */
let following = null; // the question it follows
function followUp(asked) {
  following = asked;
  choice = asked.documents && asked.documents.map((d) => d.doc_id); renderChoice();
  $("following").hidden = false; $("following-text").textContent = `Follow-up to: ${asked.understood || asked.question}`;
  if (!asking) $("question").value = "";
  goTo("ask"); $("question").focus({ preventScroll: true });
}
function endFollowUp() { following = null; $("following").hidden = true; $("following-text").textContent = ""; }
$("following-no").addEventListener("click", () => { endFollowUp(); $("question").focus({ preventScroll: true }); });

/* Choosing which PDFs to search */
let choice = null; // their ids, or null for all PDFs, also those added later
const searchable = () => shown.documents.filter((doc) => doc.status === "indexed");
function renderChoice() {
  const docs = searchable();
  if (choice) choice = choice.filter((id) => docs.some((doc) => doc.doc_id === id));
  if (!choice?.length) choice = null;
  $("choose").hidden = docs.length < 2;
  $("choose").textContent = `Search in: ${!choice ? "all PDFs" : choice.length > 1 ? `${choice.length} of ${docs.length} PDFs` : docs.find((doc) => doc.doc_id === choice[0]).filename}`;
}
const ticks = () => [...$("choice-list").querySelectorAll("input")];
$("choose").addEventListener("click", () => {
  $("choice-list").replaceChildren(...searchable().map((doc) => el("label", { className: "tick" }, el("input", { type: "checkbox", value: doc.doc_id, checked: !choice || choice.includes(doc.doc_id) }), el("span", { textContent: softBreaks(doc.filename) }))));
  $("choice-all").checked = !choice; $("choice-problem").textContent = "";
  $("choice").showModal();
});
$("choice-all").addEventListener("change", () => ticks().forEach((tick) => { tick.checked = $("choice-all").checked; }));
$("choice-list").addEventListener("change", () => { $("choice-all").checked = ticks().every((tick) => tick.checked); });
$("choice-no").addEventListener("click", () => $("choice").close());
$("choice-form").addEventListener("submit", (e) => {
  const chosen = ticks().filter((tick) => tick.checked).map((tick) => tick.value);
  if (!chosen.length) { e.preventDefault(); $("choice-problem").textContent = "Choose at least one PDF."; return; }
  choice = $("choice-all").checked ? null : chosen;
  renderChoice();
});

/* Library, scan and today's use */
function stateLines(doc) {
  const lines = [statusOf(doc)];
  if (doc.error) lines.push(doc.error);
  if (doc.status === "failed") lines.push(`Tried ${doc.attempts} of 3 times`);
  return lines.map((line) => line.endsWith(".") ? line : `${line}.`);
}
function renderDocuments(data) {
  shown = data; captioned = -1;
  $("documents").replaceChildren(...data.documents.map((doc) => {
    const remove = el("button", { type: "button", className: "plain", textContent: "Remove", ariaLabel: `Remove ${doc.filename}` });
    remove.addEventListener("click", () => askToRemove(doc));
    return el("li", { className: doc.status }, el("h3", { textContent: softBreaks(doc.filename) }), el("div", {}, ...stateLines(doc).map((line) => el("p", { textContent: line }))), remove);
  }));
  $("library").style.setProperty("--steps", Math.max(data.documents.length - 1, 0));
  $("empty").hidden = data.documents.length > 0;
  setView(listView); renderChoice();
  const share = (row) => row.limit ? clamp(row.used / row.limit) : 0;
  $("usage").replaceChildren(...data.usage.map((row) => {
    const meter = el("div", { className: "meter" }); meter.style.setProperty("--share", share(row));
    return el("li", {}, el("div", { className: "beaker-slot" }, meter), el("strong", { textContent: `${row.used} of ${row.limit}` }), el("h3", { textContent: modelName(row.model) }), el("p", { textContent: MODELS[row.model]?.[1] || "" }));
  }));
  scene?.setDocuments(data.documents.map((doc) => ({ ...doc, label: statusOf(doc) }))); scene?.setUsage(data.usage.map(share));
  const n = data.figures_waiting;
  $("figures").textContent = n ? `${n} ${n === 1 ? "chart is" : "charts are"} waiting to be described and cannot be searched yet.` : "No charts are waiting to be described.";
}
function renderScan(running, last) {
  $("scan").setAttribute("aria-disabled", String(running));
  $("scan").textContent = running ? "Checking folder" : "Check folder now";
  $("scan-status").classList.toggle("problem", !running && Boolean(last?.error));
  $("scan-status").textContent = running ? "Reading new PDFs and their charts. This can take a few minutes. You can keep asking questions." : scanSummary(last);
}
function scanSummary(last) {
  if (!last) return "";
  const time = new Date(last.finished_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (last.error) return `The check at ${time} had a problem. ${last.error}`;
  const parts = [];
  if (last.indexed.length) parts.push(`${last.indexed.length} added.`);
  if (last.described) parts.push(`${last.described} ${last.described === 1 ? "chart" : "charts"} can now be searched.`);
  if (last.failed.length) parts.push(`${last.failed.length} could not be read.`);
  return `Checked at ${time}. ${parts.join(" ") || "No new PDFs."}`;
}

/* Question box */
const questionLength = () => [...$("question").value.trim()].length;
let asking = false, askStarted = 0, clock = 0;
function setAsking(value) {
  asking = value; scene?.setAsking(value);
  $("ask-button").setAttribute("aria-disabled", String(value));
  $("ask-button").textContent = value ? "Searching" : "Ask";
  clearInterval(clock);
  $("ask-status").textContent = value ? "Searching your documents. This usually takes 10 to 30 seconds." : "";
  $("count").hidden = !value && questionLength() < COUNTER_FROM;
  if (!value) return;
  askStarted = Date.now();
  const tick = () => { $("count").textContent = `${Math.floor((Date.now() - askStarted) / 1000)} s`; };
  tick(); clock = setInterval(tick, 1000);
}
function submitQuestion() {
  if (asking) return;
  const length = questionLength();
  const problem = !length ? "Type a question first." : shown && !shown.documents.length ? "Add a PDF first, then ask." : length > MAX_QUESTION ? "The question is too long. Shorten it to 2,000 characters or fewer." : "";
  if (problem) { $("ask-status").textContent = problem; $("question").setAttribute("aria-invalid", "true"); $("question").focus(); return; }
  askQuestion($("question").value.trim());
}
$("ask-form").addEventListener("submit", (e) => { e.preventDefault(); submitQuestion(); });
$("question").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submitQuestion(); } });
$("question").addEventListener("input", () => {
  $("question").removeAttribute("aria-invalid");
  if (asking) return;
  $("ask-status").textContent = "";
  $("count").hidden = questionLength() < COUNTER_FROM;
  $("count").textContent = `${questionLength().toLocaleString("en")} of 2,000`;
});
$("scan").addEventListener("click", () => {
  if ($("scan").getAttribute("aria-disabled") === "true") return;
  scanFolder();
});
$("view-button").addEventListener("click", () => { setView(!listView); $("library").scrollIntoView(); });

/* Menu */
const LINKS = [["ask", "Ask", 0], ["result", "Answer", 1], ["past", "Past questions", 1], ["library", "Library", 2], ["today", "Used today", 3]]; // the last number is the 3D object
$("menu-links").append(...LINKS.map(([id, name], i) => {
  const link = el("a", { href: `#${id}`, ariaLabel: name }, el("span", { textContent: name, ariaHidden: "true" }));
  link.addEventListener("pointerenter", () => { scramble(link.firstChild, name, 420); turnMenu(i); });
  link.addEventListener("focus", () => turnMenu(i));
  link.addEventListener("click", (e) => { e.preventDefault(); setMenu(false); goTo(id); });
  const li = el("li", { id: `link-${id}` }, link); li.style.setProperty("--i", i);
  return li;
}));
/** Each link brings its own object to the front, with a fact from your library. */
function turnMenu(i) {
  scene?.turnMenu(LINKS[i][2]);
  if (!shown) return;
  const count = (status) => shown.documents.filter((d) => d.status === status).length, ready = count("indexed"), first = shown.usage[0];
  $("menu-fact").textContent = [
    `${ready} ${ready === 1 ? "PDF" : "PDFs"} ready to search`,
    `${$("source-list").children.length} ${$("source-list").children.length === 1 ? "source" : "sources"} in your last answer`,
    `${past.length} ${past.length === 1 ? "question" : "questions"} kept on this PC`,
    `${shown.documents.length} ${shown.documents.length === 1 ? "PDF" : "PDFs"} in your library, ${count("failed")} could not be read`,
    first ? `${Math.max(first.limit - first.used, 0)} ${modelName(first.model)} requests left today` : "",
  ][i];
}
let shown = null; // what GET /documents last returned
function goTo(id) { $(id).scrollIntoView({ behavior: motion ? "smooth" : "auto" }); }
let menuOpen = false, closing = 0;
function setMenu(open) {
  if (open === menuOpen) return;
  menuOpen = open;
  const box = $("menu-button").getBoundingClientRect(), x = box.left + box.width / 2, y = box.top + box.height / 2;
  $("menu").style.setProperty("--mx", `${x}px`); $("menu").style.setProperty("--my", `${y}px`);
  $("link-result").hidden = $("result").hidden; $("link-past").hidden = $("past").hidden;
  if (open) { turnMenu(0); }
  $("menu").classList.toggle("open", open);
  $("menu-button").setAttribute("aria-expanded", String(open));
  scramble($("menu-button"), open ? "Close" : "Menu", 350);
  scene?.setMenu(open);
  clearTimeout(closing);
  if (open) document.documentElement.classList.add("menu-open"); else closing = setTimeout(() => document.documentElement.classList.remove("menu-open"), 0);
  $("main").inert = open;
  document.documentElement.style.overflow = open ? "hidden" : "";
  if (open) { [...$("menu-links").children].forEach((li, i) => setTimeout(() => scramble(li.querySelector("span"), LINKS[i][1], 650), 200 + i * 75)); }
  else { $("menu-button").focus({ preventScroll: true }); }
}
$("menu-button").addEventListener("click", () => setMenu(!menuOpen));
$("menu-button").setAttribute("aria-label", "Menu");
addEventListener("keydown", (e) => { if (e.key === "Escape") setMenu(false); });
document.querySelector(".mark").addEventListener("click", (e) => { e.preventDefault(); setMenu(false); goTo("ask"); });

function setMotion(on, remember) {
  motion = on;
  document.documentElement.classList.toggle("calm", !on);
  $("motion-button").textContent = on ? "Turn animation off" : "Turn animation on";
  if (remember) try { localStorage.setItem("motion", on ? "on" : "off"); } catch { /* storage can be blocked */ }
  setView(listView);
  dirty = true;
}
$("motion-button").addEventListener("click", () => setMotion(!motion, true));
quiet.addEventListener("change", () => { if (!saved) setMotion(!quiet.matches, false); });

/* Dark or light mode. The choice is remembered. */
const root = document.documentElement;
function setTheme(light) {
  root.classList.toggle("light", light);
  $("theme-button").setAttribute("aria-label", light ? "Switch to dark mode" : "Switch to light mode");
  $("theme-button").title = light ? "Switch to dark mode" : "Switch to light mode";
  scene?.setLight(light, motion);
  dirty = true;
}
let changing = false;
$("theme-button").addEventListener("click", async () => {
  if (changing) return;
  const light = !root.classList.contains("light");
  try { localStorage.setItem("theme", light ? "light" : "dark"); } catch { /* storage can be blocked */ }
  if (!motion || !document.startViewTransition) { setTheme(light); return; }
  const b = $("theme-button").getBoundingClientRect();
  root.style.setProperty("--tx", `${b.left + b.width / 2}px`); root.style.setProperty("--ty", `${b.top + b.height / 2}px`);
  changing = true;
  try { await document.startViewTransition(() => setTheme(light)).finished; } finally { changing = false; }
});

/* Titles scramble into place the first time they are seen */
const seen = new IntersectionObserver((entries) => entries.forEach((entry) => {
  if (!entry.isIntersecting) return;
  const title = entry.target;
  if (title.dataset.done) return;
  title.dataset.done = "1";
  scramble(title.lastChild, title.dataset.text, 800);
}), { threshold: .4 });
document.querySelectorAll(".scramble").forEach((title) => {
  title.dataset.text = title.textContent;
  title.replaceChildren(el("span", { className: "sr", textContent: title.dataset.text }), el("span", { textContent: title.dataset.text, ariaHidden: "true" }));
  seen.observe(title);
});

/* One loop moves everything */
addEventListener("pointermove", (e) => Object.assign(pointer, { x: e.clientX, y: e.clientY, px: e.clientX / innerWidth * 2 - 1, py: e.clientY / innerHeight * 2 - 1, seen: performance.now() }));
let dirty = true, before = performance.now(), slow = 0, frames = 0;
addEventListener("resize", () => { scene?.resize(); dirty = true; });
addEventListener("scroll", () => { dirty = true; }, { passive: true });
const box = (node) => node.getBoundingClientRect();
function frame(now) {
  requestAnimationFrame(frame);
  const real = now - before, dt = clamp(real / 1000, .001, .033); before = now;
  if (!motion && !dirty) return;
  const away = motion ? clamp(scrollY / innerHeight) : 0;
  document.querySelector(".hero-copy").style.transform = away ? `perspective(1100px) translate3d(0, ${(away * 60).toFixed(1)}px, ${(-away * 300).toFixed(1)}px) rotateX(${(away * 34).toFixed(2)}deg)` : "";
  moveSources();
  scene?.draw(now, dt, { motion, pointer, ...shelfPlace(), slots: { desk: box($("desk-slot")), shelf: box($("shelf-slot")), menu: box($("menu-slot")), lab: [...document.querySelectorAll(".beaker-slot")].map(box) } });
  // On a slow graphics chip, draw with less detail.
  if (motion && now > 4000 && document.hasFocus()) { slow += real > 34 ? 1 : 0; frames += 1; if (frames === 120) { if (slow > 60) scene?.simpler(); slow = frames = 0; } }
  dirty = false;
}

/* ---------- Talking to DocLens ---------- */
const STOPPED = "DocLens is not running. Start it, then try again.";
/** Call the server. Gives { ok, data } or { ok: false, problem } with a sentence to show. */
async function call(path, options) {
  let response;
  try { response = await fetch(path, options); } catch { return { ok: false, problem: STOPPED }; }
  const data = await response.json().catch(() => null);
  if (response.ok && data) return { ok: true, data };
  return { ok: false, problem: typeof data?.detail === "string" ? data.detail : "DocLens could not do that. The window where it runs shows the details." };
}

async function askQuestion(question) {
  const before = following;
  setAsking(true); $("result").hidden = true; dirty = true;
  const { ok, data, problem } = await call("/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, doc_ids: choice, follows: following?.id }) });
  setAsking(false);
  if (ok) {
    if ($("question").value.trim() === question) $("question").value = ""; // the next one may be typed already
    if (following === before) endFollowUp();
    await refreshPast(); showAnswer(data);
  } else showProblem(question, problem);
  dirty = true; revealResult();
  refresh();
}

/* Past questions */
const PAST_FIRST = 8; // so that a long list does not push the library away
let past = [], pastAll = false;
async function refreshPast() {
  const { ok, data } = await call("/questions");
  if (ok) { past = data.questions; renderPast(); }
}
function renderPast() {
  $("past").hidden = past.length === 0;
  $("past-list").replaceChildren(...(pastAll ? past : past.slice(0, PAST_FIRST)).map((row) => {
    const open = el("button", { type: "button", className: "open-past", textContent: row.understood || row.question });
    open.addEventListener("click", () => openPast(row));
    const remove = el("button", { type: "button", className: "plain", textContent: "Delete", ariaLabel: `Delete the question ${row.understood || row.question}` });
    remove.addEventListener("click", () => confirmFirst({ title: "Delete this question?", name: row.understood || row.question, text: "The question and its answer are deleted for good.", no: "Keep it", yes: "Delete", during: "Deleting", act: () => deletePast(row) }));
    const when = new Date(row.asked_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
    return el("li", {}, open, el("div", {}, el("p", { textContent: when }), ...(row.found ? [] : [el("p", { textContent: "No answer found." })])), remove);
  }));
  $("past-more").hidden = past.length <= PAST_FIRST;
  $("past-more").textContent = pastAll ? "Show fewer" : `Show all ${past.length}`;
  dirty = true;
}
$("past-more").addEventListener("click", () => { pastAll = !pastAll; renderPast(); if (!pastAll) goTo("past"); });
async function openPast(row) {
  $("past-status").textContent = "";
  const { ok, data, problem } = await call(`/questions/${row.id}`);
  if (!ok) { $("past-status").textContent = problem; refreshPast(); return; }
  showAnswer(data);
  dirty = true; revealResult();
}
async function deletePast(row) {
  const { ok, problem } = await call(`/questions/${row.id}`, { method: "DELETE" });
  await refreshPast();
  if (!ok) return problem;
  focusAfterClosing(past.length ? "past-title" : "library-title");
}

/* The library is read again every 2 seconds during a folder check, and now and then otherwise,
   because n8n can start a check too. */
let scanning = false, drawn = "", nextLook = 0;
async function refresh() {
  clearTimeout(nextLook);
  const { ok, data, problem } = await call("/documents");
  if (ok) {
    scanning = data.scan.running;
    const { scan, ...rest } = data, now = JSON.stringify([rest, scanning && rest.documents.some((d) => d.status === "pending")]);
    if (now !== drawn) { drawn = now; renderDocuments(rest); } // drawing the booklets again takes a moment
    renderScan(scan.running, scan.last_scan);
  } else {
    scanning = false;
    $("scan-status").classList.add("problem"); $("scan-status").textContent = problem;
  }
  dirty = true;
  clearTimeout(nextLook);
  nextLook = setTimeout(refresh, scanning ? 2000 : 30000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

async function scanFolder() {
  renderScan(true); $("add-status").textContent = "";
  await call("/ingest/scan", { method: "POST" });
  refresh();
}

/* Adding PDFs: with the button, or by dropping them anywhere */
let adding = false;
async function addFiles(files) {
  if (adding || !files.length) return;
  adding = true;
  const added = [], notes = [], say = (text) => { $("add-status").textContent = text; dirty = true; };
  goTo("library");
  for (const [i, file] of files.entries()) {
    say(files.length > 1 ? `Adding ${i + 1} of ${files.length}: ${file.name}` : `Adding ${file.name}`);
    const { ok, data, problem } = /\.pdf$/i.test(file.name)
      ? await call(`/inbox/${encodeURIComponent(file.name)}`, { method: "PUT", headers: { "Content-Type": "application/pdf" }, body: file })
      : { ok: false, problem: `${file.name} is not a PDF.` };
    if (!ok) notes.push(problem);
    else if (data.added) { added.push(data.filename); refresh(); }
    else notes.push(`${data.filename} is already in your library.`);
    if (problem === STOPPED) break;
  }
  const done = added.length === 1 ? `Added ${added[0]}.` : added.length ? `Added ${added.length} PDFs.` : "";
  say([done, ...notes].filter(Boolean).join("\n"));
  adding = false;
  refresh();
}
/* Asking before something is removed. `act` returns a problem to show, or nothing when it worked. */
let confirmed = null, working = false;
function confirmFirst({ title, name, text, no, yes, during, act }) {
  confirmed = { act, yes, during };
  $("confirm-title").textContent = title; $("confirm-name").textContent = name; $("confirm-text").textContent = text;
  $("confirm-no").textContent = no; $("confirm-yes").textContent = yes; $("confirm-problem").textContent = "";
  $("confirm").showModal();
}
$("confirm-no").addEventListener("click", () => $("confirm").close());
$("confirm-yes").addEventListener("click", async () => {
  if (working) return;
  const { act, yes, during } = confirmed, busy = (on) => { working = on; $("confirm-yes").setAttribute("aria-disabled", String(on)); $("confirm-yes").textContent = on ? during : yes; };
  busy(true); $("confirm-problem").textContent = "";
  const problem = await act();
  busy(false);
  if (problem) $("confirm-problem").textContent = problem; else $("confirm").close();
});
$("confirm").addEventListener("cancel", (e) => { if (working) e.preventDefault(); }); // Escape

function askToRemove(doc) {
  confirmFirst({ title: "Remove this PDF?", name: softBreaks(doc.filename), text: "DocLens will no longer use it in answers. Past answers that quote it stay. The file goes to the Recycle Bin, so you can still get it back.", no: "Keep PDF", yes: "Remove PDF", during: "Removing", act: () => removePdf(doc) });
}
async function removePdf(doc) {
  const { ok, problem } = await call(`/documents/${doc.doc_id}`, { method: "DELETE" });
  if (!ok) return problem;
  $("add-status").textContent = `Removed ${doc.filename}.`;
  await refresh();
  focusAfterClosing("library-title");
}
/** The button that was used is gone, so the keyboard goes on from the title. */
const focusAfterClosing = (id) => $("confirm").addEventListener("close", () => $(id).focus({ preventScroll: true }), { once: true });
$("remove-front").addEventListener("click", () => { if (shown?.documents[captioned]) askToRemove(shown.documents[captioned]); });

document.querySelectorAll(".add").forEach((button) => button.addEventListener("click", () => $("files").click()));
$("files").addEventListener("change", () => { const files = [...$("files").files]; $("files").value = ""; addFiles(files); });
const holdsFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
addEventListener("dragover", (e) => { if (!holdsFiles(e)) return; e.preventDefault(); $("drop").classList.add("open"); });
addEventListener("dragleave", (e) => { if (!e.relatedTarget) $("drop").classList.remove("open"); });
addEventListener("drop", (e) => { if (!holdsFiles(e)) return; e.preventDefault(); $("drop").classList.remove("open"); addFiles([...e.dataTransfer.files]); });

async function start() {
  await Promise.all([400, 500, 600].map((w) => document.fonts.load(`${w} 40px "Funnel Display"`))); // the 3D pages are printed with it
  await new Promise((done) => requestAnimationFrame(() => setTimeout(done))); // show the words before preparing the 3D
  try { scene = createScene($("scene")); } catch (e) { console.warn(e); document.documentElement.classList.add("no-3d"); }
  setMotion(motion, false);
  setTheme(root.classList.contains("light"));
  await Promise.all([refresh(), refreshPast()]);
  await scene?.warm();
  document.querySelectorAll("h1 .line").forEach((line, i) => scramble(line, line.textContent, 1000 + i * 300));
  before = performance.now();
  requestAnimationFrame(frame);
}
start();
