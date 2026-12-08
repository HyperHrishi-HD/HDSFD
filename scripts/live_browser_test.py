#!/usr/bin/env python3
"""Live browser checks for the HDSFD mission.

Runs Chromium against the deployed site from a GitHub runner: v3 glass coverage,
main-scroll redraw and idle sleep, Low Power Mode triggers and persistence, all
eight themes, mobile overflow, AI-input placement, password-account parity, and
real relay playback with no visible YouTube iframe.
"""

import os
import sys
import time

import requests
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


HEALTHY_BATTERY = (
    "Object.defineProperty(navigator, 'getBattery', {configurable: true, value: () => "
    "Promise.resolve({charging: true, level: 0.92, addEventListener() {}, removeEventListener() {}})});"
)


def healthy(context):
    """Keep trigger tests deterministic; the battery test supplies its own."""
    context.add_init_script(HEALTHY_BATTERY)
    return context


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
        desktop = healthy(browser.new_context(
            viewport={"width": 1440, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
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
              const surfaces = [...document.querySelectorAll('.glass, .glass-card, .glass-panel, .glass-modal, .music-shell')];
              const controls = [...document.querySelectorAll('button, input:not([type="range"]):not([type="checkbox"]):not([type="radio"]):not([type="hidden"]):not([type="file"]):not([type="color"]), select, textarea, input[type="range"]')];
              return {
                outer: rect(outer), inner: rect(inner), stage: getComputedStyle(outer).backdropFilter,
                rim: getComputedStyle(outer).boxShadow,
                metrics: window.hdsfdGlass ? window.hdsfdGlass.metrics() : null,
                coverage: {
                  count: surfaces.length,
                  unenhanced: surfaces.filter(el => !el.classList.contains('lg3-surface')).length,
                  blurred: surfaces.filter(el => getComputedStyle(el).backdropFilter !== 'none').length,
                  old: document.querySelectorAll('.hdsfd-liquid, .ql-content').length,
                  canvas: !!document.getElementById('lg3-main-canvas'),
                  outerEngine: outer.classList.contains('lg3-webgl'),
                  innerEngine: inner.classList.contains('lg3-css'),
                  controls: controls.length,
                  controlsUnstyled: controls.filter(el => !el.classList.contains('lg3-control')).length
                }
              };
            }"""
        )
        check(
            "Settings card is rendered by the Liquid Glass v3 engine",
            bool(boxes["metrics"]) and boxes["metrics"].get("webgl") is True
            and boxes["coverage"]["outerEngine"] and boxes["coverage"]["canvas"],
            {"metrics": boxes["metrics"], "coverage": boxes["coverage"]},
        )
        check("Settings card has no stacked backdrop-filter", boxes["stage"] == "none", boxes["stage"])
        check(
            "every glass surface uses the v3 family without old wrappers",
            boxes["coverage"]["count"] > 0 and boxes["coverage"]["unenhanced"] == 0
            and boxes["coverage"]["blurred"] == 0 and boxes["coverage"]["old"] == 0,
            boxes["coverage"],
        )
        check(
            "every interactive control joins the v3 control family",
            boxes["coverage"]["controls"] > 0 and boxes["coverage"]["controlsUnstyled"] == 0,
            boxes["coverage"],
        )
        page.evaluate(
            """() => {
              const el = document.getElementById('lg3-power-mode');
              const r = el.getBoundingClientRect();
              el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, button: 0, pointerType: 'mouse', clientX: r.left + r.width / 2, clientY: r.top + r.height / 2}));
              document.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, button: 0, pointerType: 'mouse', clientX: r.left + r.width / 2 + 12, clientY: r.top + r.height / 2}));
            }"""
        )
        page.wait_for_timeout(180)
        control_press = page.evaluate(
            """() => { const l = document.getElementById('lg3-control-lens'); const c = document.getElementById('lg3-power-mode'); return {lens: !!l, opacity: l ? getComputedStyle(l).opacity : null, transform: l ? getComputedStyle(l).transform : null, pressed: c.classList.contains('lg3-control-press')}; }"""
        )
        page.evaluate("document.dispatchEvent(new PointerEvent('pointerup', {bubbles: true, button: 0, pointerType: 'mouse'}))")
        page.wait_for_timeout(700)
        control_release = page.evaluate(
            """() => { const l = document.getElementById('lg3-control-lens'); const c = document.getElementById('lg3-power-mode'); return {opacity: l ? getComputedStyle(l).opacity : null, pressed: c.classList.contains('lg3-control-press')}; }"""
        )
        check(
            "controls run a pointer-driven spring lens",
            control_press["lens"] and float(control_press["opacity"] or 0) > 0.5
            and control_press["pressed"] and "matrix" in str(control_press["transform"])
            and float(control_release["opacity"] or 0) < 0.05 and not control_release["pressed"],
            {"press": control_press, "release": control_release},
        )
        check(
            "Settings inner rows and card keep the glass rim",
            boxes["coverage"]["innerEngine"] and "inset" in str(boxes["rim"]),
            {"inner": boxes["coverage"]["innerEngine"], "rim": boxes["rim"][:120]},
        )
        page.evaluate("window.hdsfdGlassPower.setMode('off')")
        page.evaluate("switchTab('focus')")
        page.wait_for_timeout(500)
        page.evaluate(
            """() => {
              const el = document.getElementById('pomo-slider');
              const r = el.getBoundingClientRect();
              el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, button: 0, pointerType: 'mouse', clientX: r.left + r.width * 0.4, clientY: r.top + r.height / 2}));
              document.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, button: 0, pointerType: 'mouse', clientX: r.left + r.width * 0.7, clientY: r.top + r.height / 2}));
            }"""
        )
        page.wait_for_timeout(150)
        knob_press = page.evaluate(
            """() => { const el = document.getElementById('pomo-slider'); return {dragging: el.classList.contains('lg3-knob-dragging'), x: el.style.getPropertyValue('--lg3-knob-x'), angle: el.style.getPropertyValue('--lg3-knob-angle')}; }"""
        )
        page.evaluate("document.dispatchEvent(new PointerEvent('pointerup', {bubbles: true, button: 0, pointerType: 'mouse'}))")
        page.wait_for_timeout(200)
        knob_release = page.evaluate(
            """() => { const el = document.getElementById('pomo-slider'); return {dragging: el.classList.contains('lg3-knob-dragging'), x: el.style.getPropertyValue('--lg3-knob-x')}; }"""
        )
        check(
            "slider knobs stretch and lean with the drag",
            knob_press["dragging"] and float(knob_press["x"] or 1) > 1.1
            and knob_press["angle"] not in ("", "0deg")
            and not knob_release["dragging"] and float(knob_release["x"] or 0) == 1,
            {"press": knob_press, "release": knob_release},
        )
        page.evaluate("switchTab('settings')")
        # Let the slider's timed card ripple finish before measuring scroll
        # sleep; otherwise a sub-second visual effect can land inside the probe.
        page.wait_for_timeout(900)
        page.evaluate(
            """() => { const s = window.hdsfdGlass.system; window.__lg3renders = 0; const orig = s.render.bind(s); s.render = (...a) => { window.__lg3renders++; return orig(...a); }; }"""
        )
        page.evaluate("document.getElementById('content-area').scrollTop = 500")
        page.wait_for_timeout(450)
        scroll_state = page.evaluate(
            """() => ({top: document.getElementById('content-area').scrollTop, renders: window.__lg3renders, card: document.querySelector('#tab-settings > .glass-card').getBoundingClientRect().top})"""
        )
        check(
            "main content scroll redraws the v3 glass",
            scroll_state["top"] > 0 and scroll_state["renders"] > 0 and scroll_state["card"] < 0,
            scroll_state,
        )
        # Let the smooth scroll finish before sampling. On a slow software
        # renderer the last couple of scroll frames can land after the scroll
        # check above, which is not the renderer failing to go idle.
        page.wait_for_timeout(2400)
        idle_start = page.evaluate("window.__lg3renders")
        page.wait_for_timeout(900)
        idle_renders = page.evaluate("window.__lg3renders")
        check(
            "the glass renderer sleeps after scrolling stops",
            idle_renders == idle_start,
            {"after_scroll": scroll_state["renders"], "idle_wait": "2400+900ms", "idle_start": idle_start, "after_idle": idle_renders},
        )
        page.evaluate("document.getElementById('content-area').scrollTop = 0")
        page.evaluate("window.hdsfdGlassPower.setMode('on')")
        page.wait_for_timeout(500)
        low_on = page.evaluate(
            """() => ({body: document.body.classList.contains('lg3-low'), select: document.getElementById('lg3-power-mode').value, reason: document.getElementById('lg3-power-reason').textContent})"""
        )
        check(
            "Low Power Mode manual On is reflected in Settings",
            low_on["body"] and low_on["select"] == "on" and "manual" in low_on["reason"].lower(),
            low_on,
        )
        page.evaluate(
            """() => {
              const el = document.getElementById('lg3-power-mode');
              const r = el.getBoundingClientRect();
              el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, button: 0, pointerType: 'mouse', clientX: r.left + r.width / 2, clientY: r.top + r.height / 2}));
            }"""
        )
        page.wait_for_timeout(180)
        frozen = page.evaluate(
            """() => { const lens = document.getElementById('lg3-control-lens'); return {spring: !!window.hdsfdGlass.system.controlSpring, opacity: lens ? getComputedStyle(lens).opacity : null}; }"""
        )
        check(
            "Low Power Mode freezes control physics",
            not frozen["spring"] and float(frozen["opacity"] or 0) < 0.05,
            frozen,
        )
        page.evaluate("document.dispatchEvent(new PointerEvent('pointerup', {bubbles: true, button: 0, pointerType: 'mouse'}))")
        page.wait_for_timeout(1400)
        low_deep = page.evaluate(
            """() => ({deep: window.hdsfdGlass.system.powerDeep, width: document.getElementById('lg3-main-canvas').width, active: window.hdsfdGlass.system.powerActive})"""
        )
        check(
            "Low Power Mode deep stage lowers the render resolution",
            low_deep["deep"] and low_deep["active"] and low_deep["width"] < 1440,
            low_deep,
        )
        page.evaluate("window.hdsfdGlassPower.setMode('off')")
        page.wait_for_timeout(300)
        low_off = page.evaluate(
            """() => ({body: document.body.classList.contains('lg3-low'), select: document.getElementById('lg3-power-mode').value, width: document.getElementById('lg3-main-canvas').width, deep: window.hdsfdGlass.system.powerDeep})"""
        )
        check(
            "Low Power Mode manual Off restores the full glass",
            not low_off["body"] and low_off["select"] == "off"
            and not low_off["deep"] and low_off["width"] == 1440,
            low_off,
        )
        page.evaluate("showInAppNotification('QA glass toast', {title: 'QA glass toast', variant: 'success', duration: 20000})")
        page.wait_for_timeout(420)
        toast_state = page.evaluate(
            """() => { const all = [...document.querySelectorAll('.hdsfd-toast')]; const t = all[all.length - 1]; return {count: all.length, classes: t ? t.className : '', engine: t ? t.classList.contains('lg3-css') : false, background: t ? getComputedStyle(t).backgroundColor : '', closeControl: !!(t && t.querySelector('.hdsfd-toast-close.lg3-control'))}; }"""
        )
        check(
            "glass toasts use the v3 surface and control family",
            toast_state["count"] > 0 and "lg3-surface" in toast_state["classes"]
            and toast_state["engine"] and toast_state["background"] != "rgba(0, 0, 0, 0)"
            and toast_state["closeControl"],
            toast_state,
        )
        page.evaluate("document.querySelectorAll('.hdsfd-toast .hdsfd-toast-close').forEach(b => b.click())")
        desktop.close()

        # ---------- reduced motion automatically enters Low Power Mode ----------
        reduced = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1,
            service_workers="block", reduced_motion="reduce",
        ))
        page = reduced.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(1600)
        reduced_state = page.evaluate(
            """() => { const notice = document.getElementById('lg3-low-power-notice'); const off = notice && notice.querySelector('[data-lg3-power-off]'); return {low: document.body.classList.contains('lg3-low'), mode: window.hdsfdGlassPower.setting, notice: !!notice, noticeText: notice ? notice.innerText : '', reason: window.hdsfdGlassPower.reason, dismiss: off ? off.textContent.trim() : ''}; }"""
        )
        check(
            "reduced motion automatically turns on Low Power Mode",
            reduced_state["low"] and reduced_state["mode"] == "auto"
            and reduced_state["notice"] and "motion" in reduced_state["reason"].lower(),
            reduced_state,
        )
        check(
            "Low Power notice explains the reason and offers Turn off",
            "turn off" in reduced_state["dismiss"].lower() and "low power" in reduced_state["noticeText"].lower(),
            reduced_state,
        )
        page.locator("[data-lg3-power-off]").click()
        page.wait_for_timeout(350)
        dismissed = page.evaluate(
            """() => ({low: document.body.classList.contains('lg3-low'), notice: !!document.getElementById('lg3-low-power-notice'), mode: window.hdsfdGlassPower.setting})"""
        )
        check(
            "Turn off dismisses the notice and leaves Low Power Mode",
            not dismissed["low"] and not dismissed["notice"] and dismissed["mode"] == "off",
            dismissed,
        )
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        persisted = page.evaluate(
            """() => ({mode: window.hdsfdGlassPower.setting, saved: localStorage.getItem('hdsfd_low_power_mode'), low: document.body.classList.contains('lg3-low')})"""
        )
        check(
            "Low Power Mode choice survives a reload",
            persisted["mode"] == "off" and persisted["saved"] == "off" and not persisted["low"],
            persisted,
        )
        reduced.close()

        # ---------- losing the WebGL context falls back to the CSS material ----------
        lost = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        page = lost.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2200)
        page.evaluate(
            """() => { const gl = window.hdsfdGlass.system.gl; window.__lg3ext = gl.getExtension('WEBGL_lose_context'); if (window.__lg3ext) window.__lg3ext.loseContext(); }"""
        )
        page.wait_for_timeout(900)
        lost_state = page.evaluate(
            """() => { const card = document.querySelector('#tab-settings > .glass-card'); return {css: window.hdsfdGlass.metrics().cssFallback, low: document.body.classList.contains('lg3-low'), reason: window.hdsfdGlassPower.reason, canvas: getComputedStyle(document.getElementById('lg3-main-canvas')).display, background: getComputedStyle(card).backgroundImage}; }"""
        )
        check(
            "WebGL loss falls back to the CSS glass and explains why",
            lost_state["css"] and lost_state["low"] and "webgl" in lost_state["reason"].lower()
            and lost_state["canvas"] == "none" and lost_state["background"] != "none",
            lost_state,
        )
        page.evaluate("window.__lg3ext.restoreContext()")
        page.wait_for_timeout(900)
        restored = page.evaluate(
            """() => ({css: window.hdsfdGlass.metrics().cssFallback, body: document.body.classList.contains('lg3-css-fallback'), canvas: getComputedStyle(document.getElementById('lg3-main-canvas')).display})"""
        )
        check(
            "WebGL restoration leaves the CSS fallback",
            not restored["css"] and not restored["body"] and restored["canvas"] == "block",
            restored,
        )
        lost.close()

        # ---------- WebGL loss while the user chose Off still explains fallback ----------
        offlost = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        offlost.add_init_script("localStorage.setItem('hdsfd_low_power_mode', 'off')")
        page = offlost.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2200)
        page.evaluate(
            """() => { const gl = window.hdsfdGlass.system.gl; window.__lg3ext = gl.getExtension('WEBGL_lose_context'); if (window.__lg3ext) window.__lg3ext.loseContext(); }"""
        )
        page.wait_for_timeout(900)
        off_state = page.evaluate(
            """() => { const n = document.getElementById('lg3-low-power-notice'); return {css: document.body.classList.contains('lg3-css-fallback'), low: document.body.classList.contains('lg3-low'), heading: n && n.querySelector('b') ? n.querySelector('b').textContent : null, turnOff: !!(n && n.querySelector('[data-lg3-power-off]')), text: n ? n.innerText : null}; }"""
        )
        check(
            "manual Off still gets one WebGL fallback notice",
            off_state["css"] and not off_state["low"] and off_state["heading"] == "Liquid glass fallback"
            and not off_state["turnOff"] and "webgl" in str(off_state["text"]).lower(),
            off_state,
        )
        offlost.close()

        # ---------- low-core device starts in Low Power ----------
        lowend = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        lowend.add_init_script("Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 2});")
        page = lowend.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        lowend_state = page.evaluate(
            """() => ({low: document.body.classList.contains('lg3-low'), mode: window.hdsfdGlassPower.setting, reason: window.hdsfdGlassPower.reason, notice: !!document.getElementById('lg3-low-power-notice')})"""
        )
        check(
            "a low-core device starts in Low Power Mode",
            lowend_state["low"] and lowend_state["mode"] == "auto"
            and "cpu cores" in lowend_state["reason"].lower() and lowend_state["notice"],
            lowend_state,
        )
        lowend.close()

        # ---------- repeated uncaught errors trigger Low Power ----------
        errors = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        page = errors.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2200)
        page.evaluate(
            """() => { for (let i = 0; i < 3; i += 1) window.dispatchEvent(new ErrorEvent('error', {message: 'qa synthetic error'})); }"""
        )
        page.wait_for_timeout(400)
        error_state = page.evaluate(
            """() => ({low: document.body.classList.contains('lg3-low'), reason: window.hdsfdGlassPower.reason, notice: !!document.getElementById('lg3-low-power-notice')})"""
        )
        check(
            "repeated uncaught errors trigger Low Power Mode",
            error_state["low"] and "error" in error_state["reason"].lower() and error_state["notice"],
            error_state,
        )
        errors.close()

        # ---------- a crash-recovery reload enters Low Power ----------
        crashed = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        crashed.add_init_script("sessionStorage.setItem('hdsfd_lg3_boot', '1')")
        page = crashed.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        crash_state = page.evaluate(
            """() => ({low: document.body.classList.contains('lg3-low'), mode: window.hdsfdGlassPower.setting, reason: window.hdsfdGlassPower.reason, notice: !!document.getElementById('lg3-low-power-notice')})"""
        )
        check(
            "a crash-recovery reload starts in Low Power Mode",
            crash_state["low"] and crash_state["mode"] == "auto"
            and "crash" in crash_state["reason"].lower() and crash_state["notice"],
            crash_state,
        )
        crashed.close()

        # ---------- low, unplugged battery enters Low Power ----------
        battery = browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        )
        battery.add_init_script(
            "Object.defineProperty(navigator, 'getBattery', {configurable: true, value: () => Promise.resolve({charging: false, level: 0.12, addEventListener() {}, removeEventListener() {}})});"
        )
        page = battery.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        battery_state = page.evaluate(
            """() => ({low: document.body.classList.contains('lg3-low'), mode: window.hdsfdGlassPower.setting, reason: window.hdsfdGlassPower.reason, notice: !!document.getElementById('lg3-low-power-notice')})"""
        )
        check(
            "a low unplugged battery starts in Low Power Mode",
            battery_state["low"] and battery_state["mode"] == "auto"
            and "battery" in battery_state["reason"].lower() and battery_state["notice"],
            battery_state,
        )
        battery.close()

        # ---------- repeated long tasks during a scroll enter Low Power ----------
        janky = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        janky.add_init_script(
            "window.PerformanceObserver = class { constructor(cb) { window.__lg3LongTask = cb; } observe() {} disconnect() {} takeRecords() { return []; } };"
        )
        page = janky.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        page.evaluate(
            """() => {
              const power = window.hdsfdGlassPower;
              power.readyAt = 0;
              power.scrollingUntil = performance.now() + 5000;
              const list = {getEntries: () => [{duration: 100, startTime: performance.now()}]};
              for (let i = 0; i < 6; i += 1) window.__lg3LongTask(list);
            }"""
        )
        page.wait_for_timeout(350)
        long_state = page.evaluate(
            """() => ({low: document.body.classList.contains('lg3-low'), mode: window.hdsfdGlassPower.setting, count: window.hdsfdGlassPower.longTasks.length, reason: window.hdsfdGlassPower.reason, notice: !!document.getElementById('lg3-low-power-notice')})"""
        )
        check(
            "repeated long tasks while scrolling enter Low Power Mode",
            long_state["low"] and long_state["mode"] == "auto" and long_state["count"] >= 6
            and "long tasks" in long_state["reason"].lower() and long_state["notice"],
            long_state,
        )
        janky.close()

        # ---------- short desktop windows keep the dock off the Focus CTA ----------
        short = healthy(browser.new_context(
            viewport={"width": 1280, "height": 720}, device_scale_factor=1, service_workers="block"
        ))
        page = short.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2600)
        short_layout = page.evaluate(
            """() => {
              const button = [...document.querySelectorAll('button, a')].find(el => /Enter Zen Mode/.test(el.textContent || ''));
              const nav = document.getElementById('hdsfd-liquid-nav').getBoundingClientRect();
              const r = button && button.getBoundingClientRect();
              return {button: r ? [r.top, r.bottom] : null, nav: [nav.top, nav.bottom], overlap: !!(r && r.bottom > nav.top && r.top < nav.bottom)};
            }"""
        )
        check(
            "1280x720: the dock does not cover the Focus CTA",
            bool(short_layout["button"]) and not short_layout["overlap"]
            and short_layout["button"][1] <= short_layout["nav"][0],
            short_layout,
        )
        short.close()

        # ---------- sustained low frame rate auto-enables Low Power ----------
        slow = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        page = slow.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(2400)
        page.evaluate(
            """() => { window.__origRAF = window.requestAnimationFrame; window.requestAnimationFrame = cb => setTimeout(() => cb(performance.now()), 100); window.hdsfdGlassPower.fpsStreak = 0; window.hdsfdGlassPower.readyAt = 0; window.hdsfdGlassPower.measureFps('qa-low-1'); }"""
        )
        page.wait_for_timeout(3500)
        first_fps = page.evaluate("({streak: window.hdsfdGlassPower.fpsStreak, active: window.hdsfdGlassPower.active})")
        page.evaluate("window.hdsfdGlassPower.readyAt = 0; window.hdsfdGlassPower.measureFps('qa-low-2')")
        page.wait_for_timeout(3500)
        low_fps = page.evaluate(
            """() => ({streak: window.hdsfdGlassPower.fpsStreak, active: window.hdsfdGlassPower.active, body: document.body.classList.contains('lg3-low'), reason: window.hdsfdGlassPower.reason})"""
        )
        check(
            "simulated sustained low frame rate auto-enables Low Power",
            first_fps["streak"] >= 1 and not first_fps["active"]
            and low_fps["active"] and low_fps["body"] and "frame rate" in low_fps["reason"].lower(),
            {"first": first_fps, "second": low_fps},
        )
        slow.close()

        # ---------- mobile widths ----------
        for width in (360, 390, 430):
            context = healthy(browser.new_context(
                viewport={"width": width, "height": 800},
                device_scale_factor=1,
                is_mobile=True,
                has_touch=True,
                service_workers="block",
            ))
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
                mobile_coverage = page.evaluate(
                    """() => {
                      const surfaces = [...document.querySelectorAll('.glass, .glass-card, .glass-panel, .glass-modal, .music-shell')];
                      const m = window.hdsfdGlass ? window.hdsfdGlass.metrics() : null;
                      return {count: surfaces.length, unenhanced: surfaces.filter(el => !el.classList.contains('lg3-surface')).length, blurred: surfaces.filter(el => getComputedStyle(el).backdropFilter !== 'none').length, canvas: !!document.getElementById('lg3-main-canvas'), webgl: !!(m && m.webgl), cssFallback: !!(m && m.cssFallback), overflow: document.documentElement.scrollWidth > innerWidth};
                    }"""
                )
                check(
                    "390px: every glass surface uses the v3 family",
                    mobile_coverage["count"] > 0 and mobile_coverage["unenhanced"] == 0
                    and mobile_coverage["blurred"] == 0 and mobile_coverage["canvas"]
                    and (mobile_coverage["webgl"] or mobile_coverage["cssFallback"]),
                    mobile_coverage,
                )
                page.wait_for_timeout(900)
                tree_state = page.evaluate(
                    """() => {
                      const s = window.hdsfdGlass.system;
                      const w = document.getElementById('tree-svg-wrapper').getBoundingClientRect();
                      const t = s.treeRect;
                      return {hasImage: !!s.treeImage, tree: t ? [t.left, t.top, t.width, t.height] : null, wrap: [w.left, w.top, w.width, w.height]};
                    }"""
                )
                match = bool(tree_state["hasImage"] and tree_state["tree"])
                if match:
                    match = all(abs(tree_state["tree"][i] - tree_state["wrap"][i]) <= 2 for i in range(4))
                check("390px: the glass backdrop recaptures the resized tree", match, tree_state)
            context.close()

        # ---------- guest music: the YouTube iframe stays invisible ----------
        guest = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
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
        context = healthy(browser.new_context(
            viewport={"width": 390, "height": 800},
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            service_workers="block",
        ))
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
        # Earlier checks can leave the document scrolled; a touch probe outside
        # the board would hit the dock instead of a note.
        page.evaluate("window.scrollTo(0,0); document.getElementById('content-area').scrollTop = 0; document.querySelector('#notes-canvas-arena > div').scrollTop = 160")
        page.wait_for_timeout(250)
        # The first seeded note starts below the short phone board viewport;
        # scroll the board just enough that its centre is a real touch target.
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

        # ---------- note grip drag (desktop pointer) ----------
        context = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
        context.add_init_script(
            f"""localStorage.setItem('hdsfd_auth_token', {token!r});
                localStorage.setItem('hdsfd_auth_user', {username!r});
                localStorage.setItem('hdsfd_auth_expires', {expires!r});"""
        )
        page = context.new_page()
        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        page.evaluate("switchTab('notes')")
        page.wait_for_timeout(900)
        page.evaluate("addPhysicsPostIt()")
        page.wait_for_timeout(1200)
        grip_box = page.locator(".phys-post-it .note-tape").first.bounding_box()
        note_before = page.locator(".phys-post-it").first.bounding_box()
        if grip_box and note_before:
            gx = grip_box["x"] + grip_box["width"] / 2
            gy = grip_box["y"] + grip_box["height"] / 2
            page.mouse.move(gx, gy)
            page.mouse.down()
            page.wait_for_timeout(80)
            page.mouse.move(gx + 170, gy + 70, steps=7)
            page.wait_for_timeout(180)
            drag_state = page.evaluate(
                """() => { const n = document.querySelector('.phys-post-it'); const r = n.getBoundingClientRect();
                    return {dragging: n.classList.contains('is-dragging'), pos: getComputedStyle(n).position, x: r.x, y: r.y}; }"""
            )
            page.mouse.up()
            page.wait_for_timeout(600)
        else:
            drag_state = None
        check(
            "a real pointer drag from the sticky-note grip moves the note",
            bool(grip_box and note_before and drag_state)
            and drag_state["dragging"] and drag_state["pos"] == "fixed"
            and abs(drag_state["x"] - note_before["x"]) + abs(drag_state["y"] - note_before["y"]) > 30,
            {"grip": grip_box, "before": note_before, "during": drag_state},
        )
        context.close()

        # ---------- password account: themes and music ----------
        context = healthy(browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block"
        ))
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
            """() => ({app: document.getElementById('app').className, saved: localStorage.getItem('hdsfd_theme'), badge: document.getElementById('current-theme-badge').textContent, engine: window.hdsfdGlass ? window.hdsfdGlass.metrics() : null})"""
        )
        check(
            "password account can switch to a premium theme",
            "theme-cyber" in theme["app"] and theme["saved"] == "cyber" and theme["badge"] == "Cyber",
            theme,
        )
        check(
            "theme switch re-tints the v3 glass",
            bool(theme["engine"]) and theme["engine"].get("theme") == "cyber" and theme["engine"].get("preset") == "ios26",
            theme["engine"],
        )
        expected_themes = {
            "midnight": "crown", "obsidian": "obsidian", "cyber": "ios26", "ocean": "hydro",
            "sunset": "burgundy", "forest": "eco", "aurora": "crown", "rose": "burgundy",
        }
        expected_tints = {
            "midnight": "237, 233, 254", "obsidian": "245, 245, 247", "cyber": "245, 232, 255",
            "ocean": "224, 247, 255", "sunset": "255, 233, 222", "forest": "227, 255, 244",
            "aurora": "224, 251, 255", "rose": "255, 228, 239",
        }
        for key, preset in expected_themes.items():
            page.evaluate(f"setTheme('{key}')")
            page.wait_for_timeout(280)
            engine = page.evaluate("window.hdsfdGlass.metrics()")
            check(
                f"theme {key} re-tints the v3 glass",
                engine.get("theme") == key and engine.get("preset") == preset,
                engine,
            )
            tint = page.evaluate(
                """() => { const root = getComputedStyle(document.documentElement); const el = document.querySelector('.lg3-css'); return {tint: root.getPropertyValue('--lg3-tint-rgb').trim(), frost: root.getPropertyValue('--lg3-frost').trim(), background: el ? getComputedStyle(el).backgroundImage : ''}; }"""
            )
            check(
                f"theme {key} tint reaches the static glass",
                tint["tint"] == expected_tints[key] and bool(tint["frost"])
                and f"rgba({expected_tints[key]}" in tint["background"],
                tint,
            )
        page.evaluate("setTheme('cyber')")
        page.wait_for_timeout(300)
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
