#!/usr/bin/env python3
"""Live browser checks for the HDSFD mission.

Runs Chromium against the deployed site from a GitHub runner: mobile overflow,
AI-input placement above the nav, Settings glass brightness, password-account
theme parity, and real relay playback with no visible YouTube iframe.
"""

import io
import os
import sys
import time

import requests
from PIL import Image
from playwright.sync_api import sync_playwright

BASE = os.environ.get("HDSFD_LIVE_BASE", "https://hdsfd.pythonanywhere.com").rstrip("/")
FAILS = []
SUFFIX = str(int(time.time()))


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)
        # A GitHub annotation survives the very long install log, so a failed
        # live run can be diagnosed without downloading the whole transcript.
        print(f"::error title=Live browser check::{name} | {str(detail)[:220]}")


def sample(img, box, inset=14, size=22):
    x, y, w, h = box
    left = max(0, int(x + w - inset - size))
    top = max(0, int(y + inset))
    crop = img.crop((left, top, left + size, top + size)).resize((1, 1))
    return crop.getpixel((0, 0))[:3]


def mean_diff(a, b):
    return sum(abs(int(x) - int(y)) for x, y in zip(a, b)) / 3.0


def sample_region(img, left, top, size):
    crop = img.crop((int(left), int(top), int(left + size), int(top + size))).resize((1, 1))
    return crop.getpixel((0, 0))[:3]


def settings_glass_samples(img, outer_box, inner_box):
    """Compare the outer card and the inner glass at the same x.

    Sampling the outer card at a different x let the animated background
    gradient leak into the result, which made a flat inner layer look brighter.
    The outer card's padding directly above the inner card has the same backdrop
    at the same x, so this pair isolates the glass tint itself.
    """
    size = 10
    left = inner_box["x"] + 10
    outer = sample_region(img, left, inner_box["y"] - size - 4, size)
    inner = sample_region(img, left, inner_box["y"] + 10, size)
    return outer, inner


def login():
    username = "missionqa_ui_" + SUFFIX
    password = "MissionQA2026!"
    response = requests.post(
        BASE + "/api/auth/login",
        json={"username": username, "password": password},
        timeout=30,
    )
    data = response.json()
    return username, data.get("token"), data.get("expires_at")


def main():
    print("live base:", BASE)
    username, token, expires = login()
    check("password account for browser test", bool(token), username)

    with sync_playwright() as playwright:
        launch = {
            "headless": True,
            "args": ["--autoplay-policy=no-user-gesture-required", "--use-gl=swiftshader"],
        }
        if os.environ.get("PLAYWRIGHT_CHANNEL"):
            launch["channel"] = os.environ["PLAYWRIGHT_CHANNEL"]
        browser = playwright.chromium.launch(**launch)

        # ---------- desktop Settings glass ----------
        desktop = browser.new_context(
            viewport={"width": 1440, "height": 900}, device_scale_factor=1, service_workers="block"
        )
        page = desktop.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(4500)
        page.evaluate("switchTab('settings'); window.scrollTo(0, 0)")
        page.wait_for_timeout(3000)
        boxes = page.evaluate(
            """() => {
              const outer = document.querySelector('#tab-settings > .glass-card');
              const inner = document.querySelector('#tab-settings > .glass-card > .glass');
              const rect = el => { const r = el.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height}; };
              return { outer: rect(outer), inner: rect(inner), stage: getComputedStyle(outer).backdropFilter };
            }"""
        )
        shot = Image.open(io.BytesIO(page.screenshot()))
        outer_rgb, inner_rgb = settings_glass_samples(shot, boxes["outer"], boxes["inner"])
        check(
            "Settings inner glass is not brighter than its card",
            mean_diff(outer_rgb, inner_rgb) <= 12,
            {"outer": outer_rgb, "inner": inner_rgb, "diff": round(mean_diff(outer_rgb, inner_rgb), 1)},
        )
        check("Settings card still uses backdrop blur", "blur" in str(boxes["stage"]), boxes["stage"])
        desktop.close()

        # ---------- mobile widths ----------
        for width in (360, 390, 430):
            context = browser.new_context(
                viewport={"width": width, "height": 800},
                device_scale_factor=1,
                is_mobile=True,
                has_touch=True,
                service_workers="block",
            )
            page = context.new_page()
            page.goto(BASE, wait_until="domcontentloaded")
            page.wait_for_timeout(2800)
            for tab in ("focus", "tasks-notes", "notes", "settings"):
                page.evaluate(f"switchTab('{tab}')")
                page.wait_for_timeout(450)
                metrics = page.evaluate(
                    """() => ({vw: innerWidth, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth})"""
                )
                check(
                    f"{width}px {tab}: no horizontal overflow",
                    metrics["doc"] <= metrics["vw"] + 1 and metrics["body"] <= metrics["vw"] + 1,
                    metrics,
                )

            page.set_viewport_size({"width": width, "height": 450})
            page.evaluate("switchTab('notes')")
            page.wait_for_timeout(500)
            page.evaluate("document.getElementById('gemini-agent-input').focus()")
            page.wait_for_timeout(700)
            placement = page.evaluate(
                """() => {
                  const input = document.getElementById('gemini-agent-input').getBoundingClientRect();
                  const nav = document.querySelector('nav.fixed').getBoundingClientRect();
                  return {focused: document.activeElement && document.activeElement.id, input: [input.top, input.bottom], navTop: nav.top};
                }"""
            )
            check(
                f"{width}px: focused AI input stays above the bottom nav",
                placement["focused"] == "gemini-agent-input"
                and placement["input"][0] >= 0
                and placement["input"][1] <= placement["navTop"] + 1,
                placement,
            )

            page.set_viewport_size({"width": width, "height": 800})
            page.evaluate("switchTab('notes')")
            page.wait_for_timeout(400)
            send_box = page.locator("#gemini-agent-send-btn").bounding_box()
            check(
                f"{width}px: AI send target is at least 36px",
                bool(send_box) and send_box["width"] >= 36 and send_box["height"] >= 36,
                send_box,
            )
            page.evaluate("switchTab('settings')")
            page.wait_for_timeout(400)
            theme_box = page.locator(".theme-select-btn").first.bounding_box()
            check(
                f"{width}px: theme buttons are comfortably tappable",
                bool(theme_box) and theme_box["height"] >= 34,
                theme_box,
            )
            if width == 390:
                page.evaluate("switchTab('settings'); document.getElementById('tab-settings').scrollIntoView({block:'start'});")
                page.wait_for_timeout(700)
                mobile_boxes = page.evaluate(
                    """() => {
                      const outer = document.querySelector('#tab-settings > .glass-card');
                      const inner = document.querySelector('#tab-settings > .glass-card > .glass');
                      const rect = el => { const r = el.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height}; };
                      return {outer: rect(outer), inner: rect(inner)};
                    }"""
                )
                mobile_shot = Image.open(io.BytesIO(page.screenshot()))
                mobile_outer, mobile_inner = settings_glass_samples(
                    mobile_shot, mobile_boxes["outer"], mobile_boxes["inner"]
                )
                check(
                    "390px: Settings inner glass is not brighter than its card",
                    mean_diff(mobile_outer, mobile_inner) <= 12,
                    {"outer": mobile_outer, "inner": mobile_inner, "diff": round(mean_diff(mobile_outer, mobile_inner), 1)},
                )
            context.close()

        # ---------- guest music: the YouTube iframe stays invisible ----------
        guest = browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        )
        page = guest.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        page.evaluate("openMusicPlayer()")
        page.wait_for_timeout(500)
        page.evaluate("musicPlayItem({id:'dQw4w9WgXcQ', title:'Guest Track', channel:'Rick Astley', seconds:213}, true)")
        page.wait_for_timeout(4500)
        guest_embed = page.evaluate(
            """() => {
              const stage = document.getElementById('music-embed-stage');
              const host = document.getElementById('music-guest-host');
              const hostOpacity = parseFloat(getComputedStyle(host).opacity || '1');
              const frames = [...document.querySelectorAll('iframe')].filter(f => (f.src || '').includes('youtube'));
              return {engine: musicState.engine, stageHidden: stage.classList.contains('hidden'), hostOpacity,
                frames: frames.map(f => { const r = f.getBoundingClientRect(); const s = getComputedStyle(f);
                  return {inHiddenHost: !!f.closest('#music-guest-host'), visible: r.width > 2 && r.height > 2 && r.bottom > 0 && r.top < innerHeight && s.opacity > 0.05 && hostOpacity > 0.05}; })};
            }"""
        )
        check(
            "guest tier uses only the fully invisible embed host",
            guest_embed["engine"] == "youtube"
            and guest_embed["stageHidden"]
            and guest_embed["hostOpacity"] == 0
            and all(f["inHiddenHost"] for f in guest_embed["frames"])
            and not any(f["visible"] for f in guest_embed["frames"]),
            guest_embed,
        )
        guest.close()

        # ---------- notes touch scroll at 390px ----------
        context = browser.new_context(
            viewport={"width": 390, "height": 800},
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            service_workers="block",
        )
        page = context.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2600)
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(600)
        seeded = page.evaluate(
            """() => {
              const owner = currentOwnerKey();
              allData = allData.filter(item => item.type !== 'note' || !String(item.id).startsWith('qa_note_'));
              for (let i = 0; i < 12; i += 1) {
                allData.push({
                  id: 'qa_note_' + i, type: 'note', title: 'QA note ' + i, content: 'Scroll test ' + i,
                  color: 'yellow', tab: 'notes', width: 160, height: 160, rotation: 0,
                  xPct: 4 + (i % 3) * 30, yPct: 4 + Math.floor(i / 3) * 24,
                  drawMode: false, paths: [], created_at: new Date().toISOString(), username: owner
                });
              }
              localStorage.setItem('hdsfd_data_' + owner, JSON.stringify(allData));
              renderPhysicsPostIts();
              return allData.filter(item => item.type === 'note' && String(item.id).startsWith('qa_note_')).length;
            }"""
        )
        page.wait_for_timeout(700)
        note_box = page.locator("#note-card-qa_note_0").bounding_box()
        arena_before = page.evaluate("document.querySelector('#notes-canvas-arena > div').scrollTop")
        if note_box:
            cdp = context.new_cdp_session(page)
            x = note_box["x"] + note_box["width"] / 2
            y = note_box["y"] + note_box["height"] / 2
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            for step in range(1, 9):
                cdp.send(
                    "Input.dispatchTouchEvent",
                    {"type": "touchMove", "touchPoints": [{"x": x, "y": y - step * 14}]},
                )
                page.wait_for_timeout(30)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_timeout(500)
        arena_after = page.evaluate("document.querySelector('#notes-canvas-arena > div').scrollTop")
        check(
            "390px: a touch gesture starting on a note scrolls the board",
            bool(note_box) and seeded >= 8 and arena_after > arena_before + 20,
            {"notes": seeded, "before": arena_before, "after": arena_after},
        )
        context.close()

        # ---------- password account: themes and music ----------
        context = browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        )
        context.add_init_script(
            f"""localStorage.setItem('hdsfd_auth_token', {token!r});
                localStorage.setItem('hdsfd_auth_user', {username!r});
                localStorage.setItem('hdsfd_auth_expires', {expires!r});"""
        )
        page = context.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        check("password session is active in the browser", page.evaluate("hdsfdSessionUser()") == username)
        page.evaluate("setTheme('cyber')")
        page.wait_for_timeout(500)
        theme = page.evaluate(
            """() => ({app: document.getElementById('app').className, saved: localStorage.getItem('hdsfd_theme'), badge: document.getElementById('current-theme-badge').textContent})"""
        )
        check(
            "password account can switch to a premium theme",
            "theme-cyber" in theme["app"] and theme["saved"] == "cyber" and theme["badge"] == "Cyber",
            theme,
        )
        page.evaluate("updateShopCardsUI()")
        shop = page.evaluate("document.getElementById('buy-theme-btn').textContent.trim()")
        check("password account does not see a 'Sign in' shop gate", "sign in" not in shop.lower(), shop)
        parity = page.evaluate(
            """() => ({header: document.getElementById('google-badge-text').textContent.trim(), ai: document.getElementById('gemini-user-email-text').textContent.trim(), drive: document.getElementById('settings-gdrive-badge').textContent.trim()}) """
        )
        check(
            "password account is not labeled Guest in the header or Drive badge",
            "guest" not in parity["header"].lower() and "guest" not in parity["drive"].lower(),
            parity,
        )
        check("AI identity badge shows the password user", username in parity["ai"], parity)

        page.evaluate("openMusicPlayer()")
        page.wait_for_timeout(600)
        page.evaluate(
            """musicPlayItem({id:'dQw4w9WgXcQ', title:'Track A', channel:'Rick Astley', seconds:213,
                              thumbnail:'https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg'}, true)"""
        )
        playing = None
        for _ in range(12):
            page.wait_for_timeout(1500)
            playing = page.evaluate(
                """() => { const a = document.getElementById('music-audio'); return {engine: musicState.engine, resolving: musicState.resolving, paused: a ? a.paused : null, t: a ? a.currentTime : 0, playing: musicIsPlaying()}; }"""
            )
            if playing["engine"] == "audio" and playing["playing"] and playing["t"] > 1:
                break
        check(
            "live relay audio plays for a password session",
            bool(playing) and playing["engine"] == "audio" and playing["playing"] and playing["t"] > 1,
            playing,
        )

        hidden = page.evaluate(
            """() => {
              const stage = document.getElementById('music-embed-stage');
              const host = document.getElementById('music-guest-host');
              const hostOpacity = parseFloat(getComputedStyle(host).opacity || '1');
              const frames = [...document.querySelectorAll('iframe')].filter(f => (f.src || '').includes('youtube'));
              return {
                stageHidden: stage.classList.contains('hidden'), fallback: !document.getElementById('music-embed-fallback').classList.contains('hidden'),
                hostOpacity, hostPointer: getComputedStyle(host).pointerEvents, playing: isYTPlaying,
                frames: frames.map(f => { const r = f.getBoundingClientRect(); const s = getComputedStyle(f);
                  return {w: Math.round(r.width), h: Math.round(r.height), opacity: s.opacity, inHiddenHost: !!f.closest('#music-guest-host'), visible: r.width > 2 && r.height > 2 && r.bottom > 0 && r.top < innerHeight && s.opacity > 0.05 && hostOpacity > 0.05}; })
              };
            }"""
        )
        check(
            "normal playback shows no visible YouTube embed",
            hidden["stageHidden"] and not any(f["visible"] for f in hidden["frames"]),
            hidden,
        )

        page.evaluate("musicSetVolume(35)")
        page.wait_for_timeout(350)
        volume = page.evaluate(
            """() => { const a = document.getElementById('music-audio'); return {vol: a.volume, label: document.getElementById('music-volume-label').textContent.trim(), slider: document.getElementById('music-volume').value}; }"""
        )
        check(
            "volume control changes live audio",
            abs(volume["vol"] - 0.35) < 0.02 and volume["label"] == "35%" and volume["slider"] == "35",
            volume,
        )
        page.evaluate("musicSetVolume(70)")
        page.wait_for_timeout(250)

        before = page.evaluate("document.getElementById('music-audio').currentTime")
        page.evaluate("musicToggle()")
        page.wait_for_timeout(900)
        paused = page.evaluate("document.getElementById('music-audio').paused")
        page.evaluate("musicToggle()")
        page.wait_for_timeout(1200)
        resumed = page.evaluate(
            "() => { const a = document.getElementById('music-audio'); return {paused: a.paused, advanced: a.currentTime - "
            + str(before)
            + "}; }"
        )
        check("music pause/resume works live", paused is True and resumed["paused"] is False and resumed["advanced"] > 1, resumed)

        page.evaluate("closeMusicPlayer()")
        closed_before = page.evaluate("document.getElementById('music-audio').currentTime")
        page.wait_for_timeout(2200)
        closed_after = page.evaluate("document.getElementById('music-audio').currentTime")
        check("music keeps playing when the panel is closed", closed_after > closed_before + 1, {"before": closed_before, "after": closed_after})

        # Controlled next/previous through the real player buttons. These are user
        # gestures, so a relay miss can still start the hidden embed in a headless run.
        page.evaluate("openMusicPlayer()")
        page.wait_for_timeout(500)
        page.evaluate(
            """() => {
              musicState.queue = [
                {id:'dQw4w9WgXcQ', title:'Track A', channel:'A', seconds:213},
                {id:'dQw4w9WgXcQ', title:'Track A again', channel:'A', seconds:213}
              ];
              musicState.index = 0;
            }"""
        )
        page.locator('button.music-ctrl[aria-label="Next track"]').click()
        next_state = None
        for _ in range(10):
            page.wait_for_timeout(1500)
            next_state = page.evaluate(
                "() => { const a = document.getElementById('music-audio'); return {cur: musicState.current && musicState.current.id, idx: musicState.index, engine: musicState.engine, t: a.currentTime, playing: musicIsPlaying(), resolving: musicState.resolving}; }"
            )
            if next_state["playing"] and next_state["t"] > 1:
                break
        check(
            "next button advances and starts live",
            bool(next_state) and next_state["idx"] == 1 and next_state["cur"] == "dQw4w9WgXcQ" and next_state["playing"],
            next_state,
        )
        page.locator('button.music-ctrl[aria-label="Previous track"]').click()
        prev_state = None
        for _ in range(10):
            page.wait_for_timeout(1500)
            prev_state = page.evaluate(
                "() => { const a = document.getElementById('music-audio'); return {cur: musicState.current && musicState.current.id, idx: musicState.index, engine: musicState.engine, t: a.currentTime, playing: musicIsPlaying(), resolving: musicState.resolving}; }"
            )
            if prev_state["playing"] and prev_state["t"] > 1:
                break
        check(
            "previous button returns and starts live",
            bool(prev_state) and prev_state["idx"] == 0 and prev_state["cur"] == "dQw4w9WgXcQ" and prev_state["playing"],
            prev_state,
        )

        page.evaluate("musicPlayItem({id:'aaaaaaaaaaa', title:'Dead Track', channel:'X', seconds:200}, true)")
        dead_state = None
        for _ in range(12):
            page.wait_for_timeout(1800)
            dead_state = page.evaluate(
                "() => ({engine: musicState.engine, resolving: musicState.resolving, playing: musicIsPlaying(), fb: !document.getElementById('music-embed-fallback').classList.contains('hidden')})"
            )
            if not dead_state["resolving"]:
                break
        page.wait_for_timeout(7500)
        dead_hidden = page.evaluate(
            """() => {
              const stage = document.getElementById('music-embed-stage');
              const host = document.getElementById('music-guest-host');
              const hostOpacity = parseFloat(getComputedStyle(host).opacity || '1');
              const frames = [...document.querySelectorAll('iframe')].filter(f => (f.src || '').includes('youtube'));
              return {stageHidden: stage.classList.contains('hidden'), fallback: !document.getElementById('music-embed-fallback').classList.contains('hidden'),
                hostOpacity, hostPointer: getComputedStyle(host).pointerEvents, playing: isYTPlaying,
                frames: frames.map(f => { const r = f.getBoundingClientRect(); const s = getComputedStyle(f);
                  return {w: Math.round(r.width), h: Math.round(r.height), opacity: s.opacity, inHiddenHost: !!f.closest('#music-guest-host'), visible: r.width > 2 && r.height > 2 && r.bottom > 0 && r.top < innerHeight && s.opacity > 0.05 && hostOpacity > 0.05}; })};
            }"""
        )
        check(
            "dead track falls back with a clear message and no visible embed",
            bool(dead_state)
            and not dead_state["resolving"]
            and dead_hidden["stageHidden"]
            and dead_hidden["fallback"]
            and dead_hidden["hostOpacity"] == 0
            and all(f["inHiddenHost"] for f in dead_hidden["frames"])
            and not any(f["visible"] for f in dead_hidden["frames"]),
            {"state": dead_state, "embed": dead_hidden},
        )

        context.close()
        browser.close()

    print("\n%d checks failed" % len(FAILS))
    if FAILS:
        for name in FAILS:
            print(" -", name)
        return 1
    print("all live browser checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
