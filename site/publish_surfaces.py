"""Add the childcare deserts post to every bergstromgis.com surface that lists posts.

Safe to re-run: each step checks whether the post is already there. Following the
site's publish checklist, the homepage "Latest" grid and the calendar dates are
regenerated from blog.html rather than edited by hand, so they can't drift.
"""
import re
from pathlib import Path

DOCS = Path.home() / "gis-portfolio" / "docs"
HREF = "work/chicagoland-childcare-deserts.html"
DATE, DATE_LONG = "2026-12-14", "December 14, 2026"
RFC822 = "Mon, 14 Dec 2026 20:00:00 GMT"   # later than the speed cameras post the same day
TITLE = "Chicagoland's Childcare Deserts Are in the Suburbs, and the Middle Class Is Hit Hardest"
BLURB = ("About 1 in 4 kids under 5 in Chicagoland lives in a childcare desert, even with a 10-minute drive. "
         "The deserts are mostly in the suburbs, middle-income neighborhoods have it worst, and half of suburban "
         "households without a car can't reach enough licensed childcare by transit.")
ALT = ("Dark map of the six Chicagoland counties by census tract, blue where there is enough licensed childcare "
       "within a 10-minute drive and orange where there isn't. Large orange areas cover McHenry, Kane and Will.")


def card(with_date):
    date_attr = f' data-date="{DATE}"' if with_date else ""
    return f"""      <article class="project-card"{date_attr}>
        <div class="card-media">
          <a href="{HREF}"><img src="images/chicagoland-childcare-deserts.jpg" alt="{ALT}"></a>
        </div>
        <div class="card-body">
          <span class="post-date">{DATE_LONG}</span>
          <span class="tag tag-personal">Personal &mdash; Data story</span>
          <h3>{TITLE}</h3>
          <p>{BLURB}</p>
          <a class="card-link" href="{HREF}">
            Read the story <span aria-hidden="true">&rarr;</span>
          </a>
        </div>
      </article>
"""


def blog():
    p = DOCS / "blog.html"; s = p.read_text()
    if HREF in s:
        return "blog.html: already listed"
    anchor = '<div class="project-grid" id="postGrid">\n\n'
    assert s.count(anchor) == 1
    p.write_text(s.replace(anchor, anchor + card(True)))
    return "blog.html: card added at the top"


def rss():
    p = DOCS / "rss.xml"; s = p.read_text()
    if HREF in s:
        return "rss.xml: already listed"
    item = f"""    <item>
      <title>{TITLE}</title>
      <link>https://bergstromgis.com/{HREF}</link>
      <guid isPermaLink="true">https://bergstromgis.com/{HREF}</guid>
      <pubDate>{RFC822}</pubDate>
      <description>{BLURB}</description>
    </item>
"""
    s = re.sub(r"<lastBuildDate>.*?</lastBuildDate>", f"<lastBuildDate>{RFC822}</lastBuildDate>", s, count=1)
    i = s.index("    <item>")
    p.write_text(s[:i] + item + s[i:])
    return "rss.xml: item added, lastBuildDate bumped"


def blog_cards():
    s = (DOCS / "blog.html").read_text()
    return re.findall(r"      <article class=\"project-card\" data-date=\"[^\"]+\">.*?</article>\n", s, re.S)


def homepage():
    p = DOCS / "index.html"; s = p.read_text()
    a = s.index('<div class="project-grid">', s.index('aria-label="Latest posts"')) + len('<div class="project-grid">')
    b = s.index("        </div>\n\n        <p class=\"see-all\">", a)
    latest = [re.sub(r' data-date="[^"]+"', "", c) for c in blog_cards()[:6]]
    p.write_text(s[:a] + "\n\n" + "".join(latest) + s[b:])
    titles = [re.search(r"<h3>(.*?)</h3>", c).group(1) for c in latest]
    return "index.html Latest regenerated from blog.html: " + " | ".join(titles)


def calendar():
    p = DOCS / "js" / "blog-post-data.js"; s = p.read_text()
    dates = re.findall(r'data-date="([^"]+)"', (DOCS / "blog.html").read_text())
    body = "window.BLOG_POST_DATES = [\n" + "".join(f'  "{d}",\n' for d in dates).rstrip(",\n") + "\n];"
    s = re.sub(r"window\.BLOG_POST_DATES = \[.*?\];", body, s, flags=re.S)
    p.write_text(s)
    return f"blog-post-data.js: {len(dates)} dates, newest {dates[0]}"


def personal():
    p = DOCS / "work-personal.html"; s = p.read_text()
    if HREF in s:
        return "work-personal.html: already listed"
    i = s.index('      <article class="project-card">')
    c = re.sub(r" *<span class=\"post-date\">.*?</span>\n", "", card(False))
    p.write_text(s[:i] + c + "\n" + s[i:])
    return "work-personal.html: card added at the top"


def sitemap():
    p = DOCS / "sitemap.xml"; s = p.read_text()
    if HREF in s:
        return "sitemap.xml: already listed"
    url = f"  <url>\n    <loc>https://bergstromgis.com/{HREF}</loc>\n    <lastmod>{DATE}</lastmod>\n  </url>\n"
    p.write_text(s.replace("</urlset>", url + "</urlset>"))
    return "sitemap.xml: page added"


if __name__ == "__main__":
    for step in (blog, rss, homepage, calendar, personal, sitemap):
        print(step())
