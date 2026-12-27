import json
import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
OUT = Path("responsive-output")
OUT.mkdir(exist_ok=True)

VIEWPORTS = [360, 480, 648, 720, 820, 968, 1100, 1200, 1440]
PAGES = [
    ("home", "/"),
    ("prochistka", "/prochistka-kanalizatsii/"),
    ("tseny", "/tseny-na-prochistku-kanalizatsii/"),
    ("gidro", "/gidrodinamicheskaya-prochistka/"),
    ("santekhnika", "/santekhnicheskie-raboty/"),
    ("dom", "/kanalizatsiya-v-chastnom-dome/"),
    ("kvartira", "/zasor-v-kvartire/"),
    ("avariya", "/avarijnaya-prochistka-kruglosutochno/"),
    ("kuhnya", "/zasor-v-rakovine-na-kuhne/"),
    ("vanna", "/zasor-v-vannoj-i-dushe/"),
    ("stoyak", "/stoyak-kanalizatsii-mkd/"),
]

MEASURE = [
    ("hero", ".hero"),
    ("hero_title", ".hero__title"),
    ("hero_subtitle", ".hero__subtitle"),
    ("section", "main .section"),
    ("section_header", ".section__header"),
    ("section_title", ".section__title"),
    ("info_block", ".info-block"),
    ("services_grid", ".services-grid"),
    ("service_card", ".service-card"),
    ("about_preview", ".about-preview"),
    ("content", ".content"),
    ("feedback_form", ".feedback-form"),
    ("work_grid", ".work-grid"),
    ("trust_card", ".trust-card"),
    ("steps", ".steps"),
    ("task_grid", ".task-grid"),
    ("task_steps", ".task-steps"),
    ("price_panel", ".price-panel"),
    ("faq", ".faq"),
    ("footer", ".footer"),
]

def clean(value):
    return re.sub(r"\s+", " ", value or "").strip()

def main():
    rows = []
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, path in PAGES:
            for width in VIEWPORTS:
                context = browser.new_context(
                    viewport={"width": width, "height": 900},
                    device_scale_factor=1,
                    is_mobile=width <= 480,
                    has_touch=width <= 480,
                )
                page = context.new_page()
                row = {
                    "page": name,
                    "path": path,
                    "viewport_width": width,
                    "status": None,
                    "screenshot": None,
                    "metrics": {},
                    "sections": [],
                    "document": {},
                    "error": None,
                }
                try:
                    response = page.goto(urljoin(BASE, path), wait_until="domcontentloaded", timeout=25000)
                    row["status"] = response.status if response else None
                    page.wait_for_timeout(300)
                    page.evaluate("""async () => {
                      document.querySelectorAll('img[loading="lazy"]').forEach(img => { img.loading = 'eager'; });
                      if (document.fonts && document.fonts.ready) await Promise.race([
                        document.fonts.ready,
                        new Promise(resolve => setTimeout(resolve, 2500))
                      ]);
                      for (const img of [...document.images]) {
                        img.scrollIntoView({block: 'center'});
                        if (!img.complete) await Promise.race([
                          new Promise(resolve => {
                            img.addEventListener('load', resolve, {once: true});
                            img.addEventListener('error', resolve, {once: true});
                          }),
                          new Promise(resolve => setTimeout(resolve, 1500))
                        ]);
                      }
                      window.scrollTo(0, 0);
                    }""")
                    page.wait_for_timeout(250)
                    data = page.evaluate("""(specs) => {
                      const round = n => Math.round(n * 10) / 10;
                      const describe = el => {
                        const s = getComputedStyle(el);
                        const r = el.getBoundingClientRect();
                        return {
                          tag: el.tagName.toLowerCase(),
                          className: typeof el.className === 'string' ? el.className : '',
                          top: round(r.top + window.scrollY),
                          height: round(r.height),
                          marginTop: s.marginTop,
                          marginBottom: s.marginBottom,
                          paddingTop: s.paddingTop,
                          paddingBottom: s.paddingBottom,
                          paddingLeft: s.paddingLeft,
                          paddingRight: s.paddingRight,
                          rowGap: s.rowGap,
                          columnGap: s.columnGap,
                          lineHeight: s.lineHeight,
                          fontSize: s.fontSize
                        };
                      };
                      const metrics = {};
                      for (const [name, selector] of specs) {
                        metrics[name] = [...document.querySelectorAll(selector)].slice(0, 12).map(describe);
                      }
                      const sectionEls = [...document.querySelectorAll('main > section, main section.section, main > .hero')];
                      const sections = [];
                      let prevBottom = null;
                      for (const el of sectionEls) {
                        const r = el.getBoundingClientRect();
                        const top = round(r.top + window.scrollY);
                        const bottom = round(top + r.height);
                        const s = getComputedStyle(el);
                        sections.push({
                          className: typeof el.className === 'string' ? el.className : '',
                          top,
                          bottom,
                          height: round(r.height),
                          gapFromPrevious: prevBottom === null ? null : round(top - prevBottom),
                          paddingTop: s.paddingTop,
                          paddingBottom: s.paddingBottom,
                          marginTop: s.marginTop,
                          marginBottom: s.marginBottom
                        });
                        prevBottom = bottom;
                      }
                      return {
                        metrics,
                        sections,
                        document: {
                          viewportWidth: document.documentElement.clientWidth,
                          documentWidth: document.documentElement.scrollWidth,
                          bodyWidth: document.body.scrollWidth,
                          horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
                          bodyHeight: document.documentElement.scrollHeight,
                          title: document.title
                        }
                      };
                    }""", MEASURE)
                    row.update(data)
                    shot = OUT / f"{name}-{width}.png"
                    page.screenshot(path=str(shot), full_page=True, animations="disabled")
                    row["screenshot"] = str(shot)
                except Exception as exc:
                    row["error"] = str(exc)
                    errors.append({"page": name, "width": width, "error": str(exc)})
                rows.append(row)
                context.close()
        browser.close()

    summary = {
        "base": BASE,
        "page_count": len(PAGES),
        "viewport_widths": VIEWPORTS,
        "checks_expected": len(PAGES) * len(VIEWPORTS),
        "checks_completed": sum(1 for r in rows if r["status"] == 200 and not r["error"]),
        "non_200": [{"page": r["page"], "width": r["viewport_width"], "status": r["status"]} for r in rows if r["status"] != 200],
        "errors": errors,
        "horizontal_overflow": [
            {"page": r["page"], "width": r["viewport_width"], "document": r["document"]}
            for r in rows if r.get("document", {}).get("horizontalOverflow")
        ],
        "screenshots": [r["screenshot"] for r in rows if r["screenshot"]],
        "results": rows,
        "note": "Fixed privacy/cookie banner and sticky contact controls are intentionally not classified as overlap defects. Image visibility is not used as a spacing failure signal."
    }
    (OUT / "spacing-report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False, indent=2))
    if summary["errors"] or summary["non_200"] or summary["checks_completed"] != summary["checks_expected"]:
        raise SystemExit("Responsive spacing audit incomplete or has page errors; see spacing-report.json")

if __name__ == "__main__":
    main()
