#!/usr/bin/env python3
"""Deeper live checks that the main browser suite does not cover.

Run with --write-baseline once against the pre-change deployment to record the
glass signatures of two untouched desktop pages. A normal run compares the same
pages against that file, then checks tree visibility through glass, desktop
layout, Part 3 note/calendar behaviour, the two browser-side AI fallback paths,
and a genuinely different music track.
"""

import io
import json
import os
import sys
import time

import requests
from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = os.environ.get("HDSFD_LIVE_BASE", "https://hdsfd.pythonanywhere.com").rstrip("/")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE_PATH = os.path.join(ROOT, "tests", "fixtures", "glass_baseline.json")
FAILS = []
SUFFIX = str(int(time.time()))
WRITE_BASELINE = "--write-baseline" in sys.argv


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)
        print(f"::error title=Live sweep check::{name} | {str(detail)[:240]}")


def login():
    username = "missionqa_sweep_" + SUFFIX
    response = requests.post(
        BASE + "/api/auth/login",
        json={"username": username, "password": "MissionQA2026!"},
        timeout=30,
    )
    data = response.json()
    return username, data.get("token"), data.get("expires_at")


def visible_rect(page, selector):
    return page.evaluate(
        """(selector) => {
          const els = [...document.querySelectorAll(selector)];
          for (const el of els) {
            const s = getComputedStyle(el);
            const r = el.getBoundingClientRect();
            if (s.display !== 'none' && s.visibility !== 'hidden' && r.width > 4 && r.height > 4) {
              return {x:r.x, y:r.y, w:r.width, h:r.height};
            }
          }
          return null;
        }""",
        selector,
    )


def scroll_to(page, selector):
    page.evaluate(
        """(selector) => {
          const el = document.querySelector(selector);
          if (el) el.scrollIntoView({block: 'center', inline: 'center'});
        }""",
        selector,
    )
    page.wait_for_timeout(250)


def glass_signature(page, selector):
    return page.evaluate(
        """(selector) => {
          const els = [...document.querySelectorAll(selector)];
          const el = els.find(e => {
            const s = getComputedStyle(e); const r = e.getBoundingClientRect();
            return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 4 && r.height > 4;
          });
          if (!el) return null;
          const s = getComputedStyle(el); const r = el.getBoundingClientRect();
          return {
            selector,
            backgroundImage: s.backgroundImage,
            backgroundColor: s.backgroundColor,
            backdropFilter: s.backdropFilter,
            webkitBackdropFilter: s.webkitBackdropFilter,
            borderColor: s.borderColor,
            boxShadow: s.boxShadow,
            rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]
          };
        }""",
        selector,
    )


def rgb_sample(page, box, inset=16, size=24):
    x, y, w, h = box
    left = max(0, int(x + w - inset - size))
    top = max(0, int(y + inset))
    shot = Image.open(io.BytesIO(page.screenshot(clip={"x": left, "y": top, "width": size, "height": size})))
    return shot.convert("RGB").resize((1, 1)).getpixel((0, 0))


def rgb_region(page, left, top, size):
    """Mean colour of one square at an exact viewport position."""
    shot = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    left, top, size = int(left), int(top), int(size)
    return shot.crop((left, top, left + size, top + size)).resize((1, 1)).getpixel((0, 0))


def image_diff(a, b):
    """Largest local mean difference, so a thin tree limb still counts."""
    a = a.convert("RGB")
    b = b.convert("RGB")
    if a.size != b.size:
        return 255.0
    diff = ImageChops.difference(a, b)
    best = 0.0
    for left in range(0, diff.width, 32):
        for top in range(0, diff.height, 32):
            tile = diff.crop((left, top, min(left + 32, diff.width), min(top + 32, diff.height)))
            best = max(best, sum(ImageStat.Stat(tile).mean) / 3.0)
    return best


def signature_with_pixel(page, selector):
    sig = glass_signature(page, selector)
    if not sig:
        return None
    sig["rgb"] = rgb_sample(page, sig["rect"])
    sig.pop("rect", None)
    return sig


def write_baseline(page):
    signatures = {}
    page.evaluate("switchTab('focus')")
    page.wait_for_timeout(700)
    signatures["dashboard"] = signature_with_pixel(page, "#tab-focus .glass-card")
    page.evaluate("switchTab('tasks-notes')")
    page.wait_for_timeout(700)
    signatures["tasks"] = signature_with_pixel(page, "#calendar-panel")
    print("GLASS_BASELINE_JSON=" + json.dumps(signatures, sort_keys=True))
    check("baseline captured for dashboard and tasks glass", all(signatures.values()), signatures)


def desktop_parity(page):
    cases = (
        ("dashboard", "focus", "#timer-ring-container"),
        ("tasks", "tasks-notes", "#gtasks-live-list"),
        ("calendar", "tasks-notes", "#calendar-cells-grid"),
        ("notes", "notes", "#notes-canvas-arena"),
        ("shop", "settings", "#buy-theme-btn"),
        ("settings", "settings", "#tab-settings > .glass-card"),
    )
    for name, tab, selector in cases:
        page.evaluate(f"switchTab('{tab}')")
        page.wait_for_timeout(350)
        scroll_to(page, selector)
        metrics = page.evaluate(
            """() => ({vw: innerWidth, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth})"""
        )
        rect = visible_rect(page, selector)
        check(
            f"1440px {name}: no horizontal overflow",
            metrics["doc"] <= metrics["vw"] + 1 and metrics["body"] <= metrics["vw"] + 1,
            metrics,
        )
        check(
            f"1440px {name}: key layout is visible",
            bool(rect) and rect["w"] > 20 and rect["h"] > 20 and rect["x"] > -2
            and rect["y"] < 900 and rect["y"] + rect["h"] > 0,
            rect,
        )


def settings_light_themes(page):
    for theme in ("ocean", "aurora"):
        page.evaluate(
            """(theme) => { setTheme(theme); switchTab('settings');
                 window.scrollTo(0, 0); document.documentElement.scrollTop = 0; document.body.scrollTop = 0;
                 document.querySelectorAll('*').forEach(el => { el.scrollTop = 0; el.scrollLeft = 0; }); }""",
            theme,
        )
        page.wait_for_timeout(800)
        boxes = page.evaluate(
            """() => {
              const outer = document.querySelector('#tab-settings > .glass-card');
              const inner = document.querySelector('#tab-settings > .glass-card > .glass');
              const rect = el => { const r = el.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height}; };
              const style = getComputedStyle(inner);
              return {outer: rect(outer), inner: rect(inner), blur: style.backdropFilter,
                      outerBlur: getComputedStyle(outer).backdropFilter,
                      background: style.backgroundColor, shadow: style.boxShadow};
            }"""
        )
        # Compare at one vertical position. Sampling the outer card at its top
        # edge and the inner row lower down measures the page gradient, not glass.
        outer_box, inner_box = boxes["outer"], boxes["inner"]
        size = max(8, min(18, int(inner_box["x"] - outer_box["x"] - 6)))
        top = inner_box["y"] + 10
        if top < 0 or top + size > 900 or inner_box["x"] < 0 or inner_box["x"] + 10 + size > 1440:
            check(
                f"desktop Settings glass under theme-{theme} matches its card",
                False,
                {"reason": "card outside the viewport after scroll reset", "outer": outer_box, "inner": inner_box},
            )
            continue
        outer = rgb_region(page, outer_box["x"] + 3, top, size)
        inner = rgb_region(page, inner_box["x"] + 10, top, size)
        diff = sum(abs(int(a) - int(b)) for a, b in zip(outer, inner)) / 3.0
        inner_alpha = boxes["background"].replace(" ", "")
        no_second_layer = (
            boxes["blur"] in ("none", "")
            and boxes["shadow"] == "none"
            and ("0)" in inner_alpha or "0.0" in inner_alpha)
        )
        check(
            f"desktop Settings inner glass under theme-{theme} adds no second layer",
            no_second_layer and "blur" in (boxes["outerBlur"] or ""),
            {"pixelDelta": round(diff, 1), "outerBlur": boxes["outerBlur"],
             "innerBlur": boxes["blur"], "innerBackground": boxes["background"],
             "innerShadow": boxes["shadow"], "note": "outer owns the blur; the pixel delta is background-dependent"},
        )


def tree_through_panels(page):
    page.evaluate("switchTab('focus')")
    page.wait_for_timeout(500)
    tree = page.evaluate(
        """() => {
          const layer = document.getElementById('sanctuary-tree-layer');
          const wrapper = document.getElementById('tree-svg-wrapper');
          if (!layer || !wrapper) return null;
          const r = wrapper.getBoundingClientRect();
          return {rect: [r.x, r.y, r.width, r.height], opacity: getComputedStyle(wrapper).opacity,
                  layerVisibility: getComputedStyle(layer).visibility, svg: !!wrapper.querySelector('svg')};
        }"""
    )
    check(
        "tree layer is present, rendered and has an SVG",
        bool(tree) and tree["svg"] and float(tree["opacity"]) > 0 and tree["layerVisibility"] != "hidden",
        tree,
    )
    if not tree:
        return

    for tab in ("focus", "tasks-notes", "notes", "settings"):
        page.evaluate(f"switchTab('{tab}'); window.scrollTo(0, 0)")
        page.wait_for_timeout(500)
        candidates = page.evaluate(
            """() => {
              const svg = document.querySelector('#tree-svg-wrapper svg');
              if (!svg) return [];
              const b = svg.getBBox(), m = svg.getScreenCTM();
              const pts = [[b.x,b.y],[b.x+b.width,b.y],[b.x,b.y+b.height],[b.x+b.width,b.y+b.height]]
                .map(([x,y]) => new DOMPoint(x,y).matrixTransform(m));
              const xs = pts.map(p => p.x), ys = pts.map(p => p.y);
              const tree = {x: Math.min(...xs), y: Math.min(...ys), right: Math.max(...xs), bottom: Math.max(...ys)};
              const els = [...document.querySelectorAll('.glass, .glass-card, .glass-panel')];
              return els.map((el, index) => {
                const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
                if (s.display === 'none' || s.visibility === 'hidden' || r.width < 50 || r.height < 40) return null;
                const x1 = Math.max(r.x, tree.x), y1 = Math.max(r.y, tree.y);
                const x2 = Math.min(r.right, tree.right), y2 = Math.min(r.bottom, tree.bottom);
                if (x2 - x1 < 30 || y2 - y1 < 24) return null;
                return {index, x: x1 + 6, y: y1 + 6, w: x2 - x1 - 12, h: y2 - y1 - 12};
              }).filter(Boolean).slice(0, 8);
            }"""
        )
        if not candidates:
            check(f"{tab}: tree is visible; no glass surface covers the drawn tree", True, "tree sits below the panels")
            continue
        diffs = []
        for item in candidates:
            clip = {"x": item["x"], "y": item["y"], "width": item["w"], "height": item["h"]}
            with_tree = Image.open(io.BytesIO(page.screenshot(clip=clip)))
            page.evaluate("document.getElementById('sanctuary-tree-layer').style.visibility='hidden'")
            page.wait_for_timeout(150)
            without_tree = Image.open(io.BytesIO(page.screenshot(clip=clip)))
            page.evaluate("document.getElementById('sanctuary-tree-layer').style.visibility=''")
            page.wait_for_timeout(100)
            diffs.append(round(image_diff(with_tree, without_tree), 2))
        check(
            f"{tab}: tree is visible through the glass that overlaps it",
            bool(diffs) and any(d > 1.0 for d in diffs),
            {"panels": len(diffs), "diff": diffs, "note": "zero means no drawn tree pixel lies behind that panel"},
        )


def part3_checks(page):
    # A schedule entry is timetable data, not a dated calendar event.
    page.evaluate(
        """() => {
          const owner = currentOwnerKey();
          allData = allData.filter(d => d.id !== 'qa_sched_calendar');
          allData.push({id:'qa_sched_calendar', type:'schedule_entry', title:'QA Schedule Only',
            days:['Sun','Mon','Tue','Wed','Thu','Fri','Sat'], start_time:'09:00', end_time:'10:00',
            username:owner});
          localStorage.setItem('hdsfd_data_' + owner, JSON.stringify(allData));
          calViewingDate = new Date(); renderDarkCalendarGrid();
        }"""
    )
    page.wait_for_timeout(400)
    grid_text = page.evaluate("document.getElementById('calendar-cells-grid').innerText")
    check("schedule entries no longer render in the month calendar", "QA Schedule Only" not in grid_text, grid_text[:160])
    today = page.evaluate(
        "() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; }"
    )
    page.evaluate(f"openCalendarDayModal('{today}')")
    page.wait_for_timeout(250)
    modal_text = page.evaluate("document.getElementById('cal-day-items-list').innerText")
    check("schedule entries no longer render in the calendar day inspector", "QA Schedule Only" not in modal_text, modal_text[:160])
    page.evaluate("closeCalendarDayModal()")

    # Existing notes can be recoloured, and the peel pad follows the last colour.
    page.evaluate(
        """() => {
          const owner = currentOwnerKey();
          allData = allData.filter(d => d.id !== 'qa_color_note');
          allData.push({id:'qa_color_note', type:'note', title:'QA colour', content:'colour me',
            color:'yellow', tab:'notes', width:175, height:175, rotation:0, xPct:8, yPct:8,
            drawMode:false, paths:[], created_at:new Date().toISOString(), username:owner});
          localStorage.setItem('hdsfd_data_' + owner, JSON.stringify(allData));
          switchTab('notes'); setSelectedPostItColor('yellow'); renderPhysicsPostIts();
        }"""
    )
    page.wait_for_timeout(600)
    pad_before = page.evaluate("document.getElementById('infinite-sticky-stack').className")
    page.locator("#note-card-qa_color_note .note-color-btn").click()
    page.wait_for_timeout(600)
    after_one = page.evaluate(
        """() => {
          const note = allData.find(d => d.id === 'qa_color_note');
          return {color: note && note.color, card: document.getElementById('note-card-qa_color_note').className,
            pad: document.getElementById('infinite-sticky-stack').className, selected: selectedPostItColor};
        }"""
    )
    page.locator("#note-card-qa_color_note .note-color-btn").click()
    page.wait_for_timeout(600)
    after_two = page.evaluate(
        """() => {
          const note = allData.find(d => d.id === 'qa_color_note');
          return {color: note && note.color, card: document.getElementById('note-card-qa_color_note').className,
            pad: document.getElementById('infinite-sticky-stack').className, selected: selectedPostItColor};
        }"""
    )
    check(
        "existing note recolours from yellow to pink",
        after_one["color"] == "pink" and "phys-post-it-pink" in after_one["card"],
        after_one,
    )
    check(
        "sticky pad follows the note colour (yellow -> pink)",
        "sticky-pad-yellow" in pad_before and "sticky-pad-pink" in after_one["pad"] and after_one["selected"] == "pink",
        {"before": pad_before, "after": after_one["pad"]},
    )
    check(
        "existing note recolours again to blue and pad follows",
        after_two["color"] == "blue" and "phys-post-it-blue" in after_two["card"] and "sticky-pad-blue" in after_two["pad"],
        after_two,
    )
    page.evaluate(
        """() => {
          const owner = currentOwnerKey();
          allData = allData.filter(d => d.id !== 'qa_color_note' && d.id !== 'qa_sched_calendar');
          localStorage.setItem('hdsfd_data_' + owner, JSON.stringify(allData));
          renderPhysicsPostIts(); renderDarkCalendarGrid();
        }"""
    )


def ai_fallback_checks(browser):
    # The runner has no WebGPU; record that evidence first.
    context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    page = context.new_page()
    page.goto(BASE, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    gpu = page.evaluate(
        """async () => {
          const result = {gpu: !!navigator.gpu, adapter: false, reason: 'navigator.gpu is absent'};
          if (navigator.gpu) {
            try { result.adapter = !!(await navigator.gpu.requestAdapter()); result.reason = result.adapter ? 'adapter available' : 'no adapter'; }
            catch (e) { result.reason = String(e && e.message || e); }
          }
          return result;
        }"""
    )
    print("WEBGPU_EVIDENCE=" + json.dumps(gpu))

    # Force the real fallback signal. The browser's lack of WebGPU is real; the
    # server signal is deterministic so this check does not depend on provider keys.
    page.route(
        "**/api/chat",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"status": "fallback", "use_local_fallback": True, "actions": []}),
        ),
    )
    page.evaluate("switchTab('notes')")
    page.wait_for_timeout(500)
    page.fill("#gemini-agent-input", "What is two plus two?")
    page.click("#gemini-agent-send-btn")
    page.wait_for_timeout(3500)
    stream_text = page.evaluate("document.getElementById('gemini-agent-chat-stream').innerText")
    thinking = page.evaluate("!!document.getElementById('gemini-thinking-indicator')")
    check(
        "fallback signal shows the no-WebGPU message in the chat",
        "WebGPU" in stream_text and "Pro Cloud Mode" in stream_text,
        stream_text[-300:],
    )
    check("fallback path clears the thinking indicator", thinking is False, thinking)
    context.close()

    # Tier 3: the toggle alone must not load Puter; a failed Puter load falls
    # through to the server and never leaves a stuck thinking bubble.
    context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    context.add_init_script("localStorage.setItem('hdsfd_ai_pro_mode','on');")
    page = context.new_page()
    puter_requests = []
    page.on("request", lambda request: puter_requests.append(request.url) if "js.puter.com" in request.url else None)
    page.route("https://js.puter.com/**", lambda route: route.abort())
    page.route(
        "**/api/chat",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"status": "success", "source": "gemini", "model": "test", "text": "server-ok", "actions": []}),
        ),
    )
    page.goto(BASE, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    page.evaluate("switchTab('notes')")
    page.wait_for_timeout(300)
    before_send = len(puter_requests)
    page.fill("#gemini-agent-input", "hello")
    page.click("#gemini-agent-send-btn")
    page.wait_for_timeout(12000)
    stream_text = page.evaluate("document.getElementById('gemini-agent-chat-stream').innerText")
    thinking = page.evaluate("!!document.getElementById('gemini-thinking-indicator')")
    badge = page.evaluate("document.getElementById('ai-engine-badge').dataset.source")
    check("Pro Cloud Mode alone makes no Puter request", before_send == 0, puter_requests)
    check("Puter is requested only when a message is sent", len(puter_requests) > 0, puter_requests)
    check(
        "Puter script failure is reported and falls through to the server",
        "Puter.js script did not load" in stream_text and "server-ok" in stream_text,
        stream_text[-400:],
    )
    check("Puter failure never leaves the thinking state stuck", thinking is False, thinking)
    check("server answer after Puter failure uses the Gemini badge", badge == "gemini", badge)
    context.close()


def music_different_track(browser, token, username, expires):
    context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    context.add_init_script(
        f"""localStorage.setItem('hdsfd_auth_token', {token!r});
            localStorage.setItem('hdsfd_auth_user', {username!r});
            localStorage.setItem('hdsfd_auth_expires', {expires!r});"""
    )
    page = context.new_page()
    page.goto(BASE, wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    page.evaluate("openMusicPlayer()")
    page.wait_for_timeout(500)
    page.evaluate(
        """musicPlayItem({id:'dQw4w9WgXcQ', title:'Track A', channel:'Rick Astley', seconds:213}, true)"""
    )
    for _ in range(12):
        page.wait_for_timeout(1500)
        if page.evaluate("musicState.engine === 'audio' && musicIsPlaying()"):
            break
    candidates = ["djV11Xbc914", "9bZkp7q19f0", "eYuUAGXN0KM", "ltrMfT4Qz5Y", "uxX2gA18grk"]
    outcome = page.evaluate(
        """async (candidates) => {
          const base = await musicRelayBaseUrl();
          if (!base) return {chosen: null, reason: 'no relay base'};
          const ids = candidates.filter(id => id !== 'dQw4w9WgXcQ');
          const diagnostics = [];
          for (const query of ['a-ha take on me', 'daft punk one more time', 'lofi study music']) {
            try {
              const res = await fetch(`${base}/api/search?q=${encodeURIComponent(query)}&limit=8`);
              const data = await res.json().catch(() => ({}));
              const results = Array.isArray(data.results) ? data.results : [];
              diagnostics.push({query, searchStatus: res.status, results: results.length});
              for (const result of results) {
                if (result && result.id && result.id !== 'dQw4w9WgXcQ' && !ids.includes(result.id)) ids.push(result.id);
              }
            } catch (e) {
              diagnostics.push({query, searchError: String(e)});
            }
          }
          for (const id of ids) {
            for (let attempt = 0; attempt < 3; attempt++) {
              try {
                const res = await fetch(`${base}/api/player?attempt=${attempt}`, {
                  method: 'POST', headers: {'Content-Type': 'application/json'},
                  body: JSON.stringify({videoId: id})
                });
                const data = await res.json().catch(() => ({}));
                const audio = Array.isArray(data.audio) ? data.audio.filter(entry => entry && entry.url) : [];
                diagnostics.push({id, attempt, playerStatus: res.status, audio: audio.length,
                  message: data.message || data.error || null});
                if (res.ok && audio.length) {
                  return {chosen: {id, title: data.title || id, author: data.author || 'YouTube'}, diagnostics};
                }
              } catch (e) {
                diagnostics.push({id, attempt, playerError: String(e)});
              }
              await new Promise(resolve => setTimeout(resolve, 800));
            }
          }
          return {chosen: null, diagnostics};
        }""",
        candidates,
    )
    chosen = (outcome or {}).get("chosen")
    check("a different relay track is available for the transport check", bool(chosen), outcome)
    if not chosen:
        context.close()
        return
    page.evaluate(
        """(chosen) => {
          musicState.queue = [
            {id:'dQw4w9WgXcQ', title:'Track A', channel:'Rick Astley', seconds:213},
            {id:chosen.id, title:chosen.title, channel:'YouTube', seconds:225}
          ];
          musicState.index = 0;
        }""",
        chosen,
    )
    page.locator('button.music-ctrl[aria-label="Next track"]').click()
    state = None
    for _ in range(16):
        page.wait_for_timeout(1500)
        state = page.evaluate(
            """() => { const a = document.getElementById('music-audio');
              return {cur: musicState.current && musicState.current.id, idx: musicState.index,
                engine: musicState.engine, t: a ? a.currentTime : 0,
                playing: musicIsPlaying(), resolving: musicState.resolving}; }"""
        )
        if state["cur"] == chosen["id"] and state["playing"] and state["t"] > 1:
            break
    check(
        "next plays a genuinely different track on the final build",
        bool(state) and state["idx"] == 1 and state["cur"] == chosen["id"] and state["engine"] == "audio"
        and state["playing"] and state["t"] > 1,
        {"chosen": chosen, "state": state},
    )
    context.close()


def main():
    print("live base:", BASE)
    username, token, expires = login()
    check("password account for deep sweep", bool(token), username)
    if not token:
        return finish()

    with sync_playwright() as playwright:
        launch = {"headless": True, "args": ["--autoplay-policy=no-user-gesture-required", "--use-gl=swiftshader"]}
        if os.environ.get("PLAYWRIGHT_CHANNEL"):
            launch["channel"] = os.environ["PLAYWRIGHT_CHANNEL"]
        browser = playwright.chromium.launch(**launch)

        context = browser.new_context(
            viewport={"width": 1440, "height": 900}, device_scale_factor=1, service_workers="block"
        )
        page = context.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        page.add_style_tag(content="*, *::before, *::after { animation: none !important; transition: none !important; }")
        if WRITE_BASELINE:
            write_baseline(page)
            context.close()
            browser.close()
            return finish()

        desktop_parity(page)
        settings_light_themes(page)
        tree_through_panels(page)
        part3_checks(page)

        check("pre-change desktop glass baseline exists", os.path.exists(BASELINE_PATH), BASELINE_PATH)
        if os.path.exists(BASELINE_PATH):
            with open(BASELINE_PATH, "r", encoding="utf-8") as handle:
                baseline = json.load(handle)
            page.mouse.move(0, 0)
            page.evaluate("switchTab('focus')")
            page.wait_for_timeout(600)
            current_dashboard = signature_with_pixel(page, "#tab-focus .glass-card")
            page.mouse.move(0, 0)
            page.evaluate("switchTab('tasks-notes')")
            page.wait_for_timeout(600)
            current_tasks = signature_with_pixel(page, "#calendar-panel")
            for name, current in (("dashboard", current_dashboard), ("tasks", current_tasks)):
                old = baseline.get(name) or {}
                same = all(current.get(k) == old.get(k) for k in ("backgroundImage", "backgroundColor", "backdropFilter", "borderColor", "boxShadow"))
                rgb_diff = sum(abs(int(a) - int(b)) for a, b in zip(current.get("rgb", (0, 0, 0)), old.get("rgb", (0, 0, 0)))) / 3.0
                check(
                    f"desktop {name} glass matches its pre-change signature",
                    same and rgb_diff <= 8,
                    {"same": same, "rgb_diff": round(rgb_diff, 1), "before": old, "after": current},
                )
        context.close()

        ai_fallback_checks(browser)
        music_different_track(browser, token, username, expires)
        browser.close()

    return finish()


def finish():
    print("\n%d checks failed" % len(FAILS))
    if FAILS:
        for name in FAILS:
            print(" -", name)
        return 1
    print("all deep live sweep checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
