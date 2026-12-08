#!/usr/bin/env python3
"""Live product regression checks for the features protected by the glass mission.

This is deliberately separate from the glass-material sweep. It signs in a
throwaway account, then exercises the timer, task creation/completion/deletion,
a sticky note, the School Connect CSV import, a shop purchase, Settings and the
Google-sign-in entry point. It also measures text contrast over the real rendered
backdrop and records a CPU-throttled phone frame sample.

Run it against the live site after a deploy:
    python scripts/live_regression_test.py
"""

import math
import os
import re
import sys
import tempfile
import time

import requests
from PIL import Image
from playwright.sync_api import sync_playwright

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = os.environ.get("HDSFD_LIVE_BASE", "https://hdsfd.pythonanywhere.com").rstrip("/")
SUFFIX = str(int(time.time()))
FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)
        print(f"::error title=Live regression check::{name} | {str(detail)[:240]}")


def login():
    username = "missionqa_reg_" + SUFFIX
    response = requests.post(
        BASE + "/api/auth/login",
        json={"username": username, "password": "MissionQA2026!"},
        timeout=30,
    )
    data = response.json()
    return username, data.get("token"), data.get("expires_at")


def parse_color(value):
    match = re.match(r"rgba?\(([^)]+)\)", str(value or ""))
    if not match:
        return (255, 255, 255, 1.0)
    parts = [float(p.strip()) for p in match.group(1).split(",")]
    alpha = parts[3] if len(parts) > 3 else 1.0
    return (parts[0], parts[1], parts[2], alpha)


def luminance(rgb):
    channels = []
    for value in rgb[:3]:
        channel = value / 255.0
        channels.append(channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(fg, bg):
    a = luminance(fg)
    b = luminance(bg)
    light, dark = max(a, b), min(a, b)
    return (light + 0.05) / (dark + 0.05)


def composite(fg, bg):
    alpha = max(0.0, min(1.0, fg[3]))
    return tuple(fg[i] * alpha + bg[i] * (1 - alpha) for i in range(3))


def text_candidates(page):
    return page.evaluate(
        """() => {
          const root = document.querySelector('.tab-content:not(.hidden)') || document.querySelector('#tab-focus');
          if (!root) return [];
          // Only sample text that is not under the fixed dock; pixels there are
          // dock labels, not the glass the text is meant to sit on.
          const dock = document.querySelector('nav');
          const limit = dock ? Math.min(innerHeight, dock.getBoundingClientRect().top - 4) : innerHeight;
          const nodes = [...root.querySelectorAll('h1,h2,h3,p')];
          const stamp = String(Date.now()) + '_' + Math.random().toString(36).slice(2, 6);
          return nodes.map((el, index) => {
            const text = (el.innerText || '').trim().replace(/\\s+/g, ' ');
            const rect = el.getBoundingClientRect();
            const style = getComputedStyle(el);
            const key = stamp + '_' + index;
            el.dataset.lg3Read = key;
            return {key, text, color: style.color, size: parseFloat(style.fontSize) || 0,
                    weight: style.fontWeight, rect: [rect.x, rect.y, rect.width, rect.height]};
          }).filter(n => n.text.length >= 8 && n.rect[2] >= 40 && n.rect[3] >= 14
            && n.rect[1] >= 0 && n.rect[1] + n.rect[3] <= limit
            && n.rect[0] >= 0 && n.rect[0] + n.rect[2] <= innerWidth)
            .sort((a, b) => b.size - a.size)
            .slice(0, 8);
        }"""
    )


def readability_check(page, label):
    readings = []
    for candidate in text_candidates(page):
        color = parse_color(candidate["color"])
        if color[3] < 0.2:
            continue
        rect = candidate["rect"]
        clip = {"x": rect[0], "y": rect[1], "width": rect[2], "height": rect[3]}
        hidden = page.evaluate(
            """(key) => {
              const el = document.querySelector('[data-lg3-read="' + key + '"]');
              if (!el) return false;
              el.dataset.lg3ReadColor = el.style.color;
              el.dataset.lg3ReadFill = el.style.webkitTextFillColor;
              el.style.setProperty('color', 'transparent', 'important');
              el.style.setProperty('-webkit-text-fill-color', 'transparent', 'important');
              el.style.setProperty('text-shadow', 'none', 'important');
              el.style.visibility = 'hidden';
              return getComputedStyle(el).visibility === 'hidden';
            }""",
            candidate["key"],
        )
        page.wait_for_timeout(80)
        try:
            shot = page.screenshot(clip=clip, animations="disabled")
        finally:
            page.evaluate(
                """(key) => {
                  const el = document.querySelector('[data-lg3-read="' + key + '"]');
                  if (!el) return;
                  el.style.removeProperty('color');
                  el.style.removeProperty('-webkit-text-fill-color');
                  el.style.removeProperty('text-shadow');
                  el.style.visibility = '';
                }""",
                candidate["key"],
            )
        if not hidden:
            continue
        image = Image.open(__import__("io").BytesIO(shot)).convert("RGB")
        width, height = image.size
        luminances = []
        step_x = max(1, width // 48)
        step_y = max(1, height // 24)
        for y in range(step_y, height, step_y):
            for x in range(step_x, width, step_x):
                luminances.append(luminance(image.getpixel((x, y))))
        if not luminances:
            continue
        luminances.sort()
        # Use the bright edge of the panel as the conservative background: text
        # has to stay readable over the scenery, not only over its dark centre.
        bright = luminances[int(len(luminances) * 0.9)]
        bg = tuple(int((bright ** (1 / 2.4)) * 255) for _ in range(3))
        ratio = contrast(composite(color, bg), bg)
        large = candidate["size"] >= 24 or (
            candidate["size"] >= 18.66 and str(candidate["weight"]) in ("600", "700", "800", "900", "bold")
        )
        readings.append({
            "text": candidate["text"][:42],
            "size": round(candidate["size"], 1),
            "large": large,
            "ratio": round(ratio, 2),
        })
        if len(readings) >= 3:
            break
    passing = [r for r in readings if r["ratio"] >= (3.0 if r["large"] else 4.5)]
    check(
        f"{label}: visible text stays readable over the rendered glass",
        bool(readings) and len(passing) == len(readings),
        readings,
    )


def performance_sample(page):
    try:
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    except Exception as error:  # pragma: no cover - CDP is optional outside Chromium
        print("PERF_CDP_UNAVAILABLE", error)
    sample = page.evaluate(
        """() => new Promise(resolve => {
          let frames = 0;
          const start = performance.now();
          const tick = () => {
            frames += 1;
            if (performance.now() - start < 2200) requestAnimationFrame(tick);
            else resolve({frames, seconds: (performance.now() - start) / 1000});
          };
          requestAnimationFrame(tick);
        })"""
    )
    fps = round(sample["frames"] / max(0.1, sample["seconds"]), 1)
    print("PERF_CPU_THROTTLED_390", {"fps": fps, "frames": sample["frames"], "seconds": round(sample["seconds"], 2)})
    check("CPU-throttled 390px produces a usable frame sample", sample["frames"] > 0, {"fps": fps})
    return fps


def main():
    print("live base:", BASE)
    username, token, expires = login()
    check("throwaway password account signs in", bool(token), username)
    if not token:
        return finish()

    csv_path = None
    try:
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="")
        handle.write("title,course,due_date,description\n")
        handle.write(f"Regression Import {SUFFIX},QA,2027-01-15,Imported by the live regression suite\n")
        handle.close()
        csv_path = handle.name

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--use-gl=swiftshader"])
            context = browser.new_context(
                viewport={"width": 1440, "height": 900}, device_scale_factor=1, service_workers="block"
            )
            context.add_init_script(
                f"localStorage.setItem('hdsfd_auth_token', {token!r});"
                f"localStorage.setItem('hdsfd_auth_user', {username!r});"
                f"localStorage.setItem('hdsfd_auth_expires', {expires!r});"
                "localStorage.setItem('hdsfd_low_power_mode', 'off');"
            )
            page = context.new_page()
            page.goto(BASE, wait_until="domcontentloaded")
            page.wait_for_timeout(3500)

            check("password session is active in the browser", page.evaluate(f"hdsfdSessionUser() === {username!r}"), page.evaluate("hdsfdSessionUser()"))

            # ---- timer ----
            page.evaluate("switchTab('focus')")
            page.wait_for_timeout(400)
            page.evaluate("setPomoPreset(5); startTimer()")
            page.wait_for_timeout(2300)
            timer = page.evaluate(
                """() => ({running: !!pomoTimerId, remaining: pomoRemainingSeconds, duration: pomoDurationSeconds})"""
            )
            check(
                "focus timer starts and counts down",
                timer["running"] and timer["remaining"] < timer["duration"] and timer["duration"] == 300,
                timer,
            )
            page.evaluate("pauseTimer()")
            page.wait_for_timeout(250)
            check("focus timer pauses", page.evaluate("!pomoTimerId"))

            # ---- task create / complete / delete ----
            title = "Regression task " + SUFFIX
            page.evaluate("switchTab('tasks-notes')")
            page.wait_for_timeout(500)
            page.fill("#gtask-title-input", title)
            page.click("button[onclick='saveComprehensiveTask()']")
            page.wait_for_timeout(900)
            task = page.evaluate(
                "(title) => { const t = allData.find(d => d.type === 'task' && d.title === title); return t ? {id: t.id, completed: t.completed} : null; }",
                title,
            )
            check("task creation persists and renders", bool(task) and title in page.inner_text("body"), task)
            if task:
                page.evaluate(
                    """(id) => {
                      const t = allData.find(d => d.id === id);
                      t.subtasks = [{title: 'Regression subtask', completed: false}];
                      expandedSubtasksMap[id] = true;
                      renderDirectGTasks();
                    }""",
                    task["id"],
                )
                page.wait_for_timeout(400)
                checkboxes = page.evaluate(
                    """(id) => {
                      const top = document.querySelector(`.task-card input.hdsfd-task-checkbox[onchange*="${id}"]`);
                      if (!top) return null;
                      const card = top.closest('.task-card');
                      const subs = [...card.querySelectorAll('input[type="checkbox"]')].filter(input => input !== top);
                      return {top: top.getBoundingClientRect().width, subtasks: subs.map(input => input.getBoundingClientRect().width)};
                    }""",
                    task["id"],
                )
                check(
                    "subtask checkboxes keep their compact size",
                    bool(checkboxes) and checkboxes["top"] >= 20 and len(checkboxes["subtasks"]) == 1
                    and all(10 <= width <= 14 for width in checkboxes["subtasks"]),
                    checkboxes,
                )
                before = page.evaluate("getUserCoinsBalance()")
                page.evaluate("(id) => toggleTaskState(id)", task["id"])
                page.wait_for_timeout(500)
                completed = page.evaluate("(id) => allData.find(d => d.id === id)?.completed", task["id"])
                after = page.evaluate("getUserCoinsBalance()")
                check("task completion toggles state and awards coins", completed is True and after > before, {"before": before, "after": after})
                page.evaluate("(id) => deleteData(id)", task["id"])
                page.wait_for_timeout(900)
                remains = page.evaluate("(id) => allData.some(d => d.id === id)", task["id"])
                check("task deletion removes it from the workspace", not remains)

            # ---- notes ----
            page.evaluate("switchTab('notes'); addPostItNote()")
            page.wait_for_timeout(900)
            note = page.evaluate(
                "() => { const n = allData.filter(d => d.type === 'note').slice(-1)[0]; return n ? {id: n.id, color: n.color} : null; }"
            )
            check("sticky note creation persists", bool(note), note)
            if note:
                page.evaluate("(id) => debounceUpdateNoteText(id, 'Regression note body')", note["id"])
                page.wait_for_timeout(900)
                content = page.evaluate("(id) => allData.find(d => d.id === id)?.content", note["id"])
                check("sticky note text saves", content == "Regression note body", content)
                page.evaluate("(id) => updatePostItColor(id, 'pink')", note["id"])
                page.wait_for_timeout(400)
                color = page.evaluate("(id) => allData.find(d => d.id === id)?.color", note["id"])
                check("sticky note recolours", color == "pink", color)
                page.evaluate("(id) => deleteData(id)", note["id"])
                page.wait_for_timeout(700)
                check("sticky note deletion removes it", not page.evaluate("(id) => allData.some(d => d.id === id)", note["id"]))

            # ---- School Connect CSV import ----
            page.evaluate("switchTab('settings')")
            page.wait_for_timeout(700)
            page.set_input_files("#school-import-file", csv_path)
            page.click("button[onclick='schoolImportFile()']")
            import_state = None
            for _ in range(12):
                page.wait_for_timeout(500)
                import_state = page.inner_text("#school-import-result")
                if "imported" in import_state.lower() or "already" in import_state.lower() or "failed" in import_state.lower():
                    break
            check(
                "School Connect CSV import completes",
                bool(import_state) and ("imported" in import_state.lower() or "already" in import_state.lower())
                and "failed" not in import_state.lower(),
                import_state,
            )

            # ---- shop purchase ----
            page.evaluate("switchTab('settings')")
            page.wait_for_timeout(600)
            page.evaluate("awardActivityCoins(200, '')")
            tier_before = page.evaluate("getFertileDewTier()")
            page.click("#buy-dew-btn")
            page.wait_for_timeout(500)
            tier_after = page.evaluate("getFertileDewTier()")
            check("shop purchase updates the owned tier", tier_after == tier_before + 1, {"before": tier_before, "after": tier_after})

            # ---- Settings save + privacy toggle ----
            page.fill("#settings-name-input", "Regression QA")
            page.click("#settings-name-save-btn")
            page.wait_for_timeout(300)
            saved_name = page.evaluate("localStorage.getItem('hdsfd_user_name')")
            check("Settings display name saves", saved_name == "Regression QA", saved_name)
            page.evaluate("setAIContext(false)")
            check(
                "AI privacy opt-out is written",
                page.evaluate("localStorage.getItem('hdsfd_ai_context')") == "off",
                page.evaluate("localStorage.getItem('hdsfd_ai_context')"),
            )
            page.evaluate("setAIContext(true)")

            # ---- Google sign-in entry point ----
            opened = page.evaluate(
                """() => {
                  let url = null;
                  const original = window.open;
                  window.open = (next) => { url = next; return null; };
                  connectGoogleAccount();
                  window.open = original;
                  return url;
                }"""
            )
            check("Google sign-in entry point targets the OAuth route", bool(opened) and "/gdrive/auth" in str(opened), opened)

            # ---- quick-add integration ----
            page.evaluate("switchTab('tasks-notes')")
            page.wait_for_timeout(400)
            quickadd = page.evaluate(
                """() => ({
                  orbit: !!document.querySelector('.hdsfd-orbit:not(.hidden)'),
                  rails: [...document.querySelectorAll('.hdsfd-plus-rail')]
                    .filter(el => getComputedStyle(el).display !== 'none').length
                })"""
            )
            check("desktop Tasks never stacks two quick-add controls", not (quickadd["orbit"] and quickadd["rails"] > 0), quickadd)

            # ---- readability and phone performance ----
            # The purchase/name toasts overlap the top of the focus page at
            # phone width; close them before sampling the glass behind text.
            page.evaluate("document.querySelectorAll('.hdsfd-toast').forEach(node => node.remove())")
            page.evaluate("switchTab('focus')")
            page.wait_for_timeout(700)
            readability_check(page, "1440px")
            page.set_viewport_size({"width": 390, "height": 844})
            # The shop/toast checks above can leave the page scrolled past the
            # focus panels; sample the same top-of-page glass the user sees.
            page.evaluate("window.scrollTo(0,0); document.getElementById('content-area').scrollTop = 0")
            page.wait_for_timeout(900)
            focus_order = page.evaluate(
                """() => [...document.querySelectorAll('#focus-panel-grid > div')]
                  .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
                  .map(el => el.innerText.slice(0, 40))"""
            )
            focus_dom = page.evaluate("[...document.querySelectorAll('#focus-panel-grid > div')].map(el => el.id)")
            check(
                "390px: the focus timer is first in both DOM and visual order",
                bool(focus_order) and bool(focus_dom) and focus_dom[0] == "focus-timer-panel"
                and "FOCUS SESSION" in focus_order[0],
                {"dom": focus_dom, "visual": focus_order[0] if focus_order else ""},
            )
            readability_check(page, "390px")
            performance_sample(page)

            # ---- notification placement ----
            page.set_viewport_size({"width": 1440, "height": 900})
            page.evaluate("switchTab('notes')")
            page.wait_for_timeout(300)
            page.evaluate("window.hdsfdGlassPower.setMode('auto'); window.hdsfdGlassPower.autoTrigger('Regression notice placement check.')")
            page.wait_for_timeout(400)
            notice_rect = page.evaluate(
                """() => {
                  const notice = document.getElementById('lg3-low-power-notice');
                  const input = document.getElementById('gemini-agent-input');
                  if (!notice || !input) return null;
                  const n = notice.getBoundingClientRect(), i = input.getBoundingClientRect();
                  return {shown: notice.classList.contains('is-shown'), n: [n.left, n.top, n.right, n.bottom], i: [i.left, i.top, i.right, i.bottom]};
                }"""
            )
            clear = bool(notice_rect) and (
                notice_rect["n"][2] <= notice_rect["i"][0] or notice_rect["n"][0] >= notice_rect["i"][2]
                or notice_rect["n"][3] <= notice_rect["i"][1] or notice_rect["n"][1] >= notice_rect["i"][3]
            )
            check("Low Power notice stays clear of the assistant composer", bool(notice_rect) and notice_rect["shown"] and clear, notice_rect)
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(500)
            page.locator("#gemini-agent-input").scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            mobile_notice = page.evaluate(
                """() => {
                  const notice = document.getElementById('lg3-low-power-notice');
                  const input = document.getElementById('gemini-agent-input');
                  if (!notice || !input) return null;
                  const n = notice.getBoundingClientRect(), i = input.getBoundingClientRect();
                  return {shown: notice.classList.contains('is-shown'), n: [n.left, n.top, n.right, n.bottom], i: [i.left, i.top, i.right, i.bottom]};
                }"""
            )
            mobile_clear = bool(mobile_notice) and (
                mobile_notice["n"][2] <= mobile_notice["i"][0] or mobile_notice["n"][0] >= mobile_notice["i"][2]
                or mobile_notice["n"][3] <= mobile_notice["i"][1] or mobile_notice["n"][1] >= mobile_notice["i"][3]
            )
            check("390px: Low Power notice stays clear of the assistant composer", bool(mobile_notice) and mobile_notice["shown"] and mobile_clear, mobile_notice)
            page.evaluate("window.hdsfdGlassPower.setMode('off')")
            context.close()
            browser.close()
    finally:
        if csv_path:
            try:
                os.unlink(csv_path)
            except OSError:
                pass

    return finish()


def finish():
    print("\n%d checks failed" % len(FAILS))
    if FAILS:
        for name in FAILS:
            print(" -", name)
        return 1
    print("all live regression checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
