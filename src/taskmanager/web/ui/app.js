/* PAME interface.

   Data flow, in one direction:
     Python snapshot (window.__BOOT__, then every bridge reply)  ->  S
     S + local view state (ui)  ->  render()  ->  DOM
   The page never edits S directly except for one optimistic tick (toggle),
   and every change goes through `act()`, which calls Python and receives the
   fresh snapshot back. Business rules (sorting, what is overdue) live in
   Python; this file only decides how things look and move. */
"use strict";

(() => {
  let S = window.__BOOT__;

  /* ======================================================================
     helpers
     ====================================================================== */

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
  const icon = (name, cls = "") => `<svg class="i ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
  const pad = (n) => String(n).padStart(2, "0");
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
  const debounce = (fn, ms) => { let id; return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); }; };
  const node = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const setHTML = (el, html) => { if (el && el._html !== html) { el.innerHTML = html; el._html = html; } };

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const motion = () => !reduced.matches;
  const EASE_OUT = "cubic-bezier(.22,1,.36,1)";
  const EASE_IO = "cubic-bezier(.65,0,.35,1)";
  const EASE_SPRING = "cubic-bezier(.34,1.4,.5,1)";
  const EASE_GLIDE = "cubic-bezier(.25,1.12,.45,1)";

  const CHECK = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5.5 12.5 4.3 4.3L18.5 8"/></svg>`;
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December"];

  /* ======================================================================
     dates — always local, always "YYYY-MM-DD" strings in state
     ====================================================================== */

  const Dt = {
    parse(iso) { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); },
    iso(d) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; },
    add(iso, n) { const d = Dt.parse(iso); d.setDate(d.getDate() + n); return Dt.iso(d); },
    diff(a, b) { return Math.round((Dt.parse(a) - Dt.parse(b)) / 864e5); },
    fmt(iso, opts) { return new Intl.DateTimeFormat("en-GB", opts).format(Dt.parse(iso)); },
    month(iso) { return iso.slice(0, 8) + "01"; },
    addMonths(iso, n) { const d = Dt.parse(Dt.month(iso)); d.setMonth(d.getMonth() + n); return Dt.iso(d); },
    weeks(monthIso) {
      const first = Dt.parse(monthIso);
      const end = Dt.iso(new Date(first.getFullYear(), first.getMonth() + 1, 0));
      let cursor = Dt.add(monthIso, -((first.getDay() + 6) % 7));
      const weeks = [];
      while (Dt.diff(cursor, end) <= 0) {
        const week = [];
        for (let i = 0; i < 7; i++) { week.push(cursor); cursor = Dt.add(cursor, 1); }
        weeks.push(week);
      }
      return weeks;
    },
  };

  function shortDate(iso) {
    const sameYear = iso.slice(0, 4) === S.today.slice(0, 4);
    return Dt.fmt(iso, sameYear ? { weekday: "short", day: "numeric", month: "short" }
                               : { day: "numeric", month: "short", year: "numeric" });
  }

  function relDay(iso) {
    const d = Dt.diff(iso, S.today);
    if (d === 0) return "today";
    if (d === 1) return "tomorrow";
    if (d === -1) return "yesterday";
    return d > 0 ? `in ${d} days` : `${-d} days ago`;
  }

  const isLate = (t) => !t.done && t.due && t.due < S.today;

  function dueOf(t) {
    if (t.done) return { text: "Done", tone: "success" };
    if (!t.due) return { text: "Someday", tone: "muted" };
    const d = Dt.diff(t.due, S.today);
    if (d < 0) return { text: d === -1 ? "1 day overdue" : `${-d} days overdue`, tone: "danger" };
    if (d === 0) return { text: "Today", tone: "warn" };
    if (d === 1) return { text: "Tomorrow", tone: "warn" };
    if (d <= 7) return { text: Dt.fmt(t.due, { weekday: "short", day: "numeric" }), tone: "info" };
    const sameYear = t.due.slice(0, 4) === S.today.slice(0, 4);
    return { text: Dt.fmt(t.due, sameYear ? { day: "numeric", month: "short" }
                                          : { day: "numeric", month: "short", year: "numeric" }), tone: "neutral" };
  }

  /* Exams store their time as free text; when it is in the picker's format
     ("28 July 2026, 9:00 AM") we can count down to it. */
  function examDate(text) {
    const m = /^\s*(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})/.exec(text || "");
    if (!m) return null;
    const mi = MONTHS.findIndex((n) => n.slice(0, 3).toLowerCase() === m[2].slice(0, 3).toLowerCase());
    if (mi < 0) return null;
    const d = new Date(Number(m[3]), mi, Number(m[1]));
    return d.getMonth() === mi ? Dt.iso(d) : null;
  }

  function examTime(text) {
    const m = /(\d{1,2}):(\d{2})\s*([AaPp][Mm])/.exec(text || "");
    if (!m) return null;
    return { h: Math.min(12, Math.max(1, Number(m[1]))), m: Math.min(59, Number(m[2])), ap: m[3].toUpperCase() };
  }

  function examPill(x) {
    const iso = examDate(x.time);
    if (!iso) return "";
    const d = Dt.diff(iso, S.today);
    if (d < 0) return `<span class="pill tone-muted">Finished</span>`;
    if (d === 0) return `<span class="pill tone-danger">Today</span>`;
    if (d === 1) return `<span class="pill tone-warn">Tomorrow</span>`;
    return `<span class="pill ${d <= 7 ? "tone-warn" : "tone-info"}">In ${d} days</span>`;
  }

  /* ======================================================================
     the bridge to Python
     ====================================================================== */

  const bridge = {
    ready: new Promise((resolve) => {
      if (window.pywebview && window.pywebview.api) resolve();
      else window.addEventListener("pywebviewready", () => resolve(), { once: true });
    }),
    async call(name, ...args) {
      await bridge.ready;
      let res;
      try {
        res = await window.pywebview.api[name](...args);
      } catch (err) {
        console.error(name, err);
        res = { ok: false, error: "PAME didn't respond. Try that again." };
      }
      if (res && res.state) setState(res.state);
      if (!res || !res.ok) throw new Error((res && res.error) || "Something went wrong.");
      return res.data;
    },
  };

  const inflight = new Set();

  /* Run a bridge call with one consistent treatment: no double submits,
     a toast on success (if `done` says so) and on every failure.
     Resolves to {data} on success, null on failure. */
  async function act(name, args = [], { done, tone = "success", key } = {}) {
    const k = key || name;
    if (inflight.has(k)) return null;
    inflight.add(k);
    try {
      const data = await bridge.call(name, ...args);
      const message = typeof done === "function" ? done(data) : done;
      if (message) toast(message, tone);
      return { data };
    } catch (err) {
      toast(err.message, "danger");
      return null;
    } finally {
      inflight.delete(k);
    }
  }

  let frame = 0;
  function setState(next) {
    S = next;
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; render(); });
  }

  /* ======================================================================
     motion: keyed lists that animate what changed
     ====================================================================== */

  /* Make `list` show `items`, reusing elements by key. New items fade in,
     removed ones fade out where they stood, and everything that moved glides
     to its new place (FLIP). An element is only rebuilt when its markup
     actually changed, so typing, focus and hover survive unrelated updates. */
  function reconcile(list, items, keyOf, render, { animate = true, empty = "" } = {}) {
    if (!list) return;
    const go = animate && motion() && list.isConnected && list.getClientRects().length > 0;
    const before = new Map();
    for (const child of Array.from(list.children)) {
      if (child._leaving) continue;
      if (child.dataset.key == null) { child.remove(); continue; }
      before.set(child.dataset.key, child);
    }
    const first = new Map();
    const base = go ? list.getBoundingClientRect() : null;
    if (go) before.forEach((el, k) => first.set(k, el.getBoundingClientRect()));

    const next = [];
    for (const item of items) {
      const key = String(keyOf(item));
      const html = render(item).trim();
      let el = before.get(key);
      if (el) {
        before.delete(key);
        if (el._html !== html) {
          const fresh = node(html);
          fresh.dataset.key = key;
          fresh._html = html;
          if (el.dataset.state !== fresh.dataset.state) fresh.classList.add("changed");
          el.replaceWith(fresh);
          el = fresh;
        }
      } else {
        el = node(html);
        el.dataset.key = key;
        el._html = html;
        el._new = true;
      }
      next.push(el);
    }

    before.forEach((el, k) => {
      if (!go) { el.remove(); return; }
      const r = first.get(k);
      el._leaving = true;
      Object.assign(el.style, {
        position: "absolute", margin: "0", zIndex: "0", pointerEvents: "none",
        left: `${r.left - base.left - list.clientLeft}px`, top: `${r.top - base.top - list.clientTop}px`,
        width: `${r.width}px`, height: `${r.height}px`,
      });
      el.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.95)" }],
                 { duration: 240, easing: EASE_IO, fill: "forwards" }).onfinish = () => el.remove();
    });

    let prev = null;
    for (const el of next) {
      const want = prev ? prev.nextElementSibling : list.firstElementChild;
      if (want !== el) list.insertBefore(el, want);
      prev = el;
    }

    if (!items.length && empty) {
      const e = node(empty);
      list.append(e);
      if (go) e.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 300, delay: 120, easing: EASE_OUT, fill: "backwards" });
    }

    for (const el of next) {
      const fresh = el._new;
      el._new = false;
      if (!go) continue;
      if (fresh) {
        el.animate([{ opacity: 0, transform: "translateY(10px) scale(.97)" }, { opacity: 1, transform: "none" }],
                   { duration: 420, easing: EASE_OUT });
        continue;
      }
      const f = first.get(el.dataset.key);
      if (!f) continue;
      const l = el.getBoundingClientRect();
      const dx = f.left - l.left;
      const dy = f.top - l.top;
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1) continue;
      el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }],
                 { duration: 520, easing: EASE_GLIDE });
    }
  }

  function enterPanels(root, { first = false } = {}) {
    if (!motion()) return;
    $$(".glass", root).forEach((el, i) => {
      el.animate([{ opacity: 0, transform: "translateY(16px) scale(.985)" }, { opacity: 1, transform: "none" }],
                 { duration: first ? 700 : 460, delay: (first ? 160 : 0) + i * (first ? 80 : 45), easing: EASE_OUT, fill: "backwards" });
    });
  }

  /* ======================================================================
     toasts, modals, confirm, date picker
     ====================================================================== */

  function toast(message, tone = "success") {
    const host = $("#toasts");
    const glyph = tone === "danger" ? "alert" : tone === "success" ? "check" : "trash";
    const el = node(`<div class="toast glass tone-${tone}" role="${tone === "danger" ? "alert" : "status"}">${icon(glyph)}<span>${esc(message)}</span></div>`);
    host.append(el);
    if (motion()) el.animate([{ opacity: 0, transform: "translateY(18px) scale(.92)" }, { opacity: 1, transform: "none" }],
                             { duration: 460, easing: EASE_SPRING });
    const close = () => {
      if (!el.isConnected || el._closing) return;
      el._closing = true;
      if (!motion()) { el.remove(); return; }
      el.animate([{ opacity: 1 }, { opacity: 0, transform: "translateY(10px) scale(.96)" }],
                 { duration: 220, easing: EASE_IO, fill: "forwards" }).onfinish = () => el.remove();
    };
    el.addEventListener("click", close);
    setTimeout(close, tone === "danger" ? 6500 : 3400);
    while (host.children.length > 3) host.firstElementChild.remove();
  }

  const overlayOpen = () => $("#layer").children.length > 0;

  function trapFocus(e, box) {
    const items = $$("button, input, textarea, select, [tabindex]:not([tabindex='-1'])", box)
      .filter((el) => !el.disabled && el.getClientRects().length);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }

  function openModal({ html, onSubmit, onClose }) {
    const opener = document.activeElement;
    const root = node(`<div class="modal-root"><div class="scrim"></div>
      <form class="modal glass" role="dialog" aria-modal="true" aria-labelledby="m-title" novalidate>${html}</form></div>`);
    $("#layer").append(root);
    const scrim = $(".scrim", root);
    const box = $(".modal", root);
    if (motion()) {
      scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 280, easing: EASE_OUT });
      box.animate([{ opacity: 0, transform: "translateY(18px) scale(.95)" }, { opacity: 1, transform: "none" }],
                  { duration: 460, easing: EASE_SPRING });
    }
    let closed = false;
    const ctl = {
      root, box,
      close() {
        if (closed) return;
        closed = true;
        const finish = () => {
          root.remove();
          if (opener && opener.isConnected) opener.focus({ preventScroll: true });
          if (onClose) onClose();
        };
        if (!motion()) { finish(); return; }
        scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: EASE_IO, fill: "forwards" });
        box.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(10px) scale(.97)" }],
                    { duration: 200, easing: EASE_IO, fill: "forwards" }).onfinish = finish;
      },
    };
    scrim.addEventListener("click", () => ctl.close());
    root.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); ctl.close(); }
      else if (e.key === "Tab") trapFocus(e, box);
    });
    box.addEventListener("submit", (e) => { e.preventDefault(); if (onSubmit) onSubmit(ctl); });
    box.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) ctl.close(); });
    requestAnimationFrame(() => {
      const f = $("[autofocus]", box) || $("input, textarea", box) || $("button[type=submit]", box);
      if (f) { f.focus(); if (f.select && f.dataset.select !== undefined) f.select(); }
    });
    return ctl;
  }

  function confirmBox({ title, text, yes = "Delete" }) {
    return new Promise((resolve) => {
      let answer = false;
      openModal({
        html: `<h2 class="modal-title" id="m-title">${esc(title)}</h2>
               <p class="modal-text">${esc(text)}</p>
               <div class="modal-actions">
                 <button type="button" class="btn btn-quiet" data-close>Cancel</button>
                 <button type="submit" class="btn btn-danger" autofocus>${esc(yes)}</button>
               </div>`,
        onSubmit: (m) => { answer = true; m.close(); },
        onClose: () => resolve(answer),
      });
    });
  }

  /* A month picker that floats by its button. With `withTime` it also takes
     an hour, minute and AM/PM, and waits for "Use this time". */
  function datePicker(anchor, { value, onPick, clearable = false, withTime = false, time = null }) {
    let view = Dt.month(value || S.today);
    let selected = value || (withTime ? S.today : null);
    const t = time ? { ...time } : { h: 9, m: 0, ap: "AM" };
    const opener = document.activeElement;
    const catcher = node(`<div class="pop-catch"></div>`);
    const pop = node(`<div class="popover glass" role="dialog" aria-label="Choose a date"></div>`);
    $("#layer").append(catcher, pop);

    const timeRow = () => `
      <div class="dp-time">${icon("clock")}
        <input class="field" data-t="h" inputmode="numeric" maxlength="2" value="${t.h}" aria-label="Hour">
        <span>:</span>
        <input class="field" data-t="m" inputmode="numeric" maxlength="2" value="${pad(t.m)}" aria-label="Minutes">
        <div class="seg plain" role="group" aria-label="AM or PM">
          <button type="button" data-ap="AM" aria-selected="${t.ap === "AM"}">AM</button>
          <button type="button" data-ap="PM" aria-selected="${t.ap === "PM"}">PM</button>
        </div>
      </div>`;

    function draw(dir = 0) {
      const days = Dt.weeks(view).flat();
      pop.innerHTML = `
        <div class="dp-head">
          <button type="button" class="icon-btn" data-dp="prev" aria-label="Previous month">${icon("left")}</button>
          <span class="dp-title">${Dt.fmt(view, { month: "long", year: "numeric" })}</span>
          <button type="button" class="icon-btn" data-dp="next" aria-label="Next month">${icon("right")}</button>
        </div>
        <div class="dp-week">${["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d) => `<span>${d}</span>`).join("")}</div>
        <div class="dp-grid">${days.map((d) => `<button type="button" class="dp-day${d.slice(0, 7) !== view.slice(0, 7) ? " out" : ""}${d === S.today ? " today" : ""}${d === selected ? " sel" : ""}" data-day="${d}" aria-label="${Dt.fmt(d, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}">${Number(d.slice(8))}</button>`).join("")}</div>
        ${withTime ? timeRow() : ""}
        <div class="dp-foot">
          <span><button type="button" class="link-btn" data-dp="today">Today</button>
          ${clearable ? `&nbsp;&nbsp;<button type="button" class="link-btn" data-dp="clear">No date</button>` : ""}</span>
          ${withTime ? `<button type="button" class="btn btn-primary btn-sm" data-dp="done">Use this time</button>` : ""}
        </div>`;
      if (dir && motion()) {
        $(".dp-grid", pop).animate([{ opacity: 0, transform: `translateX(${dir * 16}px)` }, { opacity: 1, transform: "none" }],
                                   { duration: 280, easing: EASE_OUT });
      }
    }

    function place() {
      const r = anchor.getBoundingClientRect();
      const w = pop.offsetWidth;
      const h = pop.offsetHeight;
      let y = r.bottom + 8;
      if (y + h > innerHeight - 12) y = Math.max(12, r.top - h - 8);
      const x = Math.min(Math.max(12, r.right - w), innerWidth - w - 12);
      pop.style.left = `${x}px`;
      pop.style.top = `${y}px`;
    }

    let closed = false;
    function close() {
      if (closed) return;
      closed = true;
      catcher.remove();
      const finish = () => { pop.remove(); if (opener && opener.isConnected) opener.focus({ preventScroll: true }); };
      if (!motion()) { finish(); return; }
      pop.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-4px) scale(.97)" }],
                  { duration: 160, easing: EASE_IO, fill: "forwards" }).onfinish = finish;
    }

    function readTime() {
      const h = parseInt($("[data-t=h]", pop)?.value, 10);
      const m = parseInt($("[data-t=m]", pop)?.value, 10);
      t.h = Number.isFinite(h) ? Math.min(12, Math.max(1, h)) : 12;
      t.m = Number.isFinite(m) ? Math.min(59, Math.max(0, m)) : 0;
    }

    function finish(day) {
      if (withTime) readTime();
      onPick(day, withTime ? { ...t } : null);
      close();
    }

    pop.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (withTime && $("[data-t=h]", pop)) readTime();
      const what = b.dataset.dp;
      if (what === "prev") { view = Dt.addMonths(view, -1); draw(-1); }
      else if (what === "next") { view = Dt.addMonths(view, 1); draw(1); }
      else if (what === "today") { selected = S.today; view = Dt.month(S.today); if (withTime) draw(); else finish(selected); }
      else if (what === "clear") finish(null);
      else if (what === "done") finish(selected || S.today);
      else if (b.dataset.day) { selected = b.dataset.day; if (withTime) { view = Dt.month(selected); draw(); } else finish(selected); }
      else if (b.dataset.ap) { t.ap = b.dataset.ap; draw(); }
    });
    pop.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === "Enter" && e.target.matches("input")) { e.preventDefault(); finish(selected || S.today); }
      else if (e.key === "Tab") trapFocus(e, pop);
    });
    catcher.addEventListener("click", close);

    draw();
    place();
    if (motion()) pop.animate([{ opacity: 0, transform: "translateY(-6px) scale(.96)" }, { opacity: 1, transform: "none" }],
                              { duration: 320, easing: EASE_SPRING });
    ($(".dp-day.sel", pop) || $(".dp-day.today", pop) || $(".dp-day", pop)).focus();
  }

  /* ======================================================================
     shared bits of markup
     ====================================================================== */

  const FILTERS = [["all", "All"], ["open", "In progress"], ["done", "Completed"], ["late", "Overdue"]];

  function segHtml(id, options, value) {
    return `<div class="seg" role="tablist" id="${id}"><span class="seg-thumb" aria-hidden="true"></span>${
      options.map(([v, label]) => `<button type="button" role="tab" data-seg="${v}" aria-selected="${v === value}">${esc(label)}<span class="seg-n"></span></button>`).join("")}</div>`;
  }

  function updateSeg(seg, value, counts) {
    if (!seg) return;
    $$("button[data-seg]", seg).forEach((b) => {
      b.setAttribute("aria-selected", String(b.dataset.seg === value));
      const n = $(".seg-n", b);
      if (n && counts) n.textContent = counts[b.dataset.seg] ? String(counts[b.dataset.seg]) : "";
    });
    placeThumb(seg);
  }

  function placeThumb(seg, instant = false) {
    const b = $('button[aria-selected="true"]', seg);
    const thumb = $(".seg-thumb", seg);
    if (!b || !thumb) return;
    if (instant || !seg._placed) thumb.style.transition = "none";
    thumb.style.width = `${b.offsetWidth}px`;
    thumb.style.transform = `translateX(${b.offsetLeft}px)`;
    if (instant || !seg._placed) { void thumb.offsetWidth; thumb.style.transition = ""; seg._placed = true; }
  }

  function filterTasks(filter, query, day) {
    let list = S.tasks;
    if (filter === "open") list = list.filter((t) => !t.done);
    else if (filter === "done") list = list.filter((t) => t.done);
    else if (filter === "late") list = list.filter(isLate);
    if (day) list = list.filter((t) => t.due === day);
    const q = (query || "").trim().toLowerCase();
    if (q) list = list.filter((t) => t.title.toLowerCase().includes(q) || t.description.toLowerCase().includes(q));
    return list;
  }

  function taskCounts() {
    const done = S.tasks.filter((t) => t.done).length;
    return { all: S.tasks.length, open: S.tasks.length - done, done, late: S.tasks.filter(isLate).length };
  }

  function taskRow(t, { pill = true } = {}) {
    const d = dueOf(t);
    return `<div class="row task" data-state="${t.done ? "done" : "open"}">
      <button class="check${t.done ? " on" : ""}" data-act="toggle" data-id="${t.id}" aria-pressed="${t.done}" aria-label="${t.done ? "Mark as not done" : "Mark as done"}">${CHECK}</button>
      <div class="row-main" data-act="toggle" data-id="${t.id}">
        <div class="row-title"><span>${esc(t.title)}</span></div>
        ${t.description ? `<div class="row-note">${esc(t.description)}</div>` : ""}
      </div>
      ${pill ? `<span class="pill tone-${d.tone}">${esc(d.text)}</span>` : ""}
      <button class="icon-btn danger" data-act="delete-task" data-id="${t.id}" aria-label="Delete “${esc(t.title)}”">${icon("trash")}</button>
    </div>`;
  }

  const emptyHtml = (glyph, title, text) =>
    `<div class="empty">${icon(glyph)}<strong>${esc(title)}</strong><p>${esc(text)}</p></div>`;

  /* ======================================================================
     view state that is the page's own business
     ====================================================================== */

  const ui = {
    page: null,
    composer: "",
    homeFilter: "all", homeSearch: "", day: null,
    taskFilter: "all", taskSearch: "", drafts: {},
    calMonth: null, calDay: null,
    folder: null, category: null,
  };

  /* ======================================================================
     Home
     ====================================================================== */

  const ARC = { cx: 150, cy: 136, r: 114 };
  let arcShown = 0;
  let arcFrame = 0;

  function arcSvg() {
    const { cx, cy, r } = ARC;
    const d = `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`;
    return `<svg class="arc" viewBox="0 0 300 150" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
      <defs>
        <linearGradient id="arcGrad" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" style="stop-color:var(--arc-a)"/><stop offset="1" style="stop-color:var(--arc-b)"/>
        </linearGradient>
        <radialGradient id="sunGlow">
          <stop offset="0" style="stop-color:var(--sun-glow);stop-opacity:.8"/>
          <stop offset="1" style="stop-color:var(--sun-glow);stop-opacity:0"/>
        </radialGradient>
        <clipPath id="aboveHorizon"><rect x="0" y="-30" width="300" height="${cy + 30}"/></clipPath>
      </defs>
      <path class="arc-track" d="${d}" pathLength="100"/>
      <path class="arc-fill" id="arcFill" d="${d}" pathLength="100" stroke="url(#arcGrad)" stroke-dasharray="0 100"/>
      <g clip-path="url(#aboveHorizon)"><g id="arcSun" transform="translate(${cx - r} ${cy})">
        <circle r="26" fill="url(#sunGlow)"/><circle class="arc-sun-core" r="9"/>
      </g></g>
      <line class="arc-horizon" x1="8" y1="${cy}" x2="292" y2="${cy}"/>
    </svg>`;
  }

  /* Progress is the sun crossing the sky: it rises as you finish tasks and
     sets when everything is done. */
  function setArc(target) {
    const fill = $("#arcFill");
    const sun = $("#arcSun");
    if (!fill || !sun) return;
    cancelAnimationFrame(arcFrame);
    const from = arcShown;
    const paint = (p) => {
      arcShown = p;
      fill.setAttribute("stroke-dasharray", `${(p * 100).toFixed(2)} 100`);
      fill.style.opacity = p > 0.004 ? "1" : "0";
      const a = Math.PI * (1 - p);
      sun.setAttribute("transform", `translate(${(ARC.cx + ARC.r * Math.cos(a)).toFixed(2)} ${(ARC.cy - ARC.r * Math.sin(a)).toFixed(2)})`);
    };
    if (!motion() || Math.abs(target - from) < 0.001) { paint(target); return; }
    const start = performance.now();
    const duration = 1200;
    const step = (now) => {
      const k = Math.min(1, (now - start) / duration);
      paint(from + (target - from) * (1 - Math.pow(1 - k, 3)));
      if (k < 1) arcFrame = requestAnimationFrame(step);
    };
    arcFrame = requestAnimationFrame(step);
  }

  let previewSeq = 0;
  const previewTask = debounce(async () => {
    const text = ui.composer.trim();
    const seq = ++previewSeq;
    if (!text) { paintPreview(null); return; }
    let parsed;
    try { parsed = await bridge.call("parse_task", text); } catch { return; }
    if (seq === previewSeq) paintPreview(parsed);
  }, 70);

  function paintPreview(p) {
    const box = $("#parse");
    if (!box) return;
    const slot = (name) => $(`[data-slot=${name}]`, box);
    const show = (name, value) => {
      const el = slot(name);
      el.hidden = !value;
      if (value) $("span", el).textContent = value;
    };
    slot("hint").hidden = !!p;
    show("title", p && p.title);
    show("due", p && p.due ? `${shortDate(p.due)}, ${relDay(p.due)}` : "");
    show("note", p && p.note);
    box.classList.add("open");
  }

  const home = {
    mount(el) {
      el.innerHTML = `<div class="home">
        <section class="glass composer">
          <form class="composer-form" id="composer" autocomplete="off">
            <span class="composer-icon">${icon("plus")}</span>
            <input class="composer-input" id="composerInput" maxlength="5000" spellcheck="true"
                   placeholder="Call the dentist next friday: ask about the crown" aria-label="New task">
            <button class="btn btn-primary" type="submit">Add task</button>
          </form>
          <div class="parse" id="parse" aria-live="polite"><div><div class="parse-inner">
            <span class="parse-item parse-hint" data-slot="hint">Write it the way you'd say it. The date and any note are picked out as you type.</span>
            <span class="parse-item" data-slot="title" hidden><b>Title</b><span></span></span>
            <span class="parse-item due" data-slot="due" hidden><b>Due</b><span></span></span>
            <span class="parse-item" data-slot="note" hidden><b>Note</b><span></span></span>
          </div></div></div>
        </section>
        <div class="home-side">
          <section class="glass panel">
            <header class="panel-head"><h2>Progress</h2></header>
            <div class="arc-wrap">${arcSvg()}<p class="arc-line" id="arcLine"></p></div>
            <div class="stats" id="stats">
              <button class="stat open" data-act="stat" data-filter="open"><span class="stat-n" id="stOpen">0</span><span class="stat-k">In progress</span></button>
              <button class="stat done" data-act="stat" data-filter="done"><span class="stat-n" id="stDone">0</span><span class="stat-k">Completed</span></button>
              <button class="stat late" data-act="stat" data-filter="late"><span class="stat-n" id="stLate">0</span><span class="stat-k">Overdue</span></button>
            </div>
          </section>
          <section class="glass panel">
            <header class="panel-head"><h2>This week</h2><span class="head-tools"><button class="link-btn" data-act="clear-day" id="clearDay" hidden>Show all days</button></span></header>
            <div class="week" id="week"></div>
          </section>
          <section class="glass panel someday">
            <header class="panel-head"><h2>Someday<span class="count" id="somedayCount"></span></h2></header>
            <div class="scroll"><div class="flip-list" id="someday"></div></div>
          </section>
        </div>
        <section class="glass panel list-panel">
          <header class="panel-head">
            <h2>Tasks<span class="count" id="homeCount"></span></h2>
            <div class="head-tools"><label class="search">${icon("search")}<input class="field" id="homeSearch" placeholder="Search tasks" aria-label="Search tasks" autocomplete="off"></label></div>
          </header>
          ${segHtml("homeFilter", FILTERS, ui.homeFilter)}
          <p class="filter-note" id="dayNote" hidden></p>
          <div class="scroll"><div class="flip-list" id="homeList"></div></div>
        </section>
      </div>`;

      const input = $("#composerInput");
      input.value = ui.composer;
      input.addEventListener("input", () => { ui.composer = input.value; previewTask(); });
      $("#composer").addEventListener("submit", (e) => { e.preventDefault(); addTask(); });
      const search = $("#homeSearch");
      search.value = ui.homeSearch;
      search.addEventListener("input", () => { ui.homeSearch = search.value; render(); });
      search.addEventListener("keydown", (e) => { if (e.key === "Escape" && search.value) { e.stopPropagation(); search.value = ""; ui.homeSearch = ""; render(); } });

      arcShown = 0;
      paintPreview(null);
      if (ui.composer) previewTask();
      this.update({ initial: true });
    },

    update({ initial = false } = {}) {
      const c = taskCounts();
      setArc(c.all ? c.done / c.all : 0);
      $("#arcLine").innerHTML = !c.all
        ? `No tasks yet<small>Add your first one above.</small>`
        : c.done === c.all
          ? `All ${c.all} done<small>Nothing left on the list.</small>`
          : `${c.done} of ${c.all} done<small>${plural(c.open, "task")} still to go</small>`;
      $("#stOpen").textContent = c.open;
      $("#stDone").textContent = c.done;
      $("#stLate").textContent = c.late;
      $$(".stat", $("#stats")).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === ui.homeFilter)));

      const counts = {};
      S.tasks.forEach((t) => { if (t.due && !t.done) counts[t.due] = (counts[t.due] || 0) + 1; });
      const days = Array.from({ length: 7 }, (_, i) => Dt.add(S.today, i));
      setHTML($("#week"), days.map((d) => `
        <button class="day${d === S.today ? " today" : ""}" data-act="pick-day" data-date="${d}" aria-pressed="${ui.day === d}"
                aria-label="${Dt.fmt(d, { weekday: "long", day: "numeric", month: "long" })}, ${plural(counts[d] || 0, "task")} due">
          <span class="day-w">${Dt.fmt(d, { weekday: "short" })}</span>
          <span class="day-n">${Number(d.slice(8))}</span>
          <span class="day-dots">${"<i></i>".repeat(Math.min(3, counts[d] || 0))}</span>
        </button>`).join(""));
      $("#clearDay").hidden = !ui.day;

      const undated = S.tasks.filter((t) => !t.due && !t.done);
      $("#somedayCount").textContent = undated.length || "";
      reconcile($("#someday"), undated, (t) => t.id,
        (t) => `<button class="mini-row" data-act="toggle" data-id="${t.id}" title="Mark as done"><span class="ring"></span><span>${esc(t.title)}</span></button>`,
        { animate: !initial, empty: `<p class="side-empty">Tasks without a date land here, so they don't get lost.</p>` });

      const shown = filterTasks(ui.homeFilter, ui.homeSearch, ui.day);
      $("#homeCount").textContent = shown.length || "";
      updateSeg($("#homeFilter"), ui.homeFilter, c);
      const note = $("#dayNote");
      note.hidden = !ui.day;
      if (ui.day) note.innerHTML = `Showing ${esc(shortDate(ui.day))} only. <button class="link-btn" data-act="clear-day">Show every day</button>`;
      reconcile($("#homeList"), shown, (t) => t.id, taskRow, {
        animate: !initial,
        empty: S.tasks.length
          ? emptyHtml("search", "Nothing matches", "Try another filter, day or search.")
          : emptyHtml("tasks", "No tasks yet", "Write one the way you'd say it, like “pay rent on the 25th”, and press Enter."),
      });
    },

    focus() { $("#composerInput")?.focus(); },
    search() { $("#homeSearch")?.focus(); },
  };

  async function addTask() {
    const input = $("#composerInput");
    const text = input.value.trim();
    if (!text) { toast("Type what you need to do first.", "danger"); input.focus(); return; }
    const r = await act("add_task", [text], { done: (t) => `Added “${t.title}”` });
    if (!r) return;
    input.value = "";
    ui.composer = "";
    previewSeq++;
    paintPreview(null);
    input.focus();
  }

  /* ======================================================================
     Tasks
     ====================================================================== */

  function taskCard(t) {
    const draft = ui.drafts[t.id];
    const title = draft ? draft.title : t.title;
    const desc = draft ? draft.description : t.description;
    const dirty = !!draft && (draft.title !== t.title || draft.description !== t.description);
    const d = dueOf(t);
    return `<article class="card tcard${dirty ? " dirty" : ""}" data-state="${t.done ? "done" : "open"}">
      <div class="card-top">
        <button class="check${t.done ? " on" : ""}" data-act="toggle" data-id="${t.id}" aria-pressed="${t.done}" aria-label="${t.done ? "Mark as not done" : "Mark as done"}">${CHECK}</button>
        <textarea class="tcard-title" rows="1" data-edit="title" data-id="${t.id}" maxlength="500" spellcheck="true" aria-label="Task title">${esc(title)}</textarea>
      </div>
      <textarea class="tcard-desc" data-edit="description" data-id="${t.id}" maxlength="5000" spellcheck="true" placeholder="Add a description" aria-label="Description">${esc(desc)}</textarea>
      <footer class="card-foot">
        <button class="pill tone-${d.tone}" data-act="due" data-id="${t.id}" title="Change the date">${icon("calendar")}${esc(d.text)}</button>
        <span class="added">Added ${esc(shortDate(t.created))}</span>
        <span class="spacer"></span>
        <div class="save-bar">
          <button class="btn btn-quiet btn-sm" data-act="discard" data-id="${t.id}">Discard</button>
          <button class="btn btn-primary btn-sm" data-act="save" data-id="${t.id}">Save</button>
        </div>
        <button class="icon-btn danger" data-act="delete-task" data-id="${t.id}" aria-label="Delete “${esc(t.title)}”">${icon("trash")}</button>
      </footer>
    </article>`;
  }

  const tasksPage = {
    mount(el) {
      el.innerHTML = `<section class="glass panel board">
        <header class="panel-head">
          <h2>All tasks<span class="count" id="taskCount"></span></h2>
          <div class="head-tools">
            ${segHtml("taskFilter", FILTERS, ui.taskFilter)}
            <label class="search">${icon("search")}<input class="field" id="taskSearch" placeholder="Search tasks" aria-label="Search tasks" autocomplete="off"></label>
          </div>
        </header>
        <div class="scroll"><div class="card-grid flip-list" id="taskGrid"></div></div>
      </section>`;
      const search = $("#taskSearch");
      search.value = ui.taskSearch;
      search.addEventListener("input", () => { ui.taskSearch = search.value; render(); });
      search.addEventListener("keydown", (e) => { if (e.key === "Escape" && search.value) { e.stopPropagation(); search.value = ""; ui.taskSearch = ""; render(); } });

      const grid = $("#taskGrid");
      grid.addEventListener("input", (e) => {
        const field = e.target.dataset.edit;
        if (!field) return;
        const id = Number(e.target.dataset.id);
        const t = S.tasks.find((x) => x.id === id);
        if (!t) return;
        if (field === "title" && /\n/.test(e.target.value)) e.target.value = e.target.value.replace(/\s*\n+\s*/g, " ");
        const draft = ui.drafts[id] || (ui.drafts[id] = { title: t.title, description: t.description });
        draft[field] = e.target.value;
        const dirty = draft.title !== t.title || draft.description !== t.description;
        if (!dirty) delete ui.drafts[id];
        const card = e.target.closest(".card");
        card.classList.toggle("dirty", dirty);
        card._html = taskCard(t).trim();   // so an unrelated refresh won't rebuild this card mid-typing
      });
      grid.addEventListener("keydown", (e) => {
        const id = Number(e.target.dataset?.id);
        if (!e.target.dataset?.edit) return;
        if (e.key === "Escape" && ui.drafts[id]) { e.preventDefault(); e.stopPropagation(); discardTask(id); }
        else if (e.key === "Enter" && (e.ctrlKey || e.target.dataset.edit === "title")) { e.preventDefault(); saveTask(id); }
      });
      this.update({ initial: true });
    },
    update({ initial = false } = {}) {
      const shown = filterTasks(ui.taskFilter, ui.taskSearch, null);
      $("#taskCount").textContent = shown.length || "";
      updateSeg($("#taskFilter"), ui.taskFilter, taskCounts());
      reconcile($("#taskGrid"), shown, (t) => t.id, taskCard, {
        animate: !initial,
        empty: S.tasks.length
          ? emptyHtml("search", "Nothing matches", "Try another filter or search.")
          : emptyHtml("tasks", "No tasks to show", "Add tasks from Home and they appear here as cards you can edit."),
      });
    },
    search() { $("#taskSearch")?.focus(); },
  };

  async function saveTask(id) {
    const draft = ui.drafts[id];
    if (!draft) return;
    if (!draft.title.trim()) { toast("A task needs a title.", "danger"); return; }
    const r = await act("update_task", [id, draft.title, draft.description],
                        { key: `save${id}`, done: (t) => `Saved “${t.title}”` });
    if (r) { delete ui.drafts[id]; render(); }
  }

  function discardTask(id) {
    delete ui.drafts[id];
    render();
  }

  /* ======================================================================
     Calendar
     ====================================================================== */

  let previewEventSeq = 0;
  const previewEvent = debounce(async () => {
    const hint = $("#eventHint");
    const input = $("#eventInput");
    if (!hint || !input) return;
    const text = input.value.trim();
    const seq = ++previewEventSeq;
    if (!text) { hint.innerHTML = "A time makes it a meeting. No time makes it a note."; return; }
    let p;
    try { p = await bridge.call("parse_event", text); } catch { return; }
    if (seq !== previewEventSeq || !$("#eventHint")) return;
    const what = p.time ? `<b>Meeting at ${esc(p.displayTime)}</b>` : `<b>Note</b>`;
    hint.innerHTML = `${what}: ${esc(p.title || "…")}${p.note ? ", with details" : ""}`;
  }, 70);

  const calendar = {
    mount(el) {
      ui.calMonth = ui.calMonth || Dt.month(S.today);
      ui.calDay = ui.calDay || S.today;
      el.innerHTML = `<div class="cal">
        <section class="glass panel">
          <header class="panel-head">
            <h2 class="month-title" id="monthTitle"></h2>
            <div class="head-tools">
              <button class="icon-btn" data-act="month" data-step="-1" aria-label="Previous month">${icon("left")}</button>
              <button class="btn btn-quiet btn-sm" data-act="cal-today">Today</button>
              <button class="icon-btn" data-act="month" data-step="1" aria-label="Next month">${icon("right")}</button>
            </div>
          </header>
          <div class="weekdays">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<span>${d}</span>`).join("")}</div>
          <div class="month-grid" id="monthGrid"></div>
          <footer class="legend"><span><i style="background:var(--accent)"></i>Meeting or note</span><span><i style="background:var(--info)"></i>Task due</span></footer>
        </section>
        <section class="glass panel">
          <h2 class="day-title" id="dayTitle"></h2>
          <p class="day-sub" id="daySub"></p>
          <form class="field-row event-form" id="eventForm" autocomplete="off">
            <input class="field" id="eventInput" maxlength="5000" placeholder="Standup at 9:30" aria-label="Add a meeting or note">
            <button class="btn btn-primary btn-sm" type="submit" style="height:40px">Add</button>
          </form>
          <p class="event-hint" id="eventHint">A time makes it a meeting. No time makes it a note.</p>
          <div class="scroll"><div class="flip-list" id="dayList"></div></div>
        </section>
      </div>`;
      $("#eventForm").addEventListener("submit", (e) => { e.preventDefault(); addEvent(); });
      $("#eventInput").addEventListener("input", previewEvent);
      this.observer = new ResizeObserver(() => this.drawGrid());
      this.observer.observe($("#monthGrid"));
      this.update({ initial: true });
    },
    unmount() { this.observer?.disconnect(); },
    update({ initial = false } = {}) {
      this.drawGrid();
      this.drawDay(!initial);
    },
    drawGrid(dir = 0) {
      const grid = $("#monthGrid");
      if (!grid) return;
      $("#monthTitle").textContent = Dt.fmt(ui.calMonth, { month: "long", year: "numeric" });
      const weeks = Dt.weeks(ui.calMonth);
      grid.style.gridTemplateRows = `repeat(${weeks.length}, minmax(0, 1fr))`;
      const rowHeight = (grid.clientHeight - 6 * (weeks.length - 1)) / weeks.length;
      const fit = Math.floor((rowHeight - 38) / 20);

      const events = {};
      S.events.forEach((e) => { (events[e.date] = events[e.date] || []).push(e); });
      const tasks = {};
      S.tasks.forEach((t) => { if (t.due && !t.done) (tasks[t.due] = tasks[t.due] || []).push(t); });

      const month = ui.calMonth.slice(0, 7);
      const html = weeks.flat().map((d) => {
        const entries = [
          ...(events[d] || []).map((e) => ({ text: e.meeting ? `${e.shortTime} ${e.title}` : e.title, kind: "event" })),
          ...(tasks[d] || []).map((t) => ({ text: t.title, kind: "task" })),
        ];
        let inner = "";
        if (entries.length && fit < 1) {
          inner = `<span class="cell-dots">${entries.slice(0, 5).map((x) => `<i class="${x.kind}"></i>`).join("")}</span>`;
        } else if (entries.length) {
          const shown = entries.length > fit ? entries.slice(0, Math.max(0, fit - 1)) : entries;
          inner = shown.map((x) => `<span class="cell-chip ${x.kind}">${esc(x.text)}</span>`).join("")
            + (entries.length > shown.length ? `<span class="cell-more">+${entries.length - shown.length} more</span>` : "");
        }
        const cls = ["cell", d.slice(0, 7) !== month ? "out" : "", d === S.today ? "today" : "", d === ui.calDay ? "sel" : ""].join(" ");
        const label = `${Dt.fmt(d, { weekday: "long", day: "numeric", month: "long" })}${entries.length ? `, ${plural(entries.length, "item")}` : ""}`;
        return `<button class="${cls}" data-act="pick-cal" data-date="${d}" aria-label="${esc(label)}" aria-pressed="${d === ui.calDay}"><span class="cell-n">${Number(d.slice(8))}</span>${inner}</button>`;
      }).join("");
      setHTML(grid, html);
      if (dir && motion()) {
        grid.animate([{ opacity: 0, transform: `translateX(${dir * 28}px)` }, { opacity: 1, transform: "none" }],
                     { duration: 420, easing: EASE_OUT });
      }
    },
    drawDay(animate = true) {
      const d = ui.calDay;
      $("#dayTitle").textContent = Dt.fmt(d, { weekday: "long", day: "numeric", month: "long" });
      const rel = relDay(d);
      $("#daySub").textContent = rel.charAt(0).toUpperCase() + rel.slice(1) + (d.slice(0, 4) !== S.today.slice(0, 4) ? `, ${d.slice(0, 4)}` : "");
      const events = S.events.filter((e) => e.date === d);
      const due = S.tasks.filter((t) => t.due === d);
      const items = [];
      if (events.length) items.push({ key: "h-events", head: "Meetings and notes" }, ...events.map((e) => ({ key: `e${e.id}`, event: e })));
      if (due.length) items.push({ key: "h-tasks", head: "Tasks due" }, ...due.map((t) => ({ key: `t${t.id}`, task: t })));
      reconcile($("#dayList"), items, (x) => x.key, (x) => {
        if (x.head) return `<p class="section-label">${esc(x.head)}</p>`;
        if (x.task) return taskRow(x.task, { pill: false });
        const e = x.event;
        return `<div class="row event-row${e.meeting ? "" : " note"}">
          <div class="row-main" style="cursor:default">
            <div class="row-time">${esc(e.displayTime)}</div>
            <div class="row-title">${esc(e.title)}</div>
            ${e.note ? `<div class="row-note">${esc(e.note)}</div>` : ""}
          </div>
          <button class="icon-btn danger" data-act="delete-event" data-id="${e.id}" aria-label="Remove “${esc(e.title)}”">${icon("x")}</button>
        </div>`;
      }, { animate, empty: emptyHtml("calendar", "Nothing on this day", "Add a meeting with a time, like “Lunch at noon”, or a note without one.") });
    },
    pick(day) {
      const before = ui.calMonth;
      ui.calDay = day;
      ui.calMonth = Dt.month(day);
      this.drawGrid(before === ui.calMonth ? 0 : (day > before ? 1 : -1));
      this.drawDay(true);
      if (motion()) $("#dayTitle").animate([{ opacity: 0, transform: "translateY(5px)" }, { opacity: 1, transform: "none" }], { duration: 300, easing: EASE_OUT });
    },
    shift(step) {
      ui.calMonth = Dt.addMonths(ui.calMonth, step);
      this.drawGrid(step);
    },
    focus() { $("#eventInput")?.focus(); },
  };

  async function addEvent() {
    const input = $("#eventInput");
    const text = input.value.trim();
    if (!text) { toast("Type a meeting or a note first.", "danger"); input.focus(); return; }
    const r = await act("add_event", [ui.calDay, text], { done: (e) => `Added “${e.title}” on ${shortDate(e.date)}` });
    if (!r) return;
    input.value = "";
    previewEvent();
    input.focus();
  }

  /* ======================================================================
     Exams
     ====================================================================== */

  function examCard(x) {
    const formats = x.format.split(",").map((s) => s.trim()).filter(Boolean);
    const fact = (glyph, value, missing) =>
      `<div class="fact${value ? "" : " empty-fact"}">${icon(glyph)}<span>${esc(value || missing)}</span></div>`;
    return `<article class="card ecard">
      <div class="card-top">
        <div class="card-head"><h3 class="ecard-name">${esc(x.name)}</h3>${x.subject ? `<p class="ecard-subject">${esc(x.subject)}</p>` : ""}</div>
        ${examPill(x)}
      </div>
      <div class="facts">${fact("clock", x.time, "No time set")}${fact("pin", x.location, "No place set")}</div>
      ${formats.length ? `<div class="chips">${formats.map((f) => `<span class="pill tone-neutral">${esc(f)}</span>`).join("")}</div>` : ""}
      <footer class="card-foot"><span class="spacer"></span>
        <button class="btn btn-quiet btn-sm" data-act="edit-exam" data-id="${x.id}">${icon("edit")}Edit</button>
        <button class="icon-btn danger" data-act="delete-exam" data-id="${x.id}" aria-label="Delete “${esc(x.name)}”">${icon("trash")}</button>
      </footer>
    </article>`;
  }

  const examsPage = {
    mount(el) {
      el.innerHTML = `<section class="glass panel board">
        <header class="panel-head">
          <h2>Exams<span class="count" id="examCount"></span></h2>
          <div class="head-tools">
            <button class="btn btn-quiet btn-sm" data-act="export-exams">${icon("download")}Export to text</button>
            <button class="btn btn-primary btn-sm" data-act="add-exam">${icon("plus")}Add exam</button>
          </div>
        </header>
        <div class="scroll"><div class="card-grid flip-list" id="examGrid"></div></div>
      </section>`;
      this.update({ initial: true });
    },
    update({ initial = false } = {}) {
      $("#examCount").textContent = S.exams.length || "";
      reconcile($("#examGrid"), S.exams, (x) => x.id, examCard, {
        animate: !initial,
        empty: emptyHtml("exam", "No exams yet", "Add one with its subject, date, place and format."),
      });
    },
  };

  function examForm(exam) {
    const f = exam || { name: "", subject: "", location: "", time: "", format: "" };
    const m = openModal({
      html: `<h2 class="modal-title" id="m-title">${exam ? "Edit exam" : "Add exam"}</h2>
        <label class="label" for="fx-name">Name</label>
        <input class="field" id="fx-name" maxlength="300" value="${esc(f.name)}" placeholder="Final exam" autofocus data-select>
        <label class="label" for="fx-subject">Subject</label>
        <input class="field" id="fx-subject" maxlength="300" value="${esc(f.subject)}" placeholder="CECL">
        <label class="label" for="fx-time">Date and time</label>
        <div class="field-row">
          <input class="field" id="fx-time" maxlength="300" value="${esc(f.time)}" placeholder="28 July 2026, 9:00 AM">
          <button type="button" class="btn btn-quiet" id="fx-pick" style="height:40px">${icon("calendar")}Pick</button>
        </div>
        <label class="label" for="fx-location">Location</label>
        <input class="field" id="fx-location" maxlength="300" value="${esc(f.location)}" placeholder="Hall A">
        <label class="label" for="fx-format">Format</label>
        <input class="field" id="fx-format" maxlength="300" value="${esc(f.format)}" placeholder="Written, closed book">
        <div class="chips" id="fx-chips" style="margin-top:9px">${S.examFormats.map((x) => `<button type="button" class="chip" data-format="${esc(x)}" aria-pressed="false">${esc(x)}</button>`).join("")}</div>
        <div class="modal-actions">
          <button type="button" class="btn btn-quiet" data-close>Cancel</button>
          <button type="submit" class="btn btn-primary">${exam ? "Save changes" : "Add exam"}</button>
        </div>`,
      onSubmit: async (ctl) => {
        const fields = {
          name: $("#fx-name").value, subject: $("#fx-subject").value, location: $("#fx-location").value,
          time: $("#fx-time").value, format: $("#fx-format").value,
        };
        if (!fields.name.trim()) { toast("An exam needs a name.", "danger"); $("#fx-name").focus(); return; }
        const r = exam
          ? await act("update_exam", [exam.id, fields], { done: (x) => `Saved “${x.name}”` })
          : await act("add_exam", [fields], { done: (x) => `Added “${x.name}”` });
        if (r) ctl.close();
      },
    });
    const format = $("#fx-format", m.box);
    const parts = () => format.value.split(",").map((s) => s.trim()).filter(Boolean);
    const paint = () => {
      const chosen = parts().map((p) => p.toLowerCase());
      $$("[data-format]", m.box).forEach((c) => c.setAttribute("aria-pressed", String(chosen.includes(c.dataset.format.toLowerCase()))));
    };
    paint();
    format.addEventListener("input", paint);
    $("#fx-chips", m.box).addEventListener("click", (e) => {
      const chip = e.target.closest("[data-format]");
      if (!chip) return;
      const value = chip.dataset.format;
      const list = parts();
      const at = list.findIndex((p) => p.toLowerCase() === value.toLowerCase());
      if (at >= 0) list.splice(at, 1); else list.push(value);
      format.value = list.join(", ");
      paint();
    });
    $("#fx-pick", m.box).addEventListener("click", (e) => {
      const time = $("#fx-time", m.box);
      datePicker(e.currentTarget, {
        value: examDate(time.value), withTime: true, time: examTime(time.value),
        onPick: (day, tm) => {
          time.value = `${Dt.fmt(day, { day: "2-digit", month: "long", year: "numeric" })}, ${tm.h}:${pad(tm.m)} ${tm.ap}`;
          time.focus();
        },
      });
    });
  }

  /* ======================================================================
     Notes
     ====================================================================== */

  function noteCard(n) {
    return `<article class="card ncard" data-act="edit-note" data-id="${n.id}" tabindex="0" aria-label="Edit note “${esc(n.title)}”">
      <div class="card-top">
        <div class="card-head"><h3 class="ncard-title">${esc(n.title)}</h3></div>
        <span class="pill tone-accent">${esc(shortDate(n.date))}</span>
      </div>
      <p class="ncard-body${n.body ? "" : " blank"}">${esc(n.body || "No details yet.")}</p>
      <footer class="card-foot"><span>${esc(relDay(n.date).replace(/^./, (c) => c.toUpperCase()))}</span><span class="spacer"></span>
        <button class="icon-btn danger" data-act="delete-note" data-id="${n.id}" aria-label="Delete “${esc(n.title)}”">${icon("trash")}</button>
      </footer>
    </article>`;
  }

  const notesPage = {
    mount(el) {
      el.innerHTML = `<section class="glass panel board">
        <header class="panel-head">
          <h2>Notes<span class="count" id="noteCount"></span></h2>
          <div class="head-tools"><button class="btn btn-primary btn-sm" data-act="add-note">${icon("plus")}Add note</button></div>
        </header>
        <div class="scroll"><div class="card-grid flip-list" id="noteGrid"></div></div>
      </section>`;
      this.update({ initial: true });
    },
    update({ initial = false } = {}) {
      $("#noteCount").textContent = S.notes.length || "";
      reconcile($("#noteGrid"), S.notes, (n) => n.id, noteCard, {
        animate: !initial,
        empty: emptyHtml("note", "No notes yet", "Jot something down. Each note gets a title and a date."),
      });
    },
  };

  function noteForm(note) {
    let day = note ? note.date : S.today;
    const m = openModal({
      html: `<h2 class="modal-title" id="m-title">${note ? "Edit note" : "Add note"}</h2>
        <label class="label" for="fn-title">Title</label>
        <input class="field" id="fn-title" maxlength="300" value="${esc(note ? note.title : "")}" placeholder="FYP meeting" autofocus>
        <label class="label" for="fn-date">Date</label>
        <button type="button" class="date-btn" id="fn-date">${icon("calendar")}<span></span></button>
        <label class="label" for="fn-body">Note</label>
        <textarea class="field" id="fn-body" maxlength="10000" placeholder="What do you want to remember?">${esc(note ? note.body : "")}</textarea>
        <div class="modal-actions">
          <button type="button" class="btn btn-quiet" data-close>Cancel</button>
          <button type="submit" class="btn btn-primary">${note ? "Save changes" : "Add note"}</button>
        </div>`,
      onSubmit: async (ctl) => {
        const title = $("#fn-title").value;
        if (!title.trim()) { toast("A note needs a title.", "danger"); $("#fn-title").focus(); return; }
        const body = $("#fn-body").value;
        const r = note
          ? await act("update_note", [note.id, title, day, body], { done: (n) => `Saved “${n.title}”` })
          : await act("add_note", [title, day, body], { done: (n) => `Added “${n.title}”` });
        if (r) ctl.close();
      },
    });
    const dateBtn = $("#fn-date", m.box);
    const paint = () => { $("span", dateBtn).textContent = Dt.fmt(day, { weekday: "long", day: "numeric", month: "long", year: "numeric" }); };
    paint();
    dateBtn.addEventListener("click", () => datePicker(dateBtn, { value: day, onPick: (d) => { if (d) { day = d; paint(); } } }));
    $("#fn-body", m.box).addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); m.box.requestSubmit(); }
    });
  }

  /* ======================================================================
     Resources
     ====================================================================== */

  function extOf(name) {
    const dot = name.lastIndexOf(".");
    return dot > 0 && dot < name.length - 1 ? name.slice(dot + 1, dot + 5).toUpperCase() : "FILE";
  }

  const resourcesPage = {
    mount(el) {
      el.innerHTML = `<div class="res">
        <section class="glass panel">
          <header class="panel-head"><h2>Folders</h2></header>
          <form class="field-row folder-form" id="folderForm" autocomplete="off">
            <input class="field" id="folderInput" maxlength="120" placeholder="New folder name" aria-label="New folder name">
            <button class="btn btn-quiet" type="submit" style="height:40px;padding:0 12px" aria-label="Create folder">${icon("plus")}</button>
          </form>
          <div class="scroll"><div class="flip-list" id="folderList"></div></div>
        </section>
        <section class="glass panel">
          <header class="panel-head">
            <h2><span id="matTitle"></span><span class="count" id="matCount"></span></h2>
            <div class="head-tools"><button class="btn btn-primary btn-sm" data-act="add-mat">${icon("plus")}Add material</button></div>
          </header>
          <div class="chips" id="catChips" style="margin-bottom:12px"></div>
          <div class="scroll"><div class="flip-list" id="matList"></div></div>
        </section>
      </div>`;
      $("#folderForm").addEventListener("submit", (e) => { e.preventDefault(); addFolder(); });
      this.update({ initial: true });
    },
    update({ initial = false } = {}) {
      if (ui.folder !== null && !S.folders.some((f) => f.name === ui.folder)) ui.folder = null;
      const rows = [{ name: null, count: S.materials.length }, ...S.folders];
      reconcile($("#folderList"), rows, (f) => (f.name === null ? "__all" : `f:${f.name}`), (f) => `
        <div class="folder" role="button" tabindex="0" data-act="pick-folder" data-folder="${f.name === null ? "__all" : esc(f.name)}" aria-current="${f.name === ui.folder}">
          ${icon(f.name === null ? "layers" : "folder")}
          <span class="folder-name">${f.name === null ? "All materials" : esc(f.name)}</span>
          <span class="folder-n">${f.count}</span>
          ${f.name === null ? "" : `<button class="icon-btn danger" data-act="delete-folder" data-folder="${esc(f.name)}" aria-label="Delete folder “${esc(f.name)}”">${icon("x")}</button>`}
        </div>`, { animate: !initial });

      const scope = ui.folder === null ? S.materials : S.materials.filter((m) => m.folder === ui.folder);
      const cats = [...new Set(scope.map((m) => m.category).filter(Boolean))];
      if (ui.category && !cats.includes(ui.category)) ui.category = null;
      setHTML($("#catChips"), cats.length
        ? [["", "All"], ...cats.map((c) => [c, c])].map(([v, label]) =>
            `<button class="chip" data-act="cat" data-cat="${esc(v)}" aria-pressed="${(ui.category || "") === v}">${esc(label)}</button>`).join("")
        : "");
      $("#catChips").hidden = !cats.length;

      const shown = ui.category ? scope.filter((m) => m.category === ui.category) : scope;
      $("#matTitle").textContent = ui.folder === null ? "All materials" : ui.folder;
      $("#matCount").textContent = shown.length || "";
      reconcile($("#matList"), shown, (m) => m.id, (m) => `
        <div class="row mat">
          <span class="ext">${esc(extOf(m.originalName || m.name))}</span>
          <div class="row-main">
            <div class="row-title">${esc(m.name)}</div>
            <div class="mat-meta">
              ${m.category ? `<span class="pill tone-accent">${esc(m.category)}</span>` : ""}
              ${ui.folder === null && m.folder ? `<span>In ${esc(m.folder)}</span>` : ""}
              ${m.originalName && m.originalName !== m.name ? `<span>${esc(m.originalName)}</span>` : ""}
              <span>Added ${esc(shortDate(m.created))}</span>
              ${m.missing ? `<span class="pill tone-danger">File missing</span>` : ""}
            </div>
            ${m.note ? `<div class="row-note">${esc(m.note)}</div>` : ""}
          </div>
          <div class="mat-actions">
            <button class="btn btn-quiet btn-sm" data-act="open-mat" data-id="${m.id}"${m.missing ? " disabled" : ""}>${icon("open")}Open</button>
            <button class="icon-btn danger" data-act="delete-mat" data-id="${m.id}" aria-label="Delete “${esc(m.name)}”">${icon("trash")}</button>
          </div>
        </div>`, {
        animate: !initial,
        empty: !S.materials.length
          ? emptyHtml("file", "No materials yet", "Add a file to copy it into the hub, file it in a folder and label it.")
          : scope.length
            ? emptyHtml("search", "Nothing in this category", "Pick another label above.")
            : emptyHtml("folder", "This folder is empty", "Add a material and choose this folder for it."),
      });
    },
    focus() {},
  };

  async function addFolder() {
    const input = $("#folderInput");
    const name = input.value.trim();
    if (!name) { toast("Type a folder name first.", "danger"); input.focus(); return; }
    const r = await act("add_folder", [name], { done: (n) => `Created folder “${n}”` });
    if (!r) return;
    input.value = "";
    ui.folder = r.data;
    ui.category = null;
    render();
  }

  async function addMaterial() {
    const r = await act("pick_material", [], { key: "pick" });
    if (!r || !r.data) return;
    const pick = r.data;
    let category = S.categories[0] || "";
    const m = openModal({
      html: `<h2 class="modal-title" id="m-title">Add material</h2>
        <p class="modal-sub">${esc(pick.fileName)}</p>
        <label class="label" for="fm-name">Name</label>
        <input class="field" id="fm-name" maxlength="300" value="${esc(pick.stem)}" autofocus data-select>
        <label class="label" for="fm-folder">Folder</label>
        <input class="field" id="fm-folder" maxlength="120" list="fm-folders" value="${esc(ui.folder || "")}" placeholder="CECL">
        <datalist id="fm-folders">${S.folders.map((f) => `<option value="${esc(f.name)}">`).join("")}</datalist>
        <p class="help">Type a new name to make a new folder.</p>
        <label class="label">Label</label>
        <div class="chips" id="fm-cats">${S.categories.map((c) => `<button type="button" class="chip" data-cat="${esc(c)}">${esc(c)}</button>`).join("")}</div>
        <input class="field" id="fm-custom" maxlength="60" placeholder="Or type your own label" style="margin-top:9px">
        <label class="label" for="fm-note">Note</label>
        <input class="field" id="fm-note" maxlength="2000" placeholder="Optional">
        <div class="modal-actions">
          <button type="button" class="btn btn-quiet" data-close>Cancel</button>
          <button type="submit" class="btn btn-primary">Add material</button>
        </div>`,
      onSubmit: async (ctl) => {
        const custom = $("#fm-custom").value.trim();
        const res = await act("add_material",
          [pick.token, $("#fm-name").value, $("#fm-folder").value, custom || category, $("#fm-note").value],
          { done: (x) => `Added “${x.name}”` });
        if (!res) return;
        ui.folder = res.data.folder || null;
        ui.category = null;
        ctl.close();
        render();
      },
    });
    const paint = () => {
      const custom = $("#fm-custom", m.box).value.trim();
      $$("[data-cat]", m.box).forEach((c) => c.setAttribute("aria-pressed", String(!custom && c.dataset.cat === category)));
    };
    paint();
    $("#fm-cats", m.box).addEventListener("click", (e) => {
      const chip = e.target.closest("[data-cat]");
      if (!chip) return;
      category = chip.dataset.cat;
      $("#fm-custom", m.box).value = "";
      paint();
    });
    $("#fm-custom", m.box).addEventListener("input", paint);
  }

  /* ======================================================================
     the night sky: about 400 stars drawn once, and the odd shooting star
     ====================================================================== */

  // A fixed seed, so the stars sit in the same places every time you open the app.
  function seeded(seed) {
    return () => {
      seed = (seed + 0x6D2B79F5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  const STAR_FIELD = (() => {
    const rand = seeded(20261127);
    const stars = [];
    for (let i = 0; i < 390; i++) {
      const size = rand();
      stars.push({
        x: rand(),
        y: Math.pow(rand(), 1.35),            // more of them higher up
        r: size > 0.95 ? 1.1 + rand() * 0.4 : size > 0.75 ? 0.75 + rand() * 0.35 : 0.35 + rand() * 0.4,
        a: 0.35 + rand() * 0.65,
        tint: rand(),
      });
    }
    for (let i = 0; i < 10; i++) {           // a few bright ones with a glow
      stars.push({ x: rand(), y: Math.pow(rand(), 1.2) * 0.7, r: 1.4 + rand() * 0.7, a: 1, tint: rand(), bright: true });
    }
    return stars;
  })();

  function drawStars() {
    const canvas = $("#stars");
    if (!canvas) return;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    for (const s of STAR_FIELD) {
      // Thin out towards the horizon, gone by the bottom tenth.
      const alpha = s.a * clamp(1 - (s.y - 0.5) / 0.4, 0, 1);
      if (alpha < 0.03) continue;
      const x = s.x * w;
      const y = s.y * h;
      const rgb = s.tint < 0.2 ? "255, 236, 214" : s.tint > 0.8 ? "212, 225, 255" : "255, 255, 255";
      if (s.bright) {
        const glow = ctx.createRadialGradient(x, y, 0, x, y, s.r * 7);
        glow.addColorStop(0, `rgba(${rgb}, ${0.35 * alpha})`);
        glow.addColorStop(1, `rgba(${rgb}, 0)`);
        ctx.fillStyle = glow;
        ctx.fillRect(x - s.r * 7, y - s.r * 7, s.r * 14, s.r * 14);
        ctx.strokeStyle = `rgba(${rgb}, ${0.55 * alpha})`;
        ctx.lineWidth = 0.7;
        ctx.beginPath();
        ctx.moveTo(x - s.r * 4.5, y); ctx.lineTo(x + s.r * 4.5, y);
        ctx.moveTo(x, y - s.r * 4.5); ctx.lineTo(x, y + s.r * 4.5);
        ctx.stroke();
      }
      ctx.fillStyle = `rgba(${rgb}, ${alpha})`;
      ctx.beginPath();
      ctx.arc(x, y, s.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  /* Every 20–40 seconds a shooting star crosses the upper sky — only at night,
     only while the window is in front, and never when Windows is set to
     reduce animations. It lasts about a second, so it costs next to nothing. */
  function shootingStar() {
    const root = document.documentElement;
    if (!motion() || document.hidden || !document.hasFocus()
        || root.dataset.theme !== "dark" || root.dataset.bg === "custom") return;
    const sky = $(".sky");
    const star = node(`<i class="shooting-star"></i>`);
    sky.append(star);
    const rightward = Math.random() < 0.5;
    const angle = (16 + Math.random() * 20) * Math.PI / 180;   // below the horizontal
    const length = 240 + Math.random() * 200;
    const dx = Math.cos(angle) * length * (rightward ? 1 : -1);
    const dy = Math.sin(angle) * length;
    const x0 = innerWidth * (rightward ? 0.08 + Math.random() * 0.55 : 0.37 + Math.random() * 0.55);
    const y0 = innerHeight * (0.03 + Math.random() * 0.25);
    const turn = Math.atan2(dy, dx);
    const at = (x, y, scale) => `translate(${x - 150}px, ${y - 0.8}px) rotate(${turn}rad) scaleX(${scale})`;
    star.animate([
      { transform: at(x0, y0, 0.2), opacity: 0 },
      { transform: at(x0 + dx * 0.25, y0 + dy * 0.25, 1), opacity: 1, offset: 0.25 },
      { transform: at(x0 + dx * 0.75, y0 + dy * 0.75, 1), opacity: 0.9, offset: 0.75 },
      { transform: at(x0 + dx, y0 + dy, 0.6), opacity: 0 },
    ], { duration: 900 + Math.random() * 400, easing: "cubic-bezier(.3,.1,.6,1)" }).onfinish = () => star.remove();
  }

  function scheduleShootingStars() {
    setTimeout(() => { shootingStar(); scheduleShootingStars(); }, 20000 + Math.random() * 20000);
  }

  /* ======================================================================
     backgrounds: ten built-in skies (each with a day and a night version)
     and your own picture
     ====================================================================== */

  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const hexRgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const rgbHex = (rgb) => `#${rgb.map((v) => Math.round(clamp(v, 0, 255)).toString(16).padStart(2, "0")).join("")}`;
  const mixHex = (a, b, t) => { const x = hexRgb(a); const y = hexRgb(b); return rgbHex(x.map((v, i) => v + (y[i] - v) * t)); };
  const luminance = (hex) => {
    const [r, g, b] = hexRgb(hex).map((v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };

  /* How strongly to veil your picture so text stays readable over it: a dark
     photo gets more white by day, a bright one more navy at night. */
  function photoVeil() {
    const luma = S.settings.photo ? S.settings.photo.luma : 0.5;
    return { light: clamp(0.1 + (0.7 - luma) * 0.5, 0.08, 0.42),
             dark: clamp(0.42 + (luma - 0.3) * 0.65, 0.3, 0.74) };
  }

  function paintVeil() {
    const v = photoVeil();
    document.documentElement.style.setProperty("--veil-light", v.light.toFixed(3));
    document.documentElement.style.setProperty("--veil-dark", v.dark.toFixed(3));
  }

  function setPhoto(url) {
    // `url` is a data: URL made by Python from base64 — nothing to escape.
    $("#photoStyle").textContent = url ? `:root{--bg-photo:url("${url}")}` : "";
  }

  /* PAME's own title bar (see frame.py). Python reports whether it is in
     use, whether the window is maximized, and whether WebView2 moves the
     window natively; if not, the strip asks Python to start the move. */
  let nativeDrag = true;

  function setFrame(state) {
    if (!state) return;
    const root = document.documentElement;
    root.dataset.frame = state.custom ? "custom" : "native";
    root.classList.toggle("maximized", !!state.maximized);
    nativeDrag = state.nativeDrag !== false;
    const label = state.maximized ? "Restore" : "Maximize";
    const max = $("#winMax");
    max.setAttribute("aria-label", label);
    max.title = label;
  }
  window.__pameFrame = setFrame;

  function initWindowBar() {
    const bar = $("#winbar");
    bar.addEventListener("click", (e) => {
      const button = e.target.closest("[data-win]");
      if (button) bridge.call("window_control", button.dataset.win).catch(() => {});
    });
    bar.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      const grip = e.target.closest(".grip");
      if (grip) {
        e.preventDefault();
        bridge.call("begin_resize", grip.dataset.edge).catch(() => {});
      } else if (!nativeDrag && !e.target.closest(".winbar-buttons")) {
        e.preventDefault();
        bridge.call("begin_drag").catch(() => {});
      }
    });
    bar.addEventListener("dblclick", (e) => {
      if (!nativeDrag && !e.target.closest(".winbar-buttons, .grip")) {
        bridge.call("window_control", "toggle").catch(() => {});
      }
    });
    window.addEventListener("blur", () => document.documentElement.classList.add("window-inactive"));
    window.addEventListener("focus", () => document.documentElement.classList.remove("window-inactive"));
    bridge.call("window_state").then(setFrame).catch(() => {});
  }

  /* The window border (and the Windows title bar, when PAME's own isn't in
     use) takes the colour at the very top of the sky. */
  function syncWindowChrome() {
    const root = document.documentElement;
    const dark = root.dataset.theme === "dark";
    let caption = getComputedStyle(root).getPropertyValue("--sky-1").trim();
    if (root.dataset.bg === "custom" && S.settings.photo) {
      const v = photoVeil();
      caption = mixHex(S.settings.photo.top, dark ? "#05091c" : "#f4f7ff", dark ? v.dark : v.light);
    }
    if (!/^#[0-9a-f]{6}$/i.test(caption)) return;
    const darkBar = luminance(caption) < 0.2;
    bridge.call("style_window", caption.toLowerCase(), darkBar ? "#eef1ff" : "#14213d", darkBar).catch(() => {});
  }

  /* Swap the sky with a soft cross-fade. `change` does the actual swap. */
  function transitionSky(change) {
    if (document.startViewTransition && motion()) {
      const t = document.startViewTransition(change);
      t.ready.then(() => document.documentElement.animate(
        { opacity: [0, 1] }, { duration: 600, easing: EASE_IO, pseudoElement: "::view-transition-new(root)" })).catch(() => {});
      t.finished.then(syncWindowChrome, syncWindowChrome);
    } else {
      change();
      syncWindowChrome();
    }
  }

  // The swap itself lands a frame later (inside the cross-fade), so remember
  // what was asked for straight away; quick clicks then never read a stale one.
  let wantedBg = null;

  function showBackground(id) {
    wantedBg = id;
    transitionSky(() => {
      document.documentElement.dataset.bg = id;
      S.settings.background = id;
      paintPicker();
    });
  }

  async function pickBackground(id) {
    if (id === "custom" && !S.settings.photo) { choosePhoto(); return; }
    const before = wantedBg || document.documentElement.dataset.bg;
    if (id === before) return;
    showBackground(id);
    const r = await act("set_background", [id], { key: `bg:${id}` });
    if (!r && wantedBg === id) showBackground(before);
  }

  async function choosePhoto() {
    const r = await act("choose_background_image", [], {
      key: "bg-photo", done: (d) => (d ? "Your picture is now the background" : null),
    });
    if (!r || !r.data) return;
    wantedBg = "custom";
    transitionSky(() => {
      S.settings.photo = r.data.photo;
      S.settings.background = "custom";
      setPhoto(r.data.url);
      paintVeil();
      document.documentElement.dataset.bg = "custom";
      paintPicker();
    });
  }

  async function removePhoto() {
    if (picker) picker.close();
    const ok = await confirmBox({
      title: "Remove your picture?",
      text: "PAME's copy of it is deleted. The original file on your computer isn't touched.",
      yes: "Remove",
    });
    if (!ok) return;
    const r = await act("remove_background_image", [], { key: "bg-remove", tone: "info", done: "Picture removed" });
    if (!r) return;
    wantedBg = r.data;
    transitionSky(() => {
      S.settings.photo = null;
      S.settings.background = r.data;
      document.documentElement.dataset.bg = r.data;
      setPhoto(null);
    });
  }

  let picker = null;

  function openPicker() {
    if (picker) { picker.close(); return; }
    const button = $("#bgBtn");
    const catcher = node(`<div class="pop-catch"></div>`);
    const tiles = S.backgrounds.map((b) => `
      <button type="button" class="bg-tile" role="radio" data-bg-pick="${esc(b.id)}" aria-checked="false">
        <span class="bg-prev"><span class="bg-half" data-theme="light" data-bg="${esc(b.id)}"></span><span class="bg-half" data-theme="dark" data-bg="${esc(b.id)}"></span></span>
        <span>${esc(b.name)}</span>
      </button>`).join("");
    const pop = node(`<div class="popover glass bg-picker" role="dialog" aria-labelledby="bgp-title">
      <div class="bgp-head">
        <h3 class="dp-title" id="bgp-title">Background</h3>
        <p>Each one has a day and a night version, so it follows the theme switch.</p>
      </div>
      <div class="bgp-grid" role="radiogroup" aria-labelledby="bgp-title">${tiles}
        <button type="button" class="bg-tile" role="radio" data-bg-pick="custom" aria-checked="false">
          <span class="bg-prev"><span class="bg-photo-prev"></span></span><span>Your picture</span>
        </button>
      </div>
      <div class="bgp-foot" id="bgpFoot"></div>
    </div>`);
    $("#layer").append(catcher, pop);
    button.setAttribute("aria-expanded", "true");

    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      picker = null;
      catcher.remove();
      button.setAttribute("aria-expanded", "false");
      const finish = () => { pop.remove(); if (!overlayOpen()) button.focus({ preventScroll: true }); };
      if (!motion()) { finish(); return; }
      pop.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-6px) scale(.97)" }],
                  { duration: 170, easing: EASE_IO, fill: "forwards" }).onfinish = finish;
    };
    picker = { pop, close };
    paintPicker();

    const r = button.getBoundingClientRect();
    pop.style.top = `${r.bottom + 10}px`;
    pop.style.left = `${Math.max(12, Math.min(r.right - pop.offsetWidth, innerWidth - pop.offsetWidth - 12))}px`;
    if (motion()) {
      pop.animate([{ opacity: 0, transform: "translateY(-8px) scale(.96)" }, { opacity: 1, transform: "none" }],
                  { duration: 380, easing: EASE_SPRING });
    }

    catcher.addEventListener("click", close);
    pop.addEventListener("click", (e) => {
      const tile = e.target.closest("[data-bg-pick]");
      if (tile) { pickBackground(tile.dataset.bgPick); return; }
      const what = e.target.closest("[data-bgp]");
      if (what && what.dataset.bgp === "change") choosePhoto();
      if (what && what.dataset.bgp === "remove") removePhoto();
    });
    pop.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); return; }
      if (e.key === "Tab") { trapFocus(e, pop); return; }
      const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 4, ArrowUp: -4 }[e.key];
      const tiles = $$(".bg-tile", pop);
      const at = tiles.indexOf(document.activeElement);
      if (step && at >= 0) {
        e.preventDefault();
        tiles[clamp(at + step, 0, tiles.length - 1)].focus();
      }
    });
    ($('.bg-tile[aria-checked="true"]', pop) || $(".bg-tile", pop)).focus();
  }

  function paintPicker() {
    if (!picker) return;
    const current = document.documentElement.dataset.bg;
    const hasPhoto = !!S.settings.photo;
    $$(".bg-tile", picker.pop).forEach((t) => t.setAttribute("aria-checked", String(t.dataset.bgPick === current)));
    const photoTile = $('[data-bg-pick="custom"]', picker.pop);
    photoTile.classList.toggle("empty", !hasPhoto);
    setHTML($(".bg-photo-prev", photoTile), hasPhoto ? "" : icon("plus"));
    setHTML($("#bgpFoot", picker.pop), hasPhoto
      ? `<span>Your picture</span><span class="spacer"></span>
         <button type="button" class="link-btn" data-bgp="change">Change picture</button>
         <button type="button" class="link-btn danger" data-bgp="remove">Remove</button>`
      : `<span>Use a photo or wallpaper from your computer.</span><span class="spacer"></span>
         <button type="button" class="link-btn" data-bgp="change">Choose a picture</button>`);
  }

  /* ======================================================================
     chrome: navigation, header, theme
     ====================================================================== */

  const PAGES = { home, tasks: tasksPage, calendar, exams: examsPage, notes: notesPage, resources: resourcesPage };
  const ORDER = ["home", "tasks", "calendar", "exams", "notes", "resources"];
  let current = null;

  function greeting() {
    const h = new Date().getHours();
    return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  }

  const HEAD = {
    home() {
      const n = S.settings.name;
      return {
        title: `<button class="name-btn" data-act="edit-name" title="Click to set your name">${esc(greeting())}${n ? `, ${esc(n)}` : ""}</button>`,
        sub: "What would you like to get done?",
      };
    },
    tasks() {
      const c = taskCounts();
      return { title: "Tasks", sub: c.open ? `${plural(c.open, "task")} open${c.late ? `, ${c.late} overdue` : ""}` : "Nothing open right now." };
    },
    calendar() {
      const n = S.events.filter((e) => e.date === S.today).length + S.tasks.filter((t) => t.due === S.today && !t.done).length;
      return { title: "Calendar", sub: n ? `${plural(n, "thing")} planned for today` : "Nothing planned for today." };
    },
    exams() {
      const upcoming = S.exams.map((x) => ({ x, d: examDate(x.time) })).filter((e) => e.d && e.d >= S.today)
        .sort((a, b) => (a.d < b.d ? -1 : 1));
      if (upcoming.length) return { title: "Exams", sub: `Next up: ${upcoming[0].x.name}, ${relDay(upcoming[0].d)}` };
      return { title: "Exams", sub: S.exams.length ? plural(S.exams.length, "exam") + " recorded" : "No exams recorded yet." };
    },
    notes() { return { title: "Notes", sub: S.notes.length ? plural(S.notes.length, "note") : "Nothing written yet." }; },
    resources() { return { title: "Resources", sub: `${plural(S.folders.length, "folder")}, ${plural(S.materials.length, "material")}` }; },
  };

  let editingName = false;

  function renderHeader(animate = false) {
    $("#todayLine").textContent = Dt.fmt(S.today, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    if (editingName) return;
    const head = HEAD[ui.page]();
    const title = $("#pageTitle");
    const sub = $("#pageSub");
    if (title._html !== head.title) { title.innerHTML = head.title; title._html = head.title; }
    sub.textContent = head.sub;
    if (animate && motion()) {
      [title, sub].forEach((el, i) => el.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
                                                  { duration: 420, delay: i * 50, easing: EASE_OUT, fill: "backwards" }));
    }
  }

  function editName() {
    editingName = true;
    const title = $("#pageTitle");
    title._html = null;
    title.innerHTML = `${esc(greeting())}, <input class="name-input" id="nameInput" maxlength="30" placeholder="your name" value="${esc(S.settings.name)}" aria-label="Your name">`;
    const input = $("#nameInput");
    input.focus();
    input.select();
    const finish = async (save) => {
      if (!editingName) return;
      editingName = false;
      if (save && input.value.trim() !== S.settings.name) await act("set_name", [input.value]);
      renderHeader();
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); finish(true); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); }
    });
    input.addEventListener("blur", () => finish(true));
  }

  function renderRail() {
    const c = taskCounts();
    const today = S.events.filter((e) => e.date === S.today).length;
    const counts = { home: "", tasks: c.open || "", calendar: today || "", exams: S.exams.length || "",
                     notes: S.notes.length || "", resources: S.materials.length || "" };
    $$(".nav-item").forEach((b) => { $(".nav-count", b).textContent = counts[b.dataset.page]; });
  }

  function moveNavThumb(instant = false) {
    const active = $(`.nav-item[data-page="${ui.page}"]`);
    const thumb = $(".nav-thumb");
    if (!active || !thumb) return;
    $$(".nav-item").forEach((b) => (b === active ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
    if (instant) thumb.style.transition = "none";
    thumb.style.height = `${active.offsetHeight}px`;
    thumb.style.transform = `translateY(${active.offsetTop}px)`;
    if (instant) { void thumb.offsetWidth; thumb.style.transition = ""; }
  }

  function render() {
    renderRail();
    renderHeader();
    if (current) current.update();
  }

  async function go(page, { first = false } = {}) {
    if (!PAGES[page] || (page === ui.page && current)) return;
    const host = $("#page");
    const leaving = current;
    ui.page = page;
    moveNavThumb(first);
    renderHeader(!first);
    if (leaving && motion()) {
      const out = Promise.all($$(".glass", host).map((p) =>
        p.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-8px) scale(.99)" }],
                  { duration: 140, easing: EASE_IO, fill: "forwards" }).finished.catch(() => {})));
      // A hidden or minimised window pauses animations; never let that stall navigation.
      await Promise.race([out, new Promise((r) => setTimeout(r, 220))]);
    }
    if (ui.page !== page) return;  // a newer switch took over
    if (leaving && leaving.unmount) leaving.unmount();
    current = PAGES[page];
    host.innerHTML = "";
    current.mount(host);
    enterPanels(host, { first });
    requestAnimationFrame(() => {
      $$(".seg", host).forEach((s) => placeThumb(s, true));
      if (!overlayOpen() && current.focus && document.activeElement === document.body) current.focus();
    });
  }

  function toggleTheme() {
    const next = S.settings.theme === "dark" ? "light" : "dark";
    const button = $("#themeToggle");
    const apply = () => {
      document.documentElement.dataset.theme = next;
      S.settings.theme = next;
      button.setAttribute("aria-checked", String(next === "dark"));
    };
    if (document.startViewTransition && motion()) {
      const r = button.getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      const transition = document.startViewTransition(apply);
      transition.ready.then(() => {
        document.documentElement.animate(
          { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
          { duration: 820, easing: "cubic-bezier(.7,0,.25,1)", pseudoElement: "::view-transition-new(root)" });
      }).catch(() => {});
      setTimeout(syncWindowChrome, 380);   // the title bar turns as the sweep reaches it
    } else {
      apply();
      syncWindowChrome();
    }
    bridge.call("set_theme", next).catch((err) => toast(err.message, "danger"));
  }

  async function toggleTask(id) {
    const before = S;
    const t = S.tasks.find((x) => x.id === id);
    if (!t || inflight.has(`toggle${id}`)) return;
    // Tick it straight away; Python's reply then settles the order and counts.
    const optimistic = { ...S, tasks: S.tasks.map((x) => (x.id === id
      ? { ...x, done: !x.done, overdue: x.done ? !!(x.due && x.due < S.today) : false } : x)) };
    S = optimistic;
    render();
    const r = await act("toggle_task", [id], {
      key: `toggle${id}`,
      done: (x) => (x.done ? `Completed “${x.title}”` : `Moved “${x.title}” back to in progress`),
    });
    // On failure, undo the tick — unless Python already sent the true state.
    if (!r && S === optimistic) { S = before; render(); }
  }

  async function deleteTask(id) {
    const t = S.tasks.find((x) => x.id === id);
    if (!t) return;
    const ok = await confirmBox({ title: "Delete this task?", text: `“${t.title}” will be removed for good. There's no undo.` });
    if (!ok) return;
    delete ui.drafts[id];
    act("delete_task", [id], { key: `del${id}`, tone: "info", done: (x) => `Deleted “${x.title}”` });
  }

  function newTask() {
    if (ui.page !== "home") {
      go("home").then(() => home.focus());
    } else {
      home.focus();
      const composer = $(".composer");
      if (composer && motion()) composer.animate([{ transform: "scale(1)" }, { transform: "scale(1.012)" }, { transform: "scale(1)" }],
                                                 { duration: 420, easing: EASE_SPRING });
    }
  }

  function showToday() {
    if (ui.page === "calendar") { calendar.pick(S.today); return; }
    ui.day = S.today;
    if (ui.page === "home") render(); else go("home");
  }

  /* ======================================================================
     one click handler for everything with data-act
     ====================================================================== */

  document.addEventListener("click", (e) => {
    const seg = e.target.closest(".seg [data-seg]");
    if (seg) {
      const which = seg.closest(".seg").id;
      if (which === "homeFilter") ui.homeFilter = seg.dataset.seg;
      if (which === "taskFilter") ui.taskFilter = seg.dataset.seg;
      render();
      return;
    }
    const el = e.target.closest("[data-act]");
    if (!el || el.disabled) return;
    const id = el.dataset.id != null ? Number(el.dataset.id) : null;
    switch (el.dataset.act) {
      case "toggle": toggleTask(id); break;
      case "delete-task": deleteTask(id); break;
      case "save": saveTask(id); break;
      case "discard": discardTask(id); break;
      case "due": {
        const t = S.tasks.find((x) => x.id === id);
        if (t) datePicker(el, {
          value: t.due, clearable: true,
          onPick: (day) => act("set_task_due", [id, day], { key: `due${id}`, done: day ? `Moved to ${shortDate(day)}` : "Date removed" }),
        });
        break;
      }
      case "stat": ui.homeFilter = ui.homeFilter === el.dataset.filter ? "all" : el.dataset.filter; render(); break;
      case "pick-day": ui.day = ui.day === el.dataset.date ? null : el.dataset.date; render(); break;
      case "clear-day": ui.day = null; render(); break;
      case "pick-cal": calendar.pick(el.dataset.date); break;
      case "month": calendar.shift(Number(el.dataset.step)); break;
      case "cal-today": calendar.pick(S.today); break;
      case "delete-event": {
        const ev = S.events.find((x) => x.id === id);
        act("delete_event", [id], { key: `dev${id}`, tone: "info", done: ev ? `Removed “${ev.title}”` : "Removed" });
        break;
      }
      case "add-exam": examForm(null); break;
      case "edit-exam": { const x = S.exams.find((v) => v.id === id); if (x) examForm(x); break; }
      case "delete-exam": {
        const x = S.exams.find((v) => v.id === id);
        if (x) confirmBox({ title: "Delete this exam?", text: `“${x.name}” will be removed for good. There's no undo.` })
          .then((ok) => ok && act("delete_exam", [id], { key: `dex${id}`, tone: "info", done: `Deleted “${x.name}”` }));
        break;
      }
      case "export-exams":
        act("export_exams", [], { done: (d) => (d ? `Exported ${plural(d.count, "exam")} to ${d.file}` : null) });
        break;
      case "add-note": noteForm(null); break;
      case "edit-note": { const n = S.notes.find((v) => v.id === id); if (n) noteForm(n); break; }
      case "delete-note": {
        const n = S.notes.find((v) => v.id === id);
        if (n) confirmBox({ title: "Delete this note?", text: `“${n.title}” will be removed for good. There's no undo.` })
          .then((ok) => ok && act("delete_note", [id], { key: `dno${id}`, tone: "info", done: `Deleted “${n.title}”` }));
        break;
      }
      case "pick-folder": ui.folder = el.dataset.folder === "__all" ? null : el.dataset.folder; ui.category = null; render(); break;
      case "delete-folder": {
        const f = S.folders.find((v) => v.name === el.dataset.folder);
        if (!f) break;
        confirmBox({
          title: "Delete this folder?",
          text: f.count ? `“${f.name}” and its ${plural(f.count, "material")} will be removed for good, files included. There's no undo.`
                        : `The empty folder “${f.name}” will be removed.`,
        }).then((ok) => ok && act("delete_folder", [f.name], { key: "dfo", tone: "info", done: `Deleted folder “${f.name}”` }));
        break;
      }
      case "add-mat": addMaterial(); break;
      case "open-mat": act("open_material", [id], { key: `open${id}` }); break;
      case "delete-mat": {
        const m = S.materials.find((v) => v.id === id);
        if (m) confirmBox({ title: "Delete this material?", text: `“${m.name}” and its file will be removed for good. There's no undo.` })
          .then((ok) => ok && act("delete_material", [id], { key: `dma${id}`, tone: "info", done: `Deleted “${m.name}”` }));
        break;
      }
      case "cat": ui.category = el.dataset.cat || null; render(); break;
      case "edit-name": editName(); break;
      default: break;
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey && !e.altKey && !e.shiftKey) {
      const k = e.key.toLowerCase();
      if (k === "d") { e.preventDefault(); toggleTheme(); return; }
      if (overlayOpen()) return;
      if (k === "n") { e.preventDefault(); newTask(); return; }
      if (k === "f") { e.preventDefault(); if (current && current.search) current.search(); else go("tasks").then(() => tasksPage.search()); return; }
      if (/^[1-6]$/.test(k)) { e.preventDefault(); go(ORDER[Number(k) - 1]); return; }
    }
    if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches(".ncard, .folder")) {
      e.preventDefault();
      e.target.click();
    }
  });

  /* ======================================================================
     start
     ====================================================================== */

  function boot() {
    document.documentElement.dataset.theme = S.settings.theme;
    $("#themeToggle").setAttribute("aria-checked", String(S.settings.theme === "dark"));
    $("#nav").addEventListener("click", (e) => { const b = e.target.closest(".nav-item"); if (b) go(b.dataset.page); });
    $("#themeToggle").addEventListener("click", toggleTheme);
    $("#newTaskBtn").addEventListener("click", newTask);
    $("#todayBtn").addEventListener("click", showToday);
    $("#bgBtn").addEventListener("click", openPicker);

    document.documentElement.dataset.bg = S.settings.background;
    paintVeil();
    drawStars();
    window.addEventListener("resize", debounce(drawStars, 150));
    scheduleShootingStars();
    // A large picture is left out of the page itself; fetch it if so.
    if (S.settings.photo && !$("#photoStyle").textContent.includes("--bg-photo")) {
      bridge.call("get_background_image").then((url) => {
        if (!url) return;
        setPhoto(url);
        const layer = $(".sky-photo");
        if (motion() && layer) layer.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 500, easing: EASE_OUT });
      }).catch(() => {});
    }
    bridge.ready.then(syncWindowChrome);
    initWindowBar();

    // A file dropped on the window must never navigate away from the app.
    ["dragover", "drop"].forEach((type) => window.addEventListener(type, (e) => e.preventDefault()));

    renderRail();
    go("home", { first: true });

    // The intro. Normally it plays straight away. While PAME's loading card
    // covers the window (window.__PAME_HOLD__), the page gets ready out of
    // sight, tells Python, and plays the intro as the card fades.
    const held = !!window.__PAME_HOLD__;
    let revealed = false;
    const reveal = () => {
      if (revealed) return;
      revealed = true;
      document.body.classList.remove("booting");
      if (!motion()) return;
      $(".rail").animate([{ opacity: 0, transform: "translateX(-18px)" }, { opacity: 1, transform: "none" }],
                         { duration: 700, easing: EASE_OUT, fill: "backwards" });
      $(".topbar").animate([{ opacity: 0, transform: "translateY(-10px)" }, { opacity: 1, transform: "none" }],
                           { duration: 700, delay: 80, easing: EASE_OUT, fill: "backwards" });
      $(".sky").animate([{ opacity: 0.4 }, { opacity: 1 }], { duration: 1200, easing: EASE_OUT });
      if (held) enterPanels($("#page"), { first: true });   // their first entrance played unseen
    };
    if (held) {
      window.__pameReveal = reveal;
      document.fonts.ready.then(() => bridge.call("page_ready")).catch(reveal);
      setTimeout(reveal, 20000);   // never stay hidden
    } else {
      reveal();
    }

    document.fonts.ready.then(() => { moveNavThumb(true); $$(".seg").forEach((s) => placeThumb(s, true)); });
    window.addEventListener("resize", debounce(() => { moveNavThumb(true); $$(".seg").forEach((s) => placeThumb(s, true)); }, 80));

    // Pick up edits made outside the window (the command line, a text editor).
    let lastSync = 0;
    const sync = () => {
      if (Date.now() - lastSync < 1500) return;
      lastSync = Date.now();
      bridge.call("sync").catch((err) => toast(err.message, "danger"));
    };
    window.addEventListener("focus", sync);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });

    // Roll "today" over at midnight, and keep the greeting honest.
    const atMidnight = () => {
      const now = new Date();
      const next = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 0, 0, 5);
      setTimeout(() => { bridge.call("get_state").catch(() => {}); atMidnight(); }, next - now);
    };
    atMidnight();
    setInterval(() => renderHeader(), 5 * 60 * 1000);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
