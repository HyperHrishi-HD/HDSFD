#!/usr/bin/env python3
"""Measured UI integration matrix for the deployed HDSFD page.

Covers 12 viewport widths in every visible tab, the eight theme accents plus
OS light/dark and forced-colors, text and control-boundary contrast, touch
targets, focus order/rings, ARIA, Low Power notice reflow, orbit open/close,
the notes/assistant split and theme switching while a panel is open.

Run against a local server:
    HDSFD_LIVE_BASE=http://127.0.0.1:5050 python scripts/live_matrix_test.py
"""

import io
import json
import os
import re
import sys
import time

import requests
from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.environ.get("HDSFD_LIVE_BASE", "https://hdsfd.pythonanywhere.com").rstrip("/")
WIDTHS = [320, 360, 390, 428, 540, 640, 768, 834, 900, 1024, 1280, 1600]
THEMES = ["midnight", "obsidian", "cyber", "ocean", "sunset", "forest", "aurora", "rose"]
TABS = ["focus", "tasks-notes", "notes", "settings"]
FAILS = []
SUFFIX = str(int(time.time()))
MEASURED = {}

HEALTHY_BATTERY = (
    "Object.defineProperty(navigator, 'getBattery', {configurable: true, value: () => "
    "Promise.resolve({charging: true, level: 0.92, addEventListener() {}, removeEventListener() {}})});"
)


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)
        print(f"::error title=UI matrix::{name} | {str(detail)[:220]}")


def login():
    username = "matrixqa_ui_" + SUFFIX
    response = requests.post(
        BASE + "/api/auth/login",
        json={"username": username, "password": "MissionQA2026!"},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    return username, data.get("token"), data.get("expires_at")


def new_context(browser, token, username, expires, width=1280, height=900, forced=False):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        service_workers="block",
        forced_colors="active" if forced else "none",
    )
    context.add_init_script(HEALTHY_BATTERY)
    context.add_init_script(
        f"localStorage.setItem('hdsfd_auth_token', {token!r});"
        f"localStorage.setItem('hdsfd_auth_user', {username!r});"
        f"localStorage.setItem('hdsfd_auth_expires', {expires!r});"
        "localStorage.setItem('hdsfd_low_power_mode', 'off');"
        "try{sessionStorage.removeItem('hdsfd_low_power_notice')}catch(e){}"
    )
    return context


def lum(rgb):
    out = []
    for value in rgb[:3]:
        c = value / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def ratio(a, b):
    x, y = lum(a), lum(b)
    return round((max(x, y) + 0.05) / (min(x, y) + 0.05), 2)


def rgba(value):
    numbers = [float(v) for v in re.findall(r"[0-9.]+", str(value))]
    return numbers if len(numbers) >= 3 else None


def composite(fg, bg):
    alpha = fg[3] if len(fg) > 3 else 1
    return [fg[i] * alpha + bg[i] * (1 - alpha) for i in range(3)]


def pixel(image, x, y):
    x = max(0, min(image.width - 1, int(x)))
    y = max(0, min(image.height - 1, int(y)))
    return image.getpixel((x, y))[:3]


def element_rect(page, selector):
    return page.evaluate(
        """(s)=>{const e=document.querySelector(s); if(!e) return null;
        e.scrollIntoView({block:'center'}); const r=e.getBoundingClientRect();
        return {x:r.x,y:r.y,w:r.width,h:r.height,display:getComputedStyle(e).display};}""",
        selector,
    )


def screenshot_pixels(page, selector, pad=8):
    rect = element_rect(page, selector)
    if not rect or rect["w"] == 0:
        return None
    clip = {
        "x": max(0, rect["x"] - pad),
        "y": max(0, rect["y"] - pad),
        "width": rect["w"] + pad * 2,
        "height": rect["h"] + pad * 2,
    }
    shot = page.screenshot(clip=clip, animations="disabled")
    return rect, Image.open(io.BytesIO(shot)).convert("RGB"), pad


def border_ratio(page, selector):
    """Contrast of the declared border against the rendered page outside it."""
    data = page.evaluate(
        """(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e);
        return {border:c.borderColor, width:c.borderTopWidth};}""",
        selector,
    )
    if not data or data["width"] == "0px":
        return None
    sampled = screenshot_pixels(page, selector)
    if not sampled:
        return None
    rect, image, pad = sampled
    outside = pixel(image, 2, pad + rect["h"] / 2)
    border = rgba(data["border"])
    if not border:
        return None
    return ratio(composite(border, outside), outside), outside, data["border"]


def text_ratio(page, selector):
    data = page.evaluate(
        """(s)=>{const t=document.querySelector(s); if(!t) return null;
        const c=getComputedStyle(t); let e=t;
        let bg='rgba(0,0,0,0)';
        while(e){const v=getComputedStyle(e).backgroundColor; const m=v.match(/[0-9.]+/g);
          if(m && (m.length<4 || parseFloat(m[3])>0.8)){bg=v;break;} e=e.parentElement;}
        return {color:c.color,bg,text:(t.innerText||'').trim().slice(0,60),size:[t.getBoundingClientRect().width,t.getBoundingClientRect().height]};}""",
        selector,
    )
    if not data:
        return None
    bg = rgba(data["bg"]) or [0, 0, 0]
    fg = rgba(data["color"])
    if not fg:
        return None
    if len(fg) == 3:
        fg.append(1)
    return ratio(composite(fg, bg), bg), data


def visible_controls(page):
    return page.evaluate(
        """()=>{const active=document.querySelector('.tab-content.active'); if(!active) return [];
        const visible=e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();
          return s.display!=='none'&&s.visibility!=='hidden'&&r.width>0&&r.height>0;};
        return [...active.querySelectorAll('button, select, input:not([type="range"]):not([type="checkbox"]):not([type="hidden"])')]
          .filter(visible).map(e=>{const r=e.getBoundingClientRect();
            return {tag:e.tagName,id:e.id,text:(e.innerText||e.value||'').trim().slice(0,30),
                    w:Math.round(r.width),h:Math.round(r.height)};});}"""
    )


def clipped_text(page):
    return page.evaluate(
        """()=>{const active=document.querySelector('.tab-content.active'); if(!active) return [];
        const out=[];
        for(const e of active.querySelectorAll('span,p,label,button,a,strong,b')){
          const s=getComputedStyle(e), r=e.getBoundingClientRect();
          if(s.display==='none'||s.visibility==='hidden'||r.width===0||r.height===0) continue;
          if(e.children.length) continue;
          if(e.closest('.truncate, .line-clamp-1, .line-clamp-2, .no-scrollbar, [class*="overflow-x-auto"]')) continue;
          if((e.innerText||'').trim().length>0 && e.scrollWidth > e.clientWidth + 1) out.push({text:(e.innerText||'').trim().slice(0,40),sw:e.scrollWidth,cw:e.clientWidth});
        }
        return out.slice(0,10);}"""
    )


def focus_panel_order(page):
    return page.evaluate(
        """()=>{const grid=document.querySelector('#focus-panel-grid'); if(!grid) return {dom:[],visual:[]};
        const cards=[...grid.children].filter(e=>e.id);
        const dom=cards.map(e=>e.id);
        const visual=[...cards].sort((a,b)=>{const ar=a.getBoundingClientRect(),br=b.getBoundingClientRect();
          return (Math.round(ar.top/8)-Math.round(br.top/8)) || (ar.left-br.left);}).map(e=>e.id);
        return {dom,visual};}"""
    )


def tab_sequence(page, limit=100):
    page.evaluate("()=>{if(document.activeElement&&document.activeElement.blur)document.activeElement.blur(); document.body.setAttribute('tabindex','-1'); document.body.focus();}")
    page.wait_for_timeout(80)
    seq = []
    for _ in range(limit):
        page.keyboard.press("Tab")
        info = page.evaluate(
            """()=>{const el=document.activeElement; if(!el||el===document.body) return null;
            const panel=el.closest('[id^="focus-"]'); const region=el.closest('header,nav,main');
            return {tag:el.tagName,id:el.id,panel:panel?panel.id:null,region:region?region.tagName.toLowerCase():null,text:(el.getAttribute('aria-label')||el.innerText||el.value||'').trim().slice(0,30)};}"""
        )
        if not info:
            break
        seq.append(info)
    return seq


def focus_ring(page, selector):
    page.evaluate("(s)=>document.querySelector(s).focus()", selector)
    page.keyboard.press("Tab")
    page.keyboard.press("Shift+Tab")
    page.wait_for_timeout(80)
    return page.evaluate(
        """(s)=>{const e=document.querySelector(s); if(!e) return null; const c=getComputedStyle(e);
        return {focus:e===document.activeElement,fv:e.matches(':focus-visible'),outline:c.outline,offset:c.outlineOffset};}""",
        selector,
    )


def open_orbit(page):
    trigger = page.locator("#hdsfd-orbit .hdsfd-orbit-trigger")
    if not trigger.is_visible():
        return None
    trigger.click()
    page.wait_for_timeout(400)
    return page.evaluate(
        """()=>{const o=document.getElementById('hdsfd-orbit'), t=o.querySelector('.hdsfd-orbit-trigger');
        const nav=document.querySelector('nav.fixed').getBoundingClientRect();
        const items=[...o.querySelectorAll('.hdsfd-orbit-item')].filter(e=>getComputedStyle(e).display!=='none').map(e=>{
          const r=e.getBoundingClientRect(), l=e.querySelector('.hdsfd-orbit-label').getBoundingClientRect();
          return {r:[r.left,r.top,r.right,r.bottom],label:[l.left,l.top,l.right,l.bottom],inside:r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight};});
        return {aria:t.getAttribute('aria-expanded'),items,inside:items.every(i=>i.inside),nav:[nav.left,nav.top,nav.right,nav.bottom]};}"""
    )


def intersects(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def main():
    print("live matrix base:", BASE)
    html = requests.get(BASE, headers={"Cache-Control": "no-cache"}, timeout=30).text
    sw = requests.get(BASE + "/sw.js", headers={"Cache-Control": "no-cache"}, timeout=30).text
    app_version = re.search(r"app\.js\?v=([0-9.]+)", html)
    ui_version = re.search(r"hdsfd-ui\.js\?v=([0-9.]+)", html)
    sw_version = re.search(r"hdsfd-cache-v([0-9.]+)", sw)
    check("served page uses app.js v8.4", bool(app_version) and app_version.group(1) == "8.4", app_version.group(0) if app_version else "missing")
    check("served page uses hdsfd-ui.js v5", bool(ui_version) and ui_version.group(1) == "5", ui_version.group(0) if ui_version else "missing")
    check("served service worker uses cache v3.20", bool(sw_version) and sw_version.group(1) == "3.20", sw_version.group(0) if sw_version else "missing")
    username, token, expires = login()
    check("matrix account", bool(token), username)
    if not token:
        sys.exit(1)

    with sync_playwright() as playwright:
        launch = {"headless": True, "args": ["--use-gl=swiftshader"]}
        if os.environ.get("PLAYWRIGHT_CHANNEL"):
            launch["channel"] = os.environ["PLAYWRIGHT_CHANNEL"]
        browser = playwright.chromium.launch(**launch)

        # ---------- widths, tabs, touch targets, panel order ----------
        context = new_context(browser, token, username, expires)
        page = context.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2800)
        page.evaluate("setTheme('midnight')")
        # Check the empty-state orbit before creating a task, while it is visible.
        orbit_results = {}
        for orbit_width in (390, 768, 1024, 1280):
            page.set_viewport_size({"width": orbit_width, "height": 900})
            page.evaluate("switchTab('tasks-notes')")
            page.wait_for_timeout(550)
            orbit_visible = page.evaluate("""()=>{const e=document.getElementById('hdsfd-orbit'); return e && !e.classList.contains('hidden') && getComputedStyle(e).display!=='none';}""")
            if orbit_width == 390:
                check("390px tasks orbit stays hidden", not orbit_visible, orbit_visible)
            if orbit_visible:
                opened = open_orbit(page)
                check(f"{orbit_width}px orbit opens with every item inside the viewport", opened and opened["aria"] == "true" and opened["inside"], opened)
                if opened:
                    item_ring = focus_ring(page, "#hdsfd-orbit .hdsfd-orbit-item")
                    check(f"{orbit_width}px orbit item shows a visible focus-visible ring", item_ring and item_ring["fv"] and "2px" in item_ring["outline"], item_ring)
                    box = [min(i["r"][0] for i in opened["items"]), min(i["r"][1] for i in opened["items"]), max(i["r"][2] for i in opened["items"]), max(i["r"][3] for i in opened["items"])]
                    check(f"{orbit_width}px orbit does not overlap the dock", not intersects(box, opened["nav"]), opened)
                page.keyboard.press("Escape")
                page.wait_for_timeout(250)
                closed = page.evaluate("""()=>{const o=document.getElementById('hdsfd-orbit'),t=o.querySelector('.hdsfd-orbit-trigger');return {open:o.classList.contains('is-open'),aria:t.getAttribute('aria-expanded')};}""")
                check(f"{orbit_width}px orbit Escape closes and resets aria-expanded", not closed["open"] and closed["aria"] == "false", closed)
                orbit_results[orbit_width] = {"opened": opened, "closed": closed}
            page.evaluate("switchTab('notes')")
            page.wait_for_timeout(400)
            notes = page.evaluate(
                """()=>{const o=document.getElementById('hdsfd-orbit'); const a=document.getElementById('gemini-assistant-panel'),c=document.getElementById('gemini-agent-input');
                const r=e=>{const b=e.getBoundingClientRect();return [b.left,b.top,b.right,b.bottom]};
                return {orbitHidden:!o||o.classList.contains('hidden')||getComputedStyle(o).display==='none',assistant:r(a),composer:r(c),overflow:document.documentElement.scrollWidth-innerWidth};}"""
            )
            check(f"{orbit_width}px notes tab hides the orbit and keeps the assistant inline", notes["orbitHidden"] and notes["overflow"] == 0 and notes["assistant"][0] <= notes["composer"][0] and notes["composer"][2] <= notes["assistant"][2] + 1, notes)
        # Resizing with an open orbit must close stale fixed geometry.
        page.set_viewport_size({"width": 1280, "height": 900})
        page.evaluate("switchTab('tasks-notes')")
        page.wait_for_timeout(500)
        if page.locator("#hdsfd-orbit .hdsfd-orbit-trigger").is_visible():
            page.locator("#hdsfd-orbit .hdsfd-orbit-trigger").click()
            page.wait_for_timeout(300)
            page.set_viewport_size({"width": 1024, "height": 900})
            page.wait_for_timeout(350)
            resized = page.evaluate("""()=>{const o=document.getElementById('hdsfd-orbit');return {open:o.classList.contains('is-open'),aria:o.querySelector('.hdsfd-orbit-trigger').getAttribute('aria-expanded')};}""")
            check("resizing with the orbit open closes stale layout", not resized["open"] and resized["aria"] == "false", resized)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.evaluate("switchTab('tasks-notes')")
        page.wait_for_timeout(450)
        page.fill("#gtask-title-input", "Matrix checkbox check")
        page.locator("#gtask-title-input").press("Enter")
        page.wait_for_timeout(700)
        page.on("dialog", lambda dialog: dialog.accept("Subtask matrix check"))
        page.evaluate("""()=>{const card=document.querySelector('.task-card'); if(card) promptAddSubtask(card.dataset.taskId);}""")
        page.wait_for_timeout(500)

        width_measurements = {}
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(250)
            row = {"width": width, "tabs": {}, "focus": focus_panel_order(page)}
            check(f"{width}px focus panel DOM order matches visual order", row["focus"]["dom"] == row["focus"]["visual"], row["focus"])
            for tab in TABS:
                page.evaluate("(t)=>switchTab(t)", tab)
                page.wait_for_timeout(220)
                overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
                clipped = clipped_text(page)
                small = [c for c in visible_controls(page) if c["w"] < 44 or c["h"] < 44] if width <= 1024 else []
                row["tabs"][tab] = {"overflow": overflow, "clipped": clipped, "small": small}
                check(f"{width}px {tab} no horizontal overflow", overflow == 0, overflow)
                check(f"{width}px {tab} no clipped text", not clipped, clipped)
                if width <= 1024:
                    check(f"{width}px {tab} touch targets >=44px", not small, small[:6])
            # header identity and badges are visible and inside the header
            page.evaluate("switchTab('focus')")
            page.wait_for_timeout(150)
            header = page.evaluate(
                """()=>{const h=document.querySelector('header').getBoundingClientRect();
                const badges=[...document.querySelectorAll('#global-sync-badge,#google-status-badge')].map(e=>{const r=e.getBoundingClientRect(); return {r:[r.left,r.top,r.right,r.bottom],label:e.getAttribute('aria-label'),text:e.innerText.trim()};});
                return {h:[h.left,h.top,h.right,h.bottom],badges,scroll:[document.querySelector('header').scrollWidth,document.querySelector('header').clientWidth]};}"""
            )
            inside = all(b["r"][0] >= header["h"][0] - 1 and b["r"][2] <= header["h"][2] + 1 and b["r"][1] >= header["h"][1] - 1 and b["r"][3] <= header["h"][3] + 1 for b in header["badges"])
            check(f"{width}px header badges inside header", inside, header)
            width_measurements[width] = row
        MEASURED["widths"] = [width_measurements[w] for w in WIDTHS]

        # ---------- control sizes, ARIA and focus order ----------
        page.set_viewport_size({"width": 390, "height": 900})
        page.evaluate("switchTab('settings')")
        page.wait_for_timeout(300)
        sizes390 = page.evaluate(
            """()=>{const r=s=>{const e=document.querySelector(s); if(!e) return null; const b=e.getBoundingClientRect(); return [b.width,b.height];};
            return {switch:r('.hdsfd-switch'),select:r('#lg3-power-mode'),send:r('#gemini-agent-send-btn')};}"""
        )
        check("390px privacy switch wrapper is 44x44", sizes390["switch"] == [44, 44], sizes390)
        check("390px Low Power select is at least 44px high", sizes390["select"] and sizes390["select"][1] >= 44, sizes390)
        switch_aria = page.evaluate(
            """()=>{const i=document.getElementById('ai-context-toggle'); return {label:i.getAttribute('aria-label'),describedby:i.getAttribute('aria-describedby'),help:!!document.getElementById(i.getAttribute('aria-describedby')),checked:i.checked,type:i.type};}"""
        )
        check("privacy switch has a short name and help description", bool(switch_aria["label"]) and len(switch_aria["label"]) < 70 and switch_aria["help"], switch_aria)
        select_aria = page.evaluate(
            """()=>{const e=document.getElementById('lg3-power-mode'); const l=document.querySelector('label[for="lg3-power-mode"]'); return {label:l?l.innerText.trim():null,describedby:e.getAttribute('aria-describedby'),reason:!!document.getElementById(e.getAttribute('aria-describedby'))};}"""
        )
        check("Low Power selector has a label and reason description", bool(select_aria["label"]) and select_aria["reason"], select_aria)

        page.evaluate("switchTab('tasks-notes')")
        page.wait_for_timeout(500)
        task = page.evaluate(
            """()=>{const top=document.querySelector('.task-card input.hdsfd-task-checkbox'); const hit=document.querySelector('.task-card .hdsfd-task-check-hit');
            const sub=document.querySelector('.hdsfd-subtask-hit'); const subinput=sub?sub.querySelector('input'):null;
            return {top:top?[top.getBoundingClientRect().width,top.getBoundingClientRect().height]:null,hit:hit?[hit.getBoundingClientRect().width,hit.getBoundingClientRect().height]:null,
              sub:sub?[sub.getBoundingClientRect().width,sub.getBoundingClientRect().height]:null,subinput:subinput?[subinput.getBoundingClientRect().width,subinput.getBoundingClientRect().height]:null,
              aria:top?top.getAttribute('aria-label'):null,checked:top?top.checked:null};}"""
        )
        check("task checkbox keeps its 22px mark with a 44px hit wrapper", task["top"] == [22, 22] and task["hit"] and task["hit"][1] >= 44 and task["hit"][0] >= 44, task)
        check("subtask keeps a 12px mark inside a 44px hit row", task["subinput"] and round(task["subinput"][0]) == 12 and task["sub"] and task["sub"][1] >= 44, task)
        check("task checkbox has an action aria-label", bool(task["aria"]) and "complete" in task["aria"].lower(), task)
        page.locator(".task-card input.hdsfd-task-checkbox").first.click()
        page.wait_for_timeout(350)
        checked = page.evaluate("""()=>{const e=document.querySelector('.task-card input.hdsfd-task-checkbox'); return {checked:e.checked,bg:getComputedStyle(e).backgroundColor,image:getComputedStyle(e).backgroundImage.slice(0,20),aria:e.getAttribute('aria-label')};}""")
        check("task checkbox renders a checked state", checked["checked"] and checked["image"] != "none", checked)
        check("checked task checkbox announces the inverse action", "incomplete" in (checked["aria"] or "").lower(), checked)
        page.locator(".task-card input.hdsfd-task-checkbox").first.click()
        page.wait_for_timeout(250)

        # ---------- shared chip primitive: focus retention and phone targets ----------
        chip_target = page.evaluate(
            """()=>{const b=[...document.querySelectorAll('.gtask-tab-btn')].find(x=>x.getAttribute('aria-pressed')!=='true'); if(!b) return null; b.focus(); return b.id;}"""
        )
        page.keyboard.press("Enter")
        page.wait_for_timeout(450)
        chip_after = page.evaluate(
            """()=>{const a=document.activeElement; return {id:a?a.id:null,aria:a?a.getAttribute('aria-pressed'):null,active:a?a.classList.contains('is-active'):false};}"""
        )
        check("task filter keeps keyboard focus after its re-render", bool(chip_target) and chip_after["id"] == chip_target and chip_after["aria"] == "true" and chip_after["active"], {"target": chip_target, "after": chip_after})

        def chip_heights(selector):
            return page.evaluate(
                """(s)=>[...document.querySelectorAll(s)].filter(e=>e.getBoundingClientRect().height>0).map(e=>{const r=e.getBoundingClientRect(); return {t:(e.innerText||'').replace(/[^\x20-\x7e]/g,'').trim().slice(0,16),h:+r.height.toFixed(1),w:+r.width.toFixed(1),aria:e.getAttribute('aria-pressed')};})""",
                selector,
            )

        composer_chips = chip_heights(".task-chip, .task-add-btn, .gtask-tab-btn")
        check("390px composer and task-filter chips are at least 44px", composer_chips and all(c["h"] >= 43.5 and c["w"] >= 43.5 for c in composer_chips), composer_chips[:6])

        page.evaluate("switchTab('settings'); setTheme('daylight')")
        page.wait_for_timeout(450)
        theme_chips = chip_heights(".theme-select-btn")
        theme_ring = page.evaluate(
            """()=>{const e=document.querySelector('.theme-select-btn.is-active'); const s=e?getComputedStyle(e):null; return e?{aria:e.getAttribute('aria-pressed'),outline:s.outline,width:s.outlineWidth}:null;}"""
        )
        check("390px theme cards are at least 44px", theme_chips and all(c["h"] >= 43.5 for c in theme_chips), theme_chips[:3])
        check("selected theme keeps a solid accent ring in daylight", theme_ring and theme_ring["aria"] == "true" and theme_ring["width"] == "2px" and "none" not in theme_ring["outline"], theme_ring)
        page.evaluate("setTheme('midnight'); switchTab('tasks-notes'); switchTab2Subview('schedule')")
        page.wait_for_timeout(450)
        sched_chips = chip_heights(".sched-day-btn")
        check("390px schedule day chips are at least 44px", sched_chips and all(c["h"] >= 43.5 and c["w"] >= 43.5 for c in sched_chips), sched_chips[:4])

        page.evaluate("openAddScheduleModal()")
        page.wait_for_timeout(350)
        day_defaults = page.evaluate(
            """()=>[...document.querySelectorAll('.sched-day-toggle')].map(e=>({day:e.dataset.day,aria:e.getAttribute('aria-pressed'),active:e.classList.contains('is-active'),legacy:e.className.includes('bg-purple-500/30')}))"""
        )
        weekdays_on = all(d["aria"] == "true" and d["active"] and not d["legacy"] for d in day_defaults if d["day"] in ("Mon", "Tue", "Wed", "Thu", "Fri"))
        weekend_off = all(d["aria"] == "false" and not d["active"] and not d["legacy"] for d in day_defaults if d["day"] in ("Sat", "Sun"))
        check("Add Class day picker uses shared chip state on open", weekdays_on and weekend_off, day_defaults)
        page.evaluate("document.querySelector('.sched-day-toggle[data-day=\"Mon\"]').click()")
        page.wait_for_timeout(250)
        day_after = page.evaluate(
            """()=>{const e=document.querySelector('.sched-day-toggle[data-day=\"Mon\"]'); return {aria:e.getAttribute('aria-pressed'),active:e.classList.contains('is-active'),legacy:e.className.includes('bg-purple-500/30')};}"""
        )
        check("deselecting a day clears both shared and legacy state", day_after["aria"] == "false" and not day_after["active"] and not day_after["legacy"], day_after)
        page.evaluate("closeAddScheduleModal()")
        page.wait_for_timeout(250)

        page.evaluate("openMusicPlayer(); musicSetView('home')")
        page.wait_for_timeout(650)
        music_chips = chip_heights(".music-chip")
        page.evaluate("musicSetView('queue')")
        page.wait_for_timeout(400)
        music_toggles = chip_heights(".music-mini-toggle")
        check("390px music discovery chips are at least 44px", music_chips and all(c["h"] >= 43.5 for c in music_chips), music_chips[:4])
        check("390px music radio/autoplay chips are at least 44px", len(music_toggles) == 2 and all(c["h"] >= 43.5 and c["w"] >= 43.5 for c in music_toggles), music_toggles)
        page.evaluate("closeMusicPlayer(); enterZenMode()")
        page.wait_for_timeout(500)
        zen_chip = chip_heights("#zen-pomo-toggle")
        check("390px Zen focus chip is at least 44px", zen_chip and zen_chip[0]["h"] >= 43.5 and zen_chip[0]["w"] >= 43.5, zen_chip)
        page.evaluate("exitZenMode(); switchTab('notes')")
        page.wait_for_timeout(450)
        ai_chip = chip_heights("#ai-pro-mode-toggle")
        check("390px AI Pro mode chip is at least 44px", ai_chip and ai_chip[0]["h"] >= 43.5 and ai_chip[0]["w"] >= 43.5, ai_chip)
        page.evaluate("switchTab('tasks-notes')")
        page.wait_for_timeout(400)

        # focus order at both breakpoints, resize both directions
        order_checks = []
        for width in (390, 1280, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.evaluate("switchTab('focus'); window.scrollTo(0,0); document.getElementById('content-area').scrollTop = 0")
            page.wait_for_timeout(300)
            seq = tab_sequence(page, 90)
            panels = []
            for item in seq:
                if item["panel"] and item["panel"] not in panels:
                    panels.append(item["panel"])
            order = focus_panel_order(page)
            order_checks.append({"width": width, "panels": panels, "dom": order["dom"], "visual": order["visual"]})
            check(f"{width}px tab order visits focus panels in visual order", [p for p in panels if p in order["dom"]] == order["visual"], order_checks[-1])
            check(f"{width}px focus-panel DOM order equals visual order", order["dom"] == order["visual"], order)
            header_index = next((i for i, item in enumerate(seq) if item["region"] == "header"), None)
            nav_index = next((i for i, item in enumerate(seq) if item["region"] == "nav"), None)
            panel_indexes = [i for i, item in enumerate(seq) if item["panel"]]
            check(f"{width}px tab order starts in the header", header_index is not None and bool(panel_indexes) and header_index < min(panel_indexes), seq[:5])
            check(f"{width}px tab order reaches the fixed nav after the page controls", nav_index is not None and bool(panel_indexes) and nav_index > max(panel_indexes), seq[-5:])
        check("focus order survives 390 -> 1280 -> 390 resize", order_checks[0]["panels"] == order_checks[2]["panels"] and order_checks[0]["dom"] == order_checks[2]["dom"], order_checks)

        # ---------- focus-visible rings and ARIA for each new control ----------
        page.set_viewport_size({"width": 390, "height": 900})
        page.evaluate("switchTab('settings')")
        page.wait_for_timeout(350)
        switch_ring = focus_ring(page, "#ai-context-toggle")
        track_ring = page.evaluate("""()=>{const t=document.querySelector('.hdsfd-switch-track'),s=getComputedStyle(t); return {outline:s.outline,offset:s.outlineOffset};}""")
        check("privacy switch shows a visible focus-visible ring", switch_ring and switch_ring["fv"] and not track_ring["outline"].startswith("0px") and track_ring["outline"] != "none", {"input": switch_ring, "track": track_ring})
        select_ring = focus_ring(page, "#lg3-power-mode")
        check("Low Power selector shows a visible focus-visible ring", select_ring and select_ring["fv"] and "2px" in select_ring["outline"] and "none" not in select_ring["outline"], select_ring)

        def control_style(selector):
            return page.evaluate(
                """(s)=>{const e=document.querySelector(s); const c=getComputedStyle(e);
                return {border:c.borderColor,bg:c.backgroundColor,shadow:c.boxShadow,opacity:c.opacity};}""",
                selector,
            )

        page.mouse.move(2, 2)
        page.wait_for_timeout(120)
        select_rest = control_style("#lg3-power-mode")
        page.hover("#lg3-power-mode")
        page.wait_for_timeout(180)
        select_hover = control_style("#lg3-power-mode")
        check("Low Power selector hover is visibly distinct", select_hover["border"] != select_rest["border"] or select_hover["shadow"] != select_rest["shadow"] or select_hover["bg"] != select_rest["bg"], {"rest": select_rest, "hover": select_hover})
        page.mouse.move(2, 2)
        page.hover(".hdsfd-switch")
        page.wait_for_timeout(340)
        switch_hover = page.evaluate("""()=>{const t=document.querySelector('.hdsfd-switch-track'),c=getComputedStyle(t);return {border:c.borderColor,shadow:c.boxShadow};}""")
        check("privacy switch hover is visibly distinct", re.search(r"0px 0px 0px 2(?:\.\d+)?px", switch_hover["shadow"] or "") is not None, switch_hover)
        page.mouse.move(2, 2)
        page.evaluate("()=>{document.getElementById('ai-context-toggle').disabled=true}")
        page.wait_for_timeout(100)
        switch_disabled = page.evaluate("""()=>{const t=document.querySelector('.hdsfd-switch-track');return {opacity:getComputedStyle(t).opacity,disabled:document.getElementById('ai-context-toggle').disabled};}""")
        check("privacy switch has a visible disabled state", switch_disabled["disabled"] and float(switch_disabled["opacity"]) < 1, switch_disabled)
        page.evaluate("()=>{document.getElementById('ai-context-toggle').disabled=false}")
        page.evaluate("()=>{document.getElementById('lg3-power-mode').disabled=true}")
        page.wait_for_timeout(100)
        select_disabled = control_style("#lg3-power-mode")
        check("Low Power selector has a visible disabled state", float(select_disabled["opacity"]) < 1, select_disabled)
        page.evaluate("()=>{document.getElementById('lg3-power-mode').disabled=false}")

        page.evaluate("switchTab('tasks-notes')")
        page.wait_for_timeout(400)
        task_ring = focus_ring(page, ".task-card input.hdsfd-task-checkbox")
        check("task checkbox shows a visible focus-visible ring", task_ring and task_ring["fv"] and "2px" in task_ring["outline"], task_ring)
        page.mouse.move(2, 2)
        task_rest = control_style(".task-card input.hdsfd-task-checkbox")
        page.hover(".task-card input.hdsfd-task-checkbox")
        page.wait_for_timeout(180)
        task_hover = control_style(".task-card input.hdsfd-task-checkbox")
        check("task checkbox hover is visibly distinct", task_hover["bg"] != task_rest["bg"], {"rest": task_rest, "hover": task_hover})
        page.mouse.move(2, 2)
        page.evaluate("()=>{document.querySelector('.task-card input.hdsfd-task-checkbox').disabled=true}")
        page.wait_for_timeout(100)
        task_disabled = control_style(".task-card input.hdsfd-task-checkbox")
        check("task checkbox has a visible disabled state", float(task_disabled["opacity"]) < 1, task_disabled)
        page.evaluate("()=>{document.querySelector('.task-card input.hdsfd-task-checkbox').disabled=false}")
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(400)
        plus_ring = focus_ring(page, "#notes-workspace-panel .hdsfd-plus")
        check("notes quick-add button shows a visible focus-visible ring", plus_ring and plus_ring["fv"] and "2px" in plus_ring["outline"], plus_ring)

        page.evaluate("switchTab('tasks-notes')")
        page.wait_for_timeout(500)
        orbit = open_orbit(page)
        if orbit:
            check("orbit trigger expands aria-expanded", orbit["aria"] == "true", orbit)
            item_ring = focus_ring(page, "#hdsfd-orbit .hdsfd-orbit-item")
            check("orbit item shows a visible focus-visible ring", item_ring and item_ring["fv"] and "2px" in item_ring["outline"], item_ring)
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(400)
        badge = page.evaluate(
            """()=>{const e=document.getElementById('ai-context-badge'); const r=e.getBoundingClientRect(); return {w:r.width,h:r.height,role:e.getAttribute('role'),aria:e.getAttribute('aria-label'),text:e.innerText.trim()};}"""
        )
        check("AI context badge renders with a status role and accessible name", badge["w"] > 0 and badge["role"] == "status" and bool(badge["aria"]), badge)

        # ---------- themes, contrast, switch states ----------
        page.set_viewport_size({"width": 1280, "height": 900})
        theme_results = []
        for theme in THEMES:
            page.evaluate("(t)=>setTheme(t)", theme)
            page.evaluate("switchTab('settings')")
            page.wait_for_timeout(350)
            page.locator(".lg3-power-settings").scroll_into_view_if_needed()
            page.wait_for_timeout(150)
            select_border = border_ratio(page, "#lg3-power-mode")
            select_text = text_ratio(page, "#lg3-power-mode")
            switch_help = text_ratio(page, "#ai-context-help")
            switch_border = border_ratio(page, ".hdsfd-switch-track")
            page.evaluate("switchTab('tasks-notes')")
            page.wait_for_timeout(350)
            task_border = border_ratio(page, ".task-card input.hdsfd-task-checkbox")
            page.evaluate("switchTab('notes')")
            page.wait_for_timeout(350)
            badge_border = border_ratio(page, "#ai-context-badge")
            badge_text = text_ratio(page, "#ai-context-badge")
            row = {
                "theme": theme,
                "selectBorder": select_border[0] if select_border else None,
                "selectText": select_text[0] if select_text else None,
                "switchHelp": switch_help[0] if switch_help else None,
                "switchBorder": switch_border[0] if switch_border else None,
                "taskBorder": task_border[0] if task_border else None,
                "badgeBorder": badge_border[0] if badge_border else None,
                "badgeText": badge_text[0] if badge_text else None,
            }
            check(f"{theme} select boundary >=3:1", row["selectBorder"] and row["selectBorder"] >= 3, row)
            check(f"{theme} select text >=4.5:1", row["selectText"] and row["selectText"] >= 4.5, row)
            check(f"{theme} switch help text >=4.5:1", row["switchHelp"] and row["switchHelp"] >= 4.5, row)
            check(f"{theme} switch boundary >=3:1", row["switchBorder"] and row["switchBorder"] >= 3, row)
            check(f"{theme} task checkbox boundary >=3:1", row["taskBorder"] and row["taskBorder"] >= 3, row)
            check(f"{theme} badge boundary >=3:1", row["badgeBorder"] and row["badgeBorder"] >= 3, row)
            check(f"{theme} badge text >=4.5:1", row["badgeText"] and row["badgeText"] >= 4.5, row)
            theme_results.append(row)
        MEASURED["themes"] = theme_results
        page.evaluate("setTheme('midnight')")

        # checked / unchecked switch both keep a visible boundary and state
        page.evaluate("switchTab('settings')")
        page.wait_for_timeout(300)
        page.locator(".lg3-power-settings").scroll_into_view_if_needed()
        states = {}
        for state in ("checked", "unchecked"):
            value = page.evaluate("document.getElementById('ai-context-toggle').checked")
            if (state == "unchecked" and value) or (state == "checked" and not value):
                page.locator("#ai-context-toggle").click()
                page.wait_for_timeout(200)
            sampled = page.evaluate(
                """()=>{const i=document.getElementById('ai-context-toggle'),t=document.querySelector('.hdsfd-switch-track');
                const s=getComputedStyle(t),a=getComputedStyle(t,'::after'); return {checked:i.checked,border:s.borderColor,thumb:a.backgroundColor};}"""
            )
            border = border_ratio(page, ".hdsfd-switch-track")
            states[state] = {"checked": sampled["checked"], "border": border[0] if border else None, "thumb": sampled["thumb"]}
            check(f"switch {state} keeps a visible boundary", states[state]["checked"] == (state == "checked") and states[state]["border"] and states[state]["border"] >= 3, states[state])
        page.locator("#ai-context-toggle").click()
        page.wait_for_timeout(200)

        # OS light and dark preference are both evaluated; the application's
        # art direction is dark-only, so both should retain the same readable palette.
        page.evaluate("switchTab('settings')")
        page.wait_for_timeout(300)
        light_dark = {}
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            page.wait_for_timeout(250)
            select_border = border_ratio(page, "#lg3-power-mode")
            select_text = text_ratio(page, "#lg3-power-mode")
            overflow = page.evaluate("document.documentElement.scrollWidth-innerWidth")
            light_dark[scheme] = {"selectBorder": select_border[0] if select_border else None, "selectText": select_text[0] if select_text else None, "overflow": overflow}
            check(f"OS {scheme} preference has no overflow and readable select", overflow == 0 and select_text and select_text[0] >= 4.5 and select_border and select_border[0] >= 3, light_dark[scheme])
        MEASURED["lightDark"] = light_dark

        # ---------- notice reflow, Low Power state, theme switch with panel open ----------
        notice_results = {}
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.emulate_media(color_scheme="dark")
            page.evaluate("window.scrollTo(0,0); document.getElementById('content-area').scrollTop = 0; switchTab('notes')")
            page.wait_for_timeout(350)
            page.evaluate("try{sessionStorage.removeItem('hdsfd_low_power_notice')}catch(e){}")
            page.evaluate("window.hdsfdGlass.power.showNotice('Matrix notice reflow','')")
            page.wait_for_timeout(380)
            measured = page.evaluate(
                """()=>{const r=s=>{const e=document.querySelector(s); if(!e) return null; const b=e.getBoundingClientRect(); return [b.left,b.top,b.right,b.bottom];};
                return {notice:r('#lg3-low-power-notice'),header:r('header'),composer:r('#gemini-agent-input'),assistant:r('#gemini-assistant-panel'),nav:r('nav.fixed'),
                  buttons:[...document.querySelectorAll('#lg3-low-power-notice button')].map(e=>{const b=e.getBoundingClientRect();return [e.innerText.trim(),b.width,b.height];}),
                  role:document.getElementById('lg3-low-power-notice')?.getAttribute('role')};}"""
            )
            overlaps = []
            for key in ("header", "composer", "assistant", "nav"):
                if measured["notice"] and measured[key] and intersects(measured["notice"], measured[key]):
                    overlaps.append(key)
            small_buttons = [b for b in measured["buttons"] if b[1] < 44 or b[2] < 44]
            notice_results[width] = {"overlaps": overlaps, "buttons": measured["buttons"], "notice": measured["notice"]}
            check(f"{width}px Low Power notice does not cover header/composer/assistant/nav", not overlaps, measured)
            check(f"{width}px Low Power notice actions are 44px", not small_buttons, measured["buttons"])
            check(f"{width}px Low Power notice is a status", measured["role"] == "status", measured)
            page.evaluate("window.hdsfdGlass.power.hideNotice()")
            page.wait_for_timeout(300)
        MEASURED["notices"] = notice_results

        page.set_viewport_size({"width": 390, "height": 900})
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(350)
        page.evaluate("try{sessionStorage.removeItem('hdsfd_low_power_notice')}catch(e){}")
        page.evaluate("window.hdsfdGlass.power.setMode('on'); window.hdsfdGlass.power.showNotice('Low power measured','')")
        page.wait_for_timeout(450)
        low = page.evaluate(
            """()=>({low:document.body.classList.contains('lg3-low'),notice:!!document.getElementById('lg3-low-power-notice'),select:document.getElementById('lg3-power-mode')?.value})"""
        )
        check("Low Power on applies state, notice and selector value", low["low"] and low["notice"] and low["select"] == "on", low)
        page.locator("#lg3-low-power-notice [data-lg3-power-off]").click()
        page.wait_for_timeout(450)
        low_off = page.evaluate(
            """()=>({low:document.body.classList.contains('lg3-low'),notice:!!document.getElementById('lg3-low-power-notice'),select:document.getElementById('lg3-power-mode')?.value})"""
        )
        check("Low Power notice Turn off restores the off state", not low_off["low"] and not low_off["notice"] and low_off["select"] == "off", low_off)

        page.set_viewport_size({"width": 1280, "height": 900})
        page.evaluate("switchTab('notes'); setTheme('midnight')")
        page.wait_for_timeout(500)
        before = page.evaluate(
            """()=>({notes:(()=>{const r=document.getElementById('notes-workspace-panel').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),assist:(()=>{const r=document.getElementById('gemini-assistant-panel').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),count:document.querySelectorAll('#gemini-assistant-panel').length})"""
        )
        page.evaluate("setTheme('ocean')")
        page.wait_for_timeout(600)
        after = page.evaluate(
            """()=>({notes:(()=>{const r=document.getElementById('notes-workspace-panel').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),assist:(()=>{const r=document.getElementById('gemini-assistant-panel').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),count:document.querySelectorAll('#gemini-assistant-panel').length,theme:document.getElementById('app').className.includes('theme-ocean')})"""
        )
        check("theme switch with notes/assistant open keeps panel geometry and one panel", before == {k: after[k] for k in before} and after["theme"], {"before": before, "after": after})
        page.evaluate("setTheme('midnight')")

        MEASURED["orbits"] = orbit_results

        context.close()

        # ---------- forced colors ----------
        forced_context = new_context(browser, token, username, expires, forced=True)
        forced_page = forced_context.new_page()
        forced_page.goto(BASE, wait_until="domcontentloaded")
        forced_page.wait_for_timeout(2400)
        forced_page.evaluate("switchTab('settings')")
        forced_page.wait_for_timeout(350)
        forced_page.locator(".lg3-power-settings").scroll_into_view_if_needed()
        forced = forced_page.evaluate(
            """()=>{const i=document.getElementById('ai-context-toggle'),t=document.querySelector('.hdsfd-switch-track'),ts=getComputedStyle(t),a=getComputedStyle(t,'::after'),s=document.getElementById('lg3-power-mode'),ss=getComputedStyle(s);
            return {checked:i.checked,track:ts.backgroundColor,border:ts.borderColor,borderWidth:ts.borderWidth,thumb:a.backgroundColor,selectAppearance:ss.appearance,selectBg:ss.backgroundColor,selectBorder:ss.borderColor};}"""
        )
        checked_ratio = ratio(rgba(forced["thumb"])[:3], rgba(forced["track"])[:3])
        check("forced colors checked switch keeps a contrasting thumb", checked_ratio >= 3, {"ratio": checked_ratio, **forced})
        check("forced colors select restores a native menu indicator", forced["selectAppearance"] in ("auto", "menulist"), forced)
        forced_page.evaluate("document.getElementById('ai-context-toggle').click()")
        forced_page.wait_for_timeout(200)
        forced_unchecked = forced_page.evaluate(
            """()=>{const i=document.getElementById('ai-context-toggle'),t=document.querySelector('.hdsfd-switch-track'),ts=getComputedStyle(t),a=getComputedStyle(t,'::after');
            return {checked:i.checked,track:ts.backgroundColor,border:ts.borderColor,thumb:a.backgroundColor};}"""
        )
        unchecked_ratio = ratio(rgba(forced_unchecked["thumb"])[:3], rgba(forced_unchecked["track"])[:3])
        check("forced colors unchecked switch keeps a contrasting thumb", unchecked_ratio >= 3, {"ratio": unchecked_ratio, **forced_unchecked})
        check("forced colors switch has a 2px boundary", forced["borderWidth"] == "2px", forced)
        forced_page.evaluate("document.getElementById('ai-context-toggle').click()")
        forced_page.wait_for_timeout(150)
        forced_switch_ring = focus_ring(forced_page, "#ai-context-toggle")
        forced_track_ring = forced_page.evaluate("""()=>{const t=document.querySelector('.hdsfd-switch-track'),s=getComputedStyle(t);return {outline:s.outline};}""")
        check("forced colors privacy switch has a focus-visible ring", forced_switch_ring and forced_switch_ring["fv"] and forced_track_ring["outline"] != "none", {"input": forced_switch_ring, "track": forced_track_ring})
        forced_select_ring = focus_ring(forced_page, "#lg3-power-mode")
        check("forced colors Low Power selector has a focus-visible ring", forced_select_ring and forced_select_ring["fv"] and "2px" in forced_select_ring["outline"], forced_select_ring)

        forced_page.evaluate("switchTab('tasks-notes')")
        forced_page.wait_for_timeout(500)
        forced_page.fill("#gtask-title-input", "Forced matrix check")
        forced_page.locator("#gtask-title-input").press("Enter")
        forced_page.wait_for_timeout(700)
        forced_task = forced_page.evaluate(
            """()=>{const e=document.querySelector('.task-card input.hdsfd-task-checkbox'); if(!e) return null; const s=getComputedStyle(e); return {appearance:s.appearance,accent:s.accentColor,size:[e.getBoundingClientRect().width,e.getBoundingClientRect().height],aria:e.getAttribute('aria-label')};}"""
        )
        check("forced colors task checkbox keeps its native state and 22px size", forced_task and forced_task["appearance"] == "auto" and forced_task["size"] == [22, 22], forced_task)
        forced_task_ring = focus_ring(forced_page, ".task-card input.hdsfd-task-checkbox")
        check("forced colors task checkbox has a focus-visible ring", forced_task_ring and forced_task_ring["fv"] and "2px" in forced_task_ring["outline"], forced_task_ring)
        forced_page.evaluate("switchTab('notes')")
        forced_page.wait_for_timeout(400)
        forced_badge = forced_page.evaluate(
            """()=>{const e=document.getElementById('ai-context-badge'); const s=getComputedStyle(e),r=e.getBoundingClientRect(); return {size:[r.width,r.height],role:e.getAttribute('role'),aria:e.getAttribute('aria-label'),border:s.borderColor};}"""
        )
        check("forced colors AI badge remains visible with its role", forced_badge["size"][0] > 0 and forced_badge["role"] == "status", forced_badge)
        forced_context.close()

        browser.close()

    print("MEASURED " + json.dumps(MEASURED, default=str))
    print(f"RESULT {len(FAILS)} failures")
    if FAILS:
        print("FAILED: " + ", ".join(FAILS))
        sys.exit(1)


if __name__ == "__main__":
    main()
