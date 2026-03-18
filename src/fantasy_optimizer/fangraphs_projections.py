from __future__ import annotations

import csv
import re
import time
from dataclasses import dataclass
from pathlib import Path

from fantasy_optimizer.load_data import DataValidationError


DEFAULT_HITTER_URL = "https://www.fangraphs.com/projections?type=thebatx&stats=bat&statgroup=fantasy"
DEFAULT_PITCHER_URL = "https://www.fangraphs.com/projections?type=atc&stats=pit&statgroup=fantasy"


@dataclass(frozen=True)
class FangraphsProjectionTarget:
    label: str
    url: str
    output_path: str


@dataclass(frozen=True)
class FangraphsProjectionConfig:
    browser_family: str = "chromium"
    browser_channel: str | None = None
    headless: bool = True
    timeout_ms: int = 30_000
    settle_ms: int = 1_250
    max_pages: int = 50
    hitter_url: str = DEFAULT_HITTER_URL
    pitcher_url: str = DEFAULT_PITCHER_URL
    hitter_output: str = "hitter_projections_thebatx.tsv"
    pitcher_output: str = "pitcher_projections_atc.tsv"


class FangraphsScrapeError(RuntimeError):
    """Raised when rendered-table scraping from FanGraphs fails."""


TABLE_SNAPSHOT_SCRIPT = """
() => {
  const clean = (value) => (value || "").replace(/\\s+/g, " ").trim();
  const isVisible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style && style.visibility !== "hidden" && style.display !== "none" && rect.width > 0 && rect.height > 0;
  };
  const tables = [...document.querySelectorAll("table")].filter(isVisible);
  let best = {headers: [], rows: []};
  for (const table of tables) {
    const headers = [...table.querySelectorAll("thead th")].map((cell) => clean(cell.innerText || cell.textContent));
    const rows = [...table.querySelectorAll("tbody tr")]
      .filter(isVisible)
      .map((row) => [...row.querySelectorAll("td,th")].map((cell) => clean(cell.innerText || cell.textContent)));
    if (headers.length >= 3 && rows.length > best.rows.length) {
      best = {headers, rows};
    }
  }
  return best;
}
"""


PAGE_TEXT_SCRIPT = """
() => (document.body && document.body.innerText) ? document.body.innerText : ""
"""


SET_PAGE_SIZE_ALL_SCRIPT = """
() => {
  const clean = (value) => (value || "").replace(/\\s+/g, " ").trim();
  for (const select of document.querySelectorAll("select")) {
    const options = [...select.options];
    const texts = options.map((option) => clean(option.textContent));
    if (!texts.some((text) => /Infinity/i.test(text))) continue;
    if (!texts.some((text) => /^(30|50|100|200)$/i.test(text))) continue;
    const target = options.find((option) => /Infinity/i.test(clean(option.textContent)));
    if (!target) continue;
    select.value = target.value;
    select.dispatchEvent(new Event("input", {bubbles: true}));
    select.dispatchEvent(new Event("change", {bubbles: true}));
    return true;
  }
  return false;
}
"""


CLICK_NEXT_SCRIPT = """
() => {
  const clean = (value) => (value || "").replace(/\\s+/g, " ").trim();
  const isVisible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style && style.visibility !== "hidden" && style.display !== "none" && rect.width > 0 && rect.height > 0;
  };
  const candidates = [...document.querySelectorAll("button, a, [role='button']")].filter(isVisible);
  const rank = (el) => {
    const text = clean(el.innerText || el.textContent);
    const aria = clean(el.getAttribute("aria-label"));
    const title = clean(el.getAttribute("title"));
    const rel = clean(el.getAttribute("rel"));
    const combined = `${text} ${aria} ${title} ${rel}`.trim();
    if (/\\bnext\\b/i.test(combined)) return 3;
    if (/^(>|›|»)$/.test(text)) return 2;
    if (/page next/i.test(combined)) return 2;
    return 0;
  };
  const clickable = candidates
    .map((el) => ({el, score: rank(el)}))
    .filter((item) => item.score > 0 && !item.el.hasAttribute("disabled") && item.el.getAttribute("aria-disabled") !== "true")
    .sort((a, b) => b.score - a.score);
  if (!clickable.length) return false;
  clickable[0].el.click();
  return true;
}
"""


def refresh_fangraphs_projections(
    config: FangraphsProjectionConfig,
    *,
    session_factory=None,
) -> dict[str, str]:
    session_factory = session_factory or PlaywrightFangraphsSession
    targets = [
        FangraphsProjectionTarget("hitters", config.hitter_url, config.hitter_output),
        FangraphsProjectionTarget("pitchers", config.pitcher_url, config.pitcher_output),
    ]
    outputs: dict[str, str] = {}
    with session_factory(config) as session:
        for target in targets:
            headers, rows = session.scrape_table(target.url, max_pages=config.max_pages)
            write_projection_tsv(target.output_path, headers, rows)
            outputs[f"{target.label}_output"] = target.output_path
    return outputs


def write_projection_tsv(path: str | Path, headers: list[str], rows: list[list[str]]) -> None:
    if not headers:
        raise DataValidationError("Cannot write projection TSV without headers.")
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(headers)
        writer.writerows(rows)


def parse_total_results(page_text: str) -> int | None:
    match = re.search(r"\b\d+\s*-\s*\d+\s+of\s+([\d,]+)\s+results\b", page_text, re.IGNORECASE)
    if not match:
        return None
    return int(match.group(1).replace(",", ""))


class PlaywrightFangraphsSession:
    def __init__(self, config: FangraphsProjectionConfig) -> None:
        self.config = config
        self._playwright = None
        self._browser = None
        self._page = None

    def __enter__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise DataValidationError(
                "Playwright is required for FanGraphs projection scraping. Install project dependencies and Playwright browsers first."
            ) from exc

        self._playwright = sync_playwright().start()
        browser_type = getattr(self._playwright, self.config.browser_family, None)
        if browser_type is None:
            raise DataValidationError(f"Unsupported Playwright browser family: {self.config.browser_family}")
        self._browser = browser_type.launch(
            channel=self.config.browser_channel,
            headless=self.config.headless,
        )
        self._page = self._browser.new_page()
        self._page.set_default_timeout(self.config.timeout_ms)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
        self._browser = None
        self._playwright = None
        self._page = None
        return False

    def scrape_table(self, url: str, *, max_pages: int) -> tuple[list[str], list[list[str]]]:
        assert self._page is not None
        try:
            self._page.goto(url, wait_until="commit", timeout=min(self.config.timeout_ms, 12_000))
        except Exception:
            pass
        try:
            self._page.wait_for_load_state("load", timeout=min(self.config.timeout_ms, 10_000))
        except Exception:
            pass
        snapshot = self._wait_for_rows()
        total_results = parse_total_results(self._page.evaluate(PAGE_TEXT_SCRIPT))

        if self._page.evaluate(SET_PAGE_SIZE_ALL_SCRIPT):
            snapshot = self._wait_for_rows(expected_min=max(len(snapshot["rows"]), 1))
            all_rows = dedupe_rows(snapshot["rows"])
            if total_results is None or len(all_rows) >= total_results:
                return snapshot["headers"], all_rows

        headers = snapshot["headers"]
        collected_rows = dedupe_rows(snapshot["rows"])
        seen_row_keys = {_row_key(row) for row in collected_rows}
        seen_first_rows = {_row_key(collected_rows[0])} if collected_rows else set()

        for _ in range(max_pages - 1):
            clicked = self._page.evaluate(CLICK_NEXT_SCRIPT)
            if not clicked:
                break
            previous_first_row = collected_rows[0] if collected_rows else None
            snapshot = self._wait_for_rows(previous_first_row=previous_first_row)
            if snapshot["headers"]:
                headers = snapshot["headers"]
            page_rows = dedupe_rows(snapshot["rows"])
            if not page_rows:
                break
            current_first_key = _row_key(page_rows[0])
            if current_first_key in seen_first_rows:
                break
            seen_first_rows.add(current_first_key)
            for row in page_rows:
                row_key = _row_key(row)
                if row_key not in seen_row_keys:
                    collected_rows.append(row)
                    seen_row_keys.add(row_key)
            if total_results is not None and len(collected_rows) >= total_results:
                break

        if not headers or not collected_rows:
            raise FangraphsScrapeError("FanGraphs table did not render any rows.")
        if total_results is not None and len(collected_rows) < total_results:
            raise FangraphsScrapeError(
                f"Collected {len(collected_rows)} rows from FanGraphs, but the page reported {total_results} results."
            )
        return headers, collected_rows

    def _wait_for_rows(
        self,
        *,
        expected_min: int = 1,
        previous_first_row: list[str] | None = None,
    ) -> dict[str, list]:
        assert self._page is not None
        deadline = time.time() + (self.config.timeout_ms / 1000.0)
        previous_key = _row_key(previous_first_row) if previous_first_row else None
        latest = {"headers": [], "rows": []}
        while time.time() < deadline:
            latest = self._page.evaluate(TABLE_SNAPSHOT_SCRIPT)
            rows = latest.get("rows", [])
            if len(rows) >= expected_min:
                if previous_key is None or not rows or _row_key(rows[0]) != previous_key:
                    time.sleep(self.config.settle_ms / 1000.0)
                    latest = self._page.evaluate(TABLE_SNAPSHOT_SCRIPT)
                    return latest
            time.sleep(0.2)
        raise FangraphsScrapeError("Timed out waiting for FanGraphs projections table to render.")


def dedupe_rows(rows: list[list[str]]) -> list[list[str]]:
    seen: set[tuple[str, ...]] = set()
    deduped: list[list[str]] = []
    for row in rows:
        key = _row_key(row)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


def _row_key(row: list[str] | None) -> tuple[str, ...]:
    if not row:
        return ()
    return tuple(cell.strip() for cell in row)
