#!/usr/bin/env python3
"""Live API checks for the HDSFD mission.

Runs against the deployed PythonAnywhere app. It creates a throwaway password
account, imports a real PDF/CSV/ICS, checks the AI gates and rate-limit
persistence, verifies the signed-in music relay, and confirms the Agent API is
absent. Every check prints PASS/FAIL; the process exits non-zero on failure.
"""

import hashlib
import io
import json
import os
import random
import sys
import time

import requests

BASE = os.environ.get("HDSFD_LIVE_BASE", "https://hdsfd.pythonanywhere.com").rstrip("/")
PA_USER = os.environ.get("PA_USERNAME") or "HDSFD"
PA_DOMAIN = os.environ.get("PA_DOMAIN") or "HDSFD.pythonanywhere.com"
PA_TOKEN = (os.environ.get("PA_API_TOKEN") or "").strip()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = []
SUFFIX = str(int(time.time()))


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


def post_json(path, payload, headers=None, ip=None, timeout=60):
    merged = dict(headers or {})
    if ip:
        merged["X-Forwarded-For"] = ip
    return requests.post(BASE + path, json=payload, headers=merged, timeout=timeout)


def get_json(path, headers=None, timeout=60):
    return requests.get(BASE + path, headers=headers or {}, timeout=timeout)


def login(username, password):
    response = requests.post(
        BASE + "/api/auth/login",
        json={"username": username, "password": password},
        timeout=30,
    )
    data = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    return response, data


def main():
    print("live base:", BASE)
    health = get_json("/api/health", timeout=30)
    check("health 200 + database ok", health.status_code == 200 and health.json().get("database") == "ok", health.text[:120])

    # ---- Deployed build parity: the live files must be the checked-out HEAD ----
    build = get_json("/api/build", timeout=30)
    build_data = build.json() if build.headers.get("content-type", "").startswith("application/json") else {}
    live_hashes = build_data.get("files") if isinstance(build_data.get("files"), dict) else {}

    def hashes(payload):
        # The checkout may use CRLF while the Linux server stores LF. Compare
        # content identity independent of that transport detail.
        canonical = payload.replace(b"\r\n", b"\n")
        return hashlib.sha256(payload).hexdigest(), hashlib.sha256(canonical).hexdigest()

    expected = {}
    original = {}
    for name in ("app.py", "index.html", "app.js", "hdsfd-ui.js", "liquid-glass.js", "liquid-glass-shader.js"):
        with open(os.path.join(ROOT, name), "rb") as handle:
            original[name], expected[name] = hashes(handle.read())
    check(
        "live build hashes match the repository HEAD",
        build.status_code == 200 and all(live_hashes.get(name) in (original[name], expected[name]) for name in expected),
        {"status": build.status_code, "live": live_hashes, "expected": expected},
    )
    for route, name in (("/", "index.html"), ("/app.js", "app.js"), ("/hdsfd-ui.js", "hdsfd-ui.js"), ("/liquid-glass.js", "liquid-glass.js"), ("/liquid-glass-shader.js", "liquid-glass-shader.js")):
        served = requests.get(BASE + route + "?build=" + SUFFIX, timeout=30)
        served_hash = hashes(served.content)
        check(
            f"live {route} serves the HEAD {name}",
            served.status_code == 200 and (served_hash[0] == original[name] or served_hash[1] == expected[name]),
            {"status": served.status_code, "live": served_hash[1], "expected": expected[name]},
        )

    username = "missionqa_api_" + SUFFIX
    password = "MissionQA2026!"
    response, data = login(username, password)
    token = data.get("token")
    check("password login creates a session", response.status_code == 200 and bool(token), data)
    if not token:
        return finish()
    headers = {"Authorization": "Bearer " + token}
    # Each run needs its own synthetic client bucket: the application's
    # persisted sliding-hour quota correctly keeps counting a reused address.
    ip = "2001:db8::" + format(random.getrandbits(48), "x")

    # ---- Part 4: school import, live ----
    pdf_path = os.path.join(ROOT, "tests", "fixtures", "schedule.pdf")
    with open(pdf_path, "rb") as handle:
        pdf_bytes = handle.read()

    pdf_source = "qa_pdf_" + SUFFIX
    response = requests.post(
        BASE + "/api/school/import",
        headers=headers,
        files={"file": ("schedule.pdf", pdf_bytes, "application/pdf")},
        data={"source_id": pdf_source},
        timeout=60,
    )
    pdf_result = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    pdf_import = pdf_result.get("import") or {}
    pdf_records = pdf_result.get("records") or []
    check("PDF import returns 201", response.status_code == 201, response.text[:180])
    check("PDF import finds 4 records", pdf_import.get("imported_count") == 4, pdf_import)
    pdf_titles = {str(record.get("title")) for record in pdf_records}
    check(
        "PDF records keep titles/courses/dates",
        {"Math Homework", "Science Project", "History Essay", "English Reading"} <= pdf_titles
        and any(str(record.get("due_at")) == "2026-12-10" for record in pdf_records),
        sorted(pdf_titles),
    )

    response = requests.post(
        BASE + "/api/school/import",
        headers=headers,
        files={"file": ("schedule.pdf", pdf_bytes, "application/pdf")},
        data={"source_id": pdf_source},
        timeout=60,
    )
    duplicate = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    check("identical PDF import is a duplicate", response.status_code == 200 and duplicate.get("duplicate") is True, response.text[:180])

    csv_bytes = (
        "title,course,due_date,description\n"
        "History Essay Draft,World History,2026-10-01,Minimum 1200 words\n"
        "Chemistry Lab Practical,Chemistry,2026-10-03,Bring goggles\n"
    ).encode("utf-8")
    csv_source = "qa_csv_" + SUFFIX
    response = requests.post(
        BASE + "/api/school/import",
        headers=headers,
        files={"file": ("assignments.csv", csv_bytes, "text/csv")},
        data={"source_id": csv_source},
        timeout=60,
    )
    csv_result = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    check("CSV import returns 201 with 2 records", response.status_code == 201 and (csv_result.get("import") or {}).get("imported_count") == 2, response.text[:180])

    ics_bytes = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:assignment-123@school.example\r\nSUMMARY:Algebra Quiz Chapter 4\r\n"
        "DTSTART:20260915T133000Z\r\nDTEND:20260915T143000Z\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nSUMMARY:Physics Lab Report Due\r\nDTSTART;VALUE=DATE:20260920\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    ).encode("utf-8")
    ics_source = "qa_ics_" + SUFFIX
    response = requests.post(
        BASE + "/api/school/import",
        headers=headers,
        files={"file": ("calendar.ics", ics_bytes, "text/calendar")},
        data={"source_id": ics_source},
        timeout=60,
    )
    ics_result = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    check("ICS import returns 201 with 2 records", response.status_code == 201 and (ics_result.get("import") or {}).get("imported_count") == 2, response.text[:180])

    response = requests.post(
        BASE + "/api/school/import",
        headers=headers,
        files={"file": ("broken.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")},
        data={"source_id": "qa_bad_" + SUFFIX},
        timeout=60,
    )
    broken = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    check("corrupt PDF returns 400 with a clear error", response.status_code == 400 and "could not be read" in str(broken.get("message", "")).lower(), broken)

    response = requests.post(
        BASE + "/api/school/import",
        headers=headers,
        files={"file": ("photo.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40, "image/png")},
        data={"source_id": "qa_png_" + SUFFIX},
        timeout=60,
    )
    unsupported = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    check("unsupported PNG returns 400", response.status_code == 400 and "unsupported" in str(unsupported.get("message", "")).lower(), unsupported)

    # The seam must leave CSV/ICS bytes untouched.
    try:
        from backend.school_import_framework import convert_upload

        check("CSV bytes pass through unchanged", convert_upload("x.csv", csv_bytes)["content"] == csv_bytes)
        check("ICS bytes pass through unchanged", convert_upload("x.ics", ics_bytes)["content"] == ics_bytes)
    except Exception as exc:
        check("CSV/ICS pass-through import check", False, repr(exc))

    # ---- Part 4: password account reaches non-Google features ----
    stats = get_json("/api/user/stats", headers=headers)
    check("password account reads its stats", stats.status_code == 200, stats.text[:120])
    sources = get_json("/api/school/sources", headers=headers)
    check("password account reads school sources", sources.status_code == 200, sources.text[:120])

    # ---- Part 1: AI live checks ----
    normal = post_json(
        "/api/chat",
        {"prompt": "Answer with one short sentence: what is 2 + 2?", "include_context": False, "allow_actions": False},
        headers=headers,
        ip=ip,
    )
    normal_data = normal.json() if normal.headers.get("content-type", "").startswith("application/json") else {}
    check("chat returns HTTP 200 JSON", normal.status_code == 200 and isinstance(normal_data, dict), normal.text[:160])
    check("chat returns a server answer with a Gemini badge", normal_data.get("source") == "gemini" and "gemini" in str(normal_data.get("model", "")).lower(), {"source": normal_data.get("source"), "model": normal_data.get("model")})
    check("chat answer is not an offline-engine message", bool(str(normal_data.get("text", "")).strip()), str(normal_data.get("text", ""))[:100])

    alias = post_json(
        "/api/gemini/generate",
        {"prompt": "Reply with the single word: alias-ok", "include_context": False, "allow_actions": False},
        headers=headers,
        ip=ip,
    )
    alias_data = alias.json() if alias.headers.get("content-type", "").startswith("application/json") else {}
    check("old /api/gemini/generate alias still answers", alias.status_code == 200 and alias_data.get("status") in ("success", "fallback"), alias.text[:160])

    privacy = post_json(
        "/api/chat",
        {"prompt": "Add a task named PRIVATE_SENTINEL_123", "include_context": False, "allow_actions": True},
        headers=headers,
        ip=ip,
    )
    privacy_data = privacy.json() if privacy.headers.get("content-type", "").startswith("application/json") else {}
    check(
        "include_context=false blocks workspace commands",
        privacy.status_code == 200
        and privacy_data.get("source") == "built_in"
        and privacy_data.get("actions") == []
        and "workspace actions are off" in str(privacy_data.get("text", "")).lower(),
        privacy_data,
    )

    actions_off = post_json(
        "/api/chat",
        {"prompt": "Create a task named ACTION_SENTINEL_123 due tomorrow.", "include_context": True, "allow_actions": False},
        headers=headers,
        ip=ip,
    )
    actions_data = actions_off.json() if actions_off.headers.get("content-type", "").startswith("application/json") else {}
    check(
        "allow_actions=false executes no actions",
        actions_off.status_code == 200 and actions_data.get("actions") == [] and "```json" not in str(actions_data.get("text", "")),
        {"status": actions_data.get("status"), "actions": actions_data.get("actions")},
    )

    huge_context = {
        "user": username,
        "tasks": [{"title": f"oversize-{i:04d}", "completed": False} for i in range(3000)],
        "notes": [{"text": "note " * 20} for _ in range(500)],
    }
    oversized = post_json(
        "/api/chat",
        {"prompt": "In one short sentence, how many open tasks do I have?", "include_context": True, "context": huge_context},
        headers=headers,
        ip=ip,
    )
    oversized_data = oversized.json() if oversized.headers.get("content-type", "").startswith("application/json") else {}
    check("oversized context degrades to HTTP 200", oversized.status_code == 200 and oversized_data.get("status") in ("success", "fallback"), oversized.text[:160])

    blob = json.dumps([normal_data, alias_data, privacy_data, actions_data, oversized_data])
    leaks = [marker for marker in ("AIza", "AQ.", "sk-", "GEMINI_API_KEY") if marker in blob]
    check("AI responses contain no key material", not leaks, leaks)

    # ---- Part 1: rate limit, persisted across a real backend reload ----
    rl_name = "missionqa_rl_" + SUFFIX
    response, rl_data = login(rl_name, password)
    rl_token = rl_data.get("token")
    check("rate-limit account signs in", response.status_code == 200 and bool(rl_token), rl_data)
    if rl_token:
        rl_headers = {"Authorization": "Bearer " + rl_token}
        rl_ip = "203.0.113.11"
        first_twenty = []
        for index in range(20):
            result = post_json(
                "/api/chat",
                {"prompt": "Reply with OK.", "include_context": False, "allow_actions": False},
                headers=rl_headers,
                ip=rl_ip,
                timeout=60,
            )
            first_twenty.append(result.status_code)
        check("first 20 messages never return a 5xx", all(200 <= code < 300 for code in first_twenty), first_twenty)
        limited = post_json(
            "/api/chat",
            {"prompt": "Reply with OK.", "include_context": False, "allow_actions": False},
            headers=rl_headers,
            ip=rl_ip,
            timeout=60,
        )
        limited_data = limited.json() if limited.headers.get("content-type", "").startswith("application/json") else {}
        check(
            "21st message returns the local-fallback signal",
            limited.status_code == 200 and limited_data.get("use_local_fallback") is True,
            limited_data,
        )

        if not PA_TOKEN:
            check("rate limit survives a backend reload", False, "PA_API_TOKEN not set")
        else:
            reload = requests.post(
                f"https://www.pythonanywhere.com/api/v0/user/{PA_USER}/webapps/{PA_DOMAIN}/reload/",
                headers={"Authorization": "Token " + PA_TOKEN},
                timeout=120,
            )
            check("backend reload accepted", reload.status_code == 200, reload.text[:160])
            healthy = False
            for _ in range(12):
                time.sleep(2)
                probe = get_json("/api/health", timeout=15)
                if probe.status_code == 200:
                    healthy = True
                    break
            check("backend came back after reload", healthy)
            after_reload = post_json(
                "/api/chat",
                {"prompt": "Reply with OK.", "include_context": False, "allow_actions": False},
                headers=rl_headers,
                ip=rl_ip,
                timeout=60,
            )
            after_data = after_reload.json() if after_reload.headers.get("content-type", "").startswith("application/json") else {}
            check(
                "rate limit is still enforced after a reload",
                after_reload.status_code == 200 and after_data.get("use_local_fallback") is True,
                after_data,
            )

    # ---- Part 8: music config and relay, live ----
    guest = get_json("/api/music/config")
    guest_data = guest.json() if guest.headers.get("content-type", "").startswith("application/json") else {}
    check("guest music config hides the relay", guest.status_code == 200 and guest_data.get("guest") is True and guest_data.get("relay") is False and not guest_data.get("relay_base"), guest_data)

    signed = get_json("/api/music/config", headers=headers)
    signed_data = signed.json() if signed.headers.get("content-type", "").startswith("application/json") else {}
    relay_base = str(signed_data.get("relay_base") or "").rstrip("/")
    check(
        "password session gets the ad-free relay",
        signed.status_code == 200 and signed_data.get("guest") is False and signed_data.get("relay") is True and relay_base.startswith("https://"),
        {"engine": signed_data.get("engine"), "relay": signed_data.get("relay")},
    )

    if relay_base:
        player = requests.post(relay_base + "/api/player", json={"videoId": "dQw4w9WgXcQ"}, timeout=60)
        player_data = player.json() if player.headers.get("content-type", "").startswith("application/json") else {}
        audio = player_data.get("audio") if isinstance(player_data.get("audio"), list) else []
        check("live relay resolves an audio stream", player.status_code == 200 and bool(audio), player.text[:160])
        if audio:
            stream = requests.get(
                relay_base + "/api/stream",
                params={"url": audio[0].get("url"), "id": "dQw4w9WgXcQ"},
                headers={"Range": "bytes=0-2047"},
                timeout=60,
            )
            check(
                "live relay serves audio bytes",
                stream.status_code in (200, 206) and "audio" in stream.headers.get("content-type", "") and len(stream.content) > 0,
                {"status": stream.status_code, "type": stream.headers.get("content-type"), "bytes": len(stream.content)},
            )

    # ---- Part 5: Agent API is absent, not silently broken ----
    for path in ("/api/v1", "/api/v1/health", "/api/agent"):
        response = get_json(path)
        check(f"Agent API absent at {path}", response.status_code == 404, response.status_code)

    # Clean up the imported sources (the throwaway account remains harmless).
    for source in (pdf_source, csv_source, ics_source):
        response = requests.delete(BASE + "/api/school/sources/" + source, headers=headers, timeout=30)
        check(f"cleanup source {source}", response.status_code == 200, response.status_code)

    return finish()


def finish():
    print("\n%d checks failed" % len(FAILS))
    if FAILS:
        for name in FAILS:
            print(" -", name)
        return 1
    print("all live API checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
