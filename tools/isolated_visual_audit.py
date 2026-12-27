import json
import os
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
OUT = Path("audit-output")
OUT.mkdir(exist_ok=True)
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def clean_text(value):
    return re.sub(r"\s+", " ", value or "").strip()


def main():
    session = requests.Session()
    sitemap_response = session.get(BASE + "/sitemap.xml", timeout=20)
    sitemap_response.raise_for_status()
    root = ET.fromstring(sitemap_response.content)
    urls = [node.text.strip() for node in root.findall("sm:url/sm:loc", NS) if node.text]
    urls = list(dict.fromkeys(urls))
    results = []
    broken_internal = []
    screenshots = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for device, viewport in [
            ("desktop", {"width": 1440, "height": 1000}),
            ("mobile", {"width": 390, "height": 844}),
        ]:
            context = browser.new_context(viewport=viewport, device_scale_factor=1)
            page = context.new_page()
            console_errors = []
            page_errors = []
            failed_requests = []
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on("requestfailed", lambda req: failed_requests.append({
                "url": req.url, "failure": req.failure
            }))

            for index, url in enumerate(urls):
                path = urlparse(url).path or "/"
                row = {
                    "device": device,
                    "url": url,
                    "status": None,
                    "title": "",
                    "h1": [],
                    "description": "",
                    "canonical": "",
                    "robots": "",
                    "viewport": "",
                    "horizontal_overflow": None,
                    "images_total": 0,
                    "images_broken": [],
                    "forms": 0,
                    "internal_links": 0,
                    "missing_alt_images": 0,
                    "console_errors": [],
                    "page_errors": [],
                    "failed_requests": [],
                    "error": None,
                }
                # Isolate diagnostics per page so one page's errors do not contaminate another.
                console_errors.clear()
                page_errors.clear()
                failed_requests.clear()
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    row["status"] = response.status if response else None
                    page.wait_for_timeout(500)
                    page.evaluate("""() => { document.querySelectorAll('img[loading=\"lazy\"]').forEach(img => { img.loading = 'eager'; }); }""")
                    page.wait_for_timeout(500)
                    row.update(page.evaluate("""() => {
                      const meta = (name) => document.querySelector('meta[name="' + name + '"]')?.content || '';
                      const canonical = document.querySelector('link[rel="canonical"]')?.href || '';
                      const imgs = [...document.images];
                      const links = [...document.querySelectorAll('a[href]')];
                      return {
                        title: document.title || '',
                        h1: [...document.querySelectorAll('h1')].map(x => (x.innerText || '').trim()).filter(Boolean),
                        description: meta('description'),
                        canonical,
                        robots: meta('robots'),
                        viewport: meta('viewport'),
                        horizontal_overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                        images_total: imgs.length,
                        images_broken: imgs.filter(i => i.complete && i.naturalWidth === 0).map(i => i.currentSrc || i.src).slice(0, 30),
                        forms: document.forms.length,
                        internal_links: links.filter(a => {
                          try { return new URL(a.href).origin === location.origin; } catch(e) { return false; }
                        }).length,
                        missing_alt_images: imgs.filter(i => !i.hasAttribute('alt')).length
                      };
                    }"""))
                    row["console_errors"] = console_errors[:20]
                    row["page_errors"] = page_errors[:20]
                    row["failed_requests"] = failed_requests[:20]

                    if device == "desktop":
                        links = page.locator("a[href]").evaluate_all("""els => els.map(a => a.href)
                          .filter(h => { try { return new URL(h).origin === location.origin; } catch(e) { return false; } })""")
                        for href in sorted(set(links)):
                            try:
                                check = session.get(href, timeout=12, allow_redirects=True)
                                if check.status_code >= 400:
                                    broken_internal.append({"source": url, "target": href, "status": check.status_code})
                            except Exception as exc:
                                broken_internal.append({"source": url, "target": href, "error": str(exc)})

                    if path in (
                        "/", "/prochistka-kanalizatsii/", "/santekhnicheskie-raboty/",
                        "/gidrodinamicheskaya-prochistka/", "/santehnik/", "/o-nas/",
                        "/kontakty/", "/politika-konfidencialnosti/", "/zasor-v-kvartire/",
                        "/zabit-unitaz/", "/zasor-v-rakovine-na-kuhne/", "/zasor-v-vannoj-i-dushe/",
                        "/stoyak-kanalizatsii-mkd/", "/kanalizatsiya-v-chastnom-dome/",
                        "/avarijnaya-prochistka-kruglosutochno/", "/tseny-na-prochistku-kanalizatsii/",
                        "/kak-prochistit-zasor-samomu/", "/prochistka-kanalizatsii-dlya-kafe-i-restoranov/",
                        "/obsluzhivanie-kanalizatsii-po-dogovoru/",
                        "/prochistka-kanalizatsii/baranovichskiy-rayon/",
                        "/santekhnicheskie-raboty/baranovichskiy-rayon/",
                        "/gidrodinamicheskaya-prochistka/baranovichskiy-rayon/",
                    ):
                        page.evaluate("""async () => {
                          for (const img of [...document.images]) {
                            img.loading = 'eager';
                            img.scrollIntoView({block: 'center'});
                            if (!img.complete) {
                              await Promise.race([
                                new Promise(resolve => {
                                  img.addEventListener('load', resolve, {once: true});
                                  img.addEventListener('error', resolve, {once: true});
                                }),
                                new Promise(resolve => setTimeout(resolve, 2000))
                              ]);
                            }
                          }
                          window.scrollTo(0, 0);
                        }""")
                        shot = OUT / f"{device}-{index:03d}.png"
                        page.screenshot(path=str(shot), full_page=True)
                        screenshots.append(str(shot))
                except Exception as exc:
                    row["error"] = str(exc)
                    row["console_errors"] = console_errors[:20]
                    row["page_errors"] = page_errors[:20]
                    row["failed_requests"] = failed_requests[:20]
                results.append(row)
            context.close()
        browser.close()

    desktop = [r for r in results if r["device"] == "desktop"]
    mobile = [r for r in results if r["device"] == "mobile"]
    summary = {
        "base": BASE,
        "sitemap_url_count": len(urls),
        "desktop_pages_tested": len(desktop),
        "mobile_pages_tested": len(mobile),
        "status_counts_desktop": dict(Counter(str(r["status"]) for r in desktop)),
        "status_counts_mobile": dict(Counter(str(r["status"]) for r in mobile)),
        "pages_with_errors": [r for r in results if r["error"] or (r["status"] and r["status"] >= 400)],
        "pages_missing_title": [r["url"] for r in desktop if not r["title"]],
        "pages_missing_h1": [r["url"] for r in desktop if not r["h1"]],
        "pages_multiple_h1": [r["url"] for r in desktop if len(r["h1"]) > 1],
        "pages_missing_description": [r["url"] for r in desktop if not r["description"]],
        "pages_missing_canonical": [r["url"] for r in desktop if not r["canonical"]],
        "pages_without_viewport": [r["url"] for r in mobile if not r["viewport"]],
        "mobile_horizontal_overflow": [r["url"] for r in mobile if r["horizontal_overflow"]],
        "broken_internal_links": broken_internal,
        "broken_images": [{"url": r["url"], "images": r["images_broken"]} for r in desktop if r["images_broken"]],
        "missing_alt": [{"url": r["url"], "count": r["missing_alt_images"]} for r in desktop if r["missing_alt_images"]],
        "console_errors": [{"url": r["url"], "errors": r["console_errors"]} for r in results if r["console_errors"]],
        "page_errors": [{"url": r["url"], "errors": r["page_errors"]} for r in results if r["page_errors"]],
        "failed_requests": [{"url": r["url"], "requests": r["failed_requests"]} for r in results if r["failed_requests"]],
        "screenshots": screenshots,
        "pages": results,
    }
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "pages"}, ensure_ascii=False, indent=2))
    if len(urls) != 83:
        print(f"WARNING: Expected 83 sitemap URLs based on pre-deploy baseline; found {len(urls)}.")
    if summary["pages_with_errors"] or summary["broken_internal_links"]:
        raise SystemExit("Audit detected page or internal-link errors; see report.json")


if __name__ == "__main__":
    main()
