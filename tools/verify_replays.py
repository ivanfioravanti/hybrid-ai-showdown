#!/usr/bin/env python3
"""
PRISM HYBRID — Automated Headless Browser Replay Verifier

Verifies that a generated `runs/<run>/index.html` faithfully implements every
PRISM VAULT rule by replaying each level's optimal BFS solution in headless
Chromium (Playwright), recording wins, move counts, JS errors, and SHA-256
hashes into `runs/<run>/metrics/replays.json` (read by `tools/metrics.py`).

Usage:
  python3 tools/verify_replays.py hybrid-ds41-1214-neonmed-max [--base-url http://127.0.0.1:8791]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent

TIMER_ACCEL_SCRIPT = """
(() => {
  const SPEED = 40;
  const origSetTimeout = window.setTimeout.bind(window);
  const origSetInterval = window.setInterval.bind(window);
  window.setTimeout = (fn, delay, ...args) => origSetTimeout(fn, delay ? Math.max(1, Math.floor(delay / SPEED)) : 0, ...args);
  window.setInterval = (fn, delay, ...args) => origSetInterval(fn, delay ? Math.max(1, Math.floor(delay / SPEED)) : 1, ...args);
})();
"""

KEY_MAP = {"U": "ArrowUp", "D": "ArrowDown", "L": "ArrowLeft", "R": "ArrowRight", "W": "Space"}


def start_temp_server() -> tuple[ThreadingHTTPServer, str]:
    class QuietHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def extract_moves(page: Any) -> int | None:
    return page.evaluate("""() => {
      const ids = ['movesVal', 'moves-val', 'hudMoves', 'moves', 'moveCount', 'move-count'];
      for (const id of ids) {
        const el = document.getElementById(id);
        if (el) {
          const m = (el.textContent || '').match(/\\d+/);
          if (m) return parseInt(m[0], 10);
        }
      }
      const txt = document.body.innerText || '';
      const m1 = txt.match(/MOVES\\s*[:\\n]?\\s*(\\d+)/i);
      if (m1) return parseInt(m1[1], 10);
      const m2 = txt.match(/(\\d+)\\s*moves?/i);
      if (m2) return parseInt(m2[1], 10);
      return null;
    }""")


def check_victory(page: Any) -> bool:
    return bool(page.evaluate("""() => {
      const isVisible = el => {
        if (!el) return false;
        const r = el.getBoundingClientRect();
        if (r.width <= 10 || r.height <= 10) return false;
        for (let cur = el; cur && cur !== document.body; cur = cur.parentElement) {
          const st = getComputedStyle(cur);
          if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.1) return false;
        }
        return true;
      };
      const selectors = [
        '#overlay', '.overlay', '#overlayCard', '.overlay-card',
        '#modal', '.modal', '#modalBox', '.modal-box',
        '#victoryBackdrop', '.victory-backdrop', '#victoryOverlay', '.victory-card', '.win-overlay',
        '#statusOverlay', '.banner', '[class*="victory"]', '[class*="overlay"]', '[class*="modal"]'
      ];
      for (const sel of selectors) {
        for (const el of document.querySelectorAll(sel)) {
          if (!isVisible(el)) continue;
          const t = (el.innerText || '').trim();
          if (/breach|clear|complete|victory|escaped|solved|vault\\s+unlocked|campaign\\s+complete|sector\\s+clear|next\\s+(vault|level|sector)|optimal\\s+par\\s+achieved|matched\\s+optimal\\s+par/i.test(t)
              && !/caught|killed|detected|laser|failed|terminated/i.test(t)) {
            return true;
          }
        }
      }
      return false;
    }"""))


def click_next_or_select_level(page: Any, level_id: int, level_title: str) -> bool:
    # 1. If a visible Next Vault / Next Level button is in the victory overlay, click it
    clicked_next = page.evaluate("""() => {
      const isVisible = el => {
        const st = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        return st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity) > 0.1 && r.width > 5 && r.height > 5;
      };
      for (const btn of document.querySelectorAll('button, a')) {
        if (!isVisible(btn)) continue;
        if (/next\\s*(vault|level|sector)|continue/i.test(btn.innerText || '')) {
          btn.click();
          return true;
        }
      }
      return false;
    }""")
    if clicked_next:
        page.wait_for_timeout(120)
        return True

    # 2. If there's a <select> level dropdown, pick index (level_id - 1)
    selected = page.evaluate("""(idx) => {
      const sel = document.querySelector('select');
      if (!sel || sel.options.length < idx + 1) return false;
      sel.selectedIndex = idx;
      sel.dispatchEvent(new Event('change', {bubbles: true}));
      return true;
    }""", level_id - 1)
    if selected:
        page.wait_for_timeout(120)
        return True

    # 3. Open Vaults / Levels selector button and click the target card
    opened = page.evaluate("""() => {
      for (const btn of document.querySelectorAll('button')) {
        if (/vaults|levels|sectors|select/i.test(btn.innerText || '')) {
          btn.click();
          return true;
        }
      }
      return false;
    }""")
    if opened:
        page.wait_for_timeout(100)
        picked = page.evaluate("""({id, title}) => {
          const pad = String(id).padStart(2, '0');
          const candidates = [...document.querySelectorAll('button, .lvl-card, .level-card, .vault-item, [data-level], [data-index]')];
          for (const el of candidates) {
            if (el.dataset && (el.dataset.level === String(id) || el.dataset.index === String(id - 1))) {
              el.click();
              return true;
            }
          }
          for (const el of candidates) {
            const txt = (el.innerText || '').trim();
            if ((title && txt.includes(title)) || new RegExp(`\\\\b(L?${pad}|L${id})\\\\b`, 'i').test(txt)) {
              el.click();
              return true;
            }
          }
          return false;
        }""", {"id": level_id, "title": level_title})
        if picked:
            page.wait_for_timeout(120)
            return True
    return False


def trigger_ai_replay(page: Any) -> bool:
    return bool(page.evaluate("""() => {
      for (const btn of document.querySelectorAll('button')) {
        if (/watch\\s*ai|ai\\s*solution|replay\\s*solution|auto\\s*solve/i.test(btn.innerText || '')) {
          if (!btn.disabled) {
            btn.click();
            return true;
          }
        }
      }
      return false;
    }"""))


def verify_run(run_name: str, base_url: str | None = None) -> dict[str, Any]:
    run_dir = ROOT_DIR / "runs" / run_name
    html_path = run_dir / "index.html"
    levels_path = run_dir / "levels.json"
    if not html_path.is_file() or not levels_path.is_file():
        raise FileNotFoundError(f"Missing index.html or levels.json in {run_dir}")

    levels_data = json.loads(levels_path.read_text(encoding="utf-8"))
    levels = [lvl for lvl in levels_data.get("levels", []) if isinstance(lvl.get("solution"), list) and lvl["solution"]]

    server = None
    if not base_url:
        server, base_url = start_temp_server()

    errors: list[str] = []
    results: list[dict[str, Any]] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            context.add_init_script(TIMER_ACCEL_SCRIPT)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
            page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

            url = f"{base_url.rstrip('/')}/runs/{run_name}/index.html"
            page.goto(url, wait_until="networkidle", timeout=20000)
            page.wait_for_timeout(300)

            for idx, lvl in enumerate(levels):
                lid = int(lvl["id"])
                title = str(lvl.get("title") or "")
                sol = lvl["solution"]
                par = len(sol)

                if idx > 0:
                    click_next_or_select_level(page, lid, title)
                    page.wait_for_timeout(120)

                won = False
                moves = None

                # Try built-in Watch AI Solution first
                if trigger_ai_replay(page):
                    deadline = time.monotonic() + 8.0
                    while time.monotonic() < deadline:
                        if check_victory(page):
                            won = True
                            moves = extract_moves(page)
                            break
                        page.wait_for_timeout(60)

                # Fallback: reset and drive via real keyboard presses
                if not won:
                    page.keyboard.press("r")
                    page.wait_for_timeout(80)
                    for step in sol:
                        key = KEY_MAP.get(str(step).upper())
                        if key:
                            page.keyboard.press(key)
                            page.wait_for_timeout(20)
                    page.wait_for_timeout(150)
                    won = check_victory(page)
                    moves = extract_moves(page)

                results.append({"id": lid, "completed": won, "moves": moves})
                status = "PASS" if (won and moves == par) else ("WIN?" if won else "FAIL")
                print(f"  [{run_name}] L{lid:02d} {status} (moves={moves}, par={par})", flush=True)

            browser.close()
    finally:
        if server:
            server.shutdown()
            server.server_close()

    evidence = {
        "browser": "Chromium",
        "timer_speed": 40,
        "results": results,
        "errors": errors,
        "sha256": {
            "index.html": hashlib.sha256(html_path.read_bytes()).hexdigest(),
            "levels.json": hashlib.sha256(levels_path.read_bytes()).hexdigest(),
        },
    }
    out_path = run_dir / "metrics" / "replays.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")

    passed = sum(1 for r, l in zip(results, levels) if r["completed"] and r["moves"] == len(l["solution"]))
    print(f"Saved {out_path}: {passed}/{len(levels)} replays passed at exact par (errors={len(errors)})", flush=True)
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PRISM VAULT index.html replays in headless Chromium")
    parser.add_argument("runs", nargs="+", help="Run folder name(s) under runs/")
    parser.add_argument("--base-url", default=None, help="Existing static server base URL (optional)")
    args = parser.parse_args()
    for name in args.runs:
        verify_run(name, base_url=args.base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
