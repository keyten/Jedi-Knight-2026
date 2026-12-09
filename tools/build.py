"""Builds the feature cards and modal content of the site.

    python tools/build.py [path/to/OpenJK-rend2/docs]

Reads docs/rendering-features.md and docs/rendering-features/*.md from the
project checkout (by default the sibling OpenJK-rend2 folder), writes
assets/features.js and replaces the markup between the <!-- cards:NAME -->
markers in index.html.
"""
import html
import hashlib
import json
import posixpath
import re
import sys
from pathlib import Path

from cards import FORCE, MEDIA, MOD, REND2, SECTIONS, SKIP

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DOCS = ROOT.parent / "OpenJK-rend2" / "docs"
DOCS_URL = "https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/"


def slug(title):
    """GitHub heading anchor."""
    s = re.sub(r"[^\w\- ]", "", title.lower())
    return s.replace(" ", "-")


class Renderer:
    def __init__(self, features, page_topic):
        self.features = features  # ids of sections shown on the site
        self.page_topic = page_topic  # doc page -> site section that shows it first
        self.page = ""

    def link(self, url):
        if re.match(r"https?://", url):
            return url, True
        path, _, anchor = url.partition("#")
        page = self.page
        if path:
            base = "" if self.page == "index" else "rendering-features"
            full = posixpath.normpath(posixpath.join(base, path))
            m = re.fullmatch(r"rendering-features/([\w-]+)\.md", full)
            if not m:
                return DOCS_URL + full + (f"#{anchor}" if anchor else ""), True
            page = m.group(1)
        fid = f"{page}/{anchor}" if anchor else None
        if fid in self.features:
            return f"#f/{fid}", False
        if not anchor and page in self.page_topic:
            return f"#topic-{self.page_topic[page]}", False
        return DOCS_URL + f"rendering-features/{page}.md" + (f"#{anchor}" if anchor else ""), True

    def inline(self, text):
        text = html.escape(text, quote=False)
        text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
        text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)

        def link(m):
            href, external = self.link(html.unescape(m.group(2)))
            ext = ' target="_blank" rel="noopener"' if external else ""
            return f'<a href="{html.escape(href)}"{ext}>{m.group(1)}</a>'

        return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)

    def paragraph(self, text):
        m = re.fullmatch(r"\*\*([^*]+)\*\*", text)
        if m:
            return f"<h4>{html.escape(m.group(1))}</h4>"
        if text.startswith("**How it works.**"):
            rest = self.inline(text[len("**How it works.**"):].strip())
            return f'<div class="how"><h3>How it works</h3><p>{rest}</p></div>'
        cls = ""
        if text.startswith("**Cost:**"):
            cls = "cost"
        elif text.startswith("**Mod authors:**"):
            cls = "mod"
        elif text.startswith("Design notes:"):
            cls = "notes"
        elif text.startswith("Needs ") or text.startswith("**Stock maps"):
            cls = "req"
        attr = f' class="{cls}"' if cls else ""
        return f"<p{attr}>{self.inline(text)}</p>"

    def markdown(self, md):
        # Strip gallery examples here: the modal already shows the same images in MEDIA.
        md = re.sub(r"<!-- (gallery|video):.*?<!-- /\1:[^>]* -->", "", md, flags=re.S)
        out, lines, i = [], md.strip("\n").split("\n"), 0
        para, items = [], []

        def flush():
            nonlocal para, items
            if para:
                out.append(self.paragraph(" ".join(para)))
            if items:
                out.append("<ul>" + "".join(f"<li>{self.inline(it)}</li>" for it in items) + "</ul>")
            para, items = [], []

        while i < len(lines):
            line = lines[i]
            fence = re.match(r"^(~~~|```)", line)
            if fence:
                flush()
                body = []
                i += 1
                while i < len(lines) and not lines[i].startswith(fence.group(1)):
                    body.append(lines[i])
                    i += 1
                out.append("<pre><code>" + html.escape("\n".join(body)) + "</code></pre>")
            elif line.startswith("### "):
                flush()
                out.append(f'<h3 class="sub">{self.inline(line[4:].strip())}</h3>')
            elif not line.strip():
                flush()
            elif line.startswith("- "):
                if para:
                    flush()
                items.append(line[2:].strip())
            elif items and line.startswith("  "):
                items[-1] += " " + line.strip()
            else:
                if items:
                    flush()
                para.append(line.strip())
            i += 1
        flush()
        return "\n".join(out)


def read_page(path):
    text = path.read_text(encoding="utf-8")
    head, *parts = re.split(r"^## ", text, flags=re.M)
    title = re.search(r"^# (.+)$", head, flags=re.M).group(1).strip()
    intro = [p.strip() for p in head.split("\n\n")[1:]
             if p.strip() and not p.strip().startswith("[All rendering settings]")]
    sections = {}
    for part in parts:
        name, _, body = part.partition("\n")
        sections[name.strip()] = body
    return title, intro, sections


MOD_SUFFIX = " (mod authors)"
NL = chr(10)


def badges_html(fid):
    out = []
    if fid in REND2:
        out.append(f'<span class="badge badge-rend2" title="{html.escape(REND2[fid])}">Rend2</span>')
    if fid in MOD:
        out.append('<span class="badge badge-mod" title="Only does something with authored maps, effects or shaders">For mod authors</span>')
    return f'<span class="badges">{"".join(out)}</span>' if out else ""


def card_html(fid, title, short, cvar, extra_class="", style=""):
    attrs = f' style="{style}"' if style else ""
    label = f"<code>{html.escape(cvar)}</code>" if cvar else ""
    return (f'<article class="card{extra_class}" data-feature="{fid}" tabindex="0" role="button" '
            f'aria-haspopup="dialog"{attrs}>{badges_html(fid)}<h4>{title}</h4><p>{short}</p>{label}</article>')


def main():
    docs = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DOCS
    names = sorted({page for _, _, _, groups in SECTIONS for _, page, _ in groups for page in [page]})
    pages = {name: read_page(docs / "rendering-features" / f"{name}.md") for name in names}

    errors, ids, listed = [], set(), {name: [] for name in names}
    page_topic = {}
    for sid, _, _, groups in SECTIONS:
        for _, page, cards in groups:
            page_topic.setdefault(page, sid)
            for title, _, _ in cards:
                listed[page].append(title)
                if title in pages[page][2]:
                    fid = f"{page}/{slug(title)}"
                    if fid in ids:
                        errors.append(f"{page}: '{title}' is listed twice")
                    ids.add(fid)
                else:
                    errors.append(f"{page}: '{title}' is not in the doc")
    for fid in list(REND2) + list(MOD):
        if fid not in ids:
            errors.append(f"badge for unknown card {fid}")
    if errors:
        sys.exit(NL.join(errors))
    unlisted = [f"{name}: '{t}'" for name in names for t in pages[name][2]
                if t not in listed[name] and t not in SKIP.get(name, [])]

    r = Renderer(ids, page_topic)
    features = {}

    # Before you start, from the index page
    index_md = (docs / "rendering-features.md").read_text(encoding="utf-8")
    m = re.search(r"^## Before you start\n(.*?)(?=^## )", index_md, flags=re.M | re.S)
    r.page = "index"
    before = r.markdown(m.group(1)) if m else ""

    gfx = ['      <nav class="topics" aria-label="Graphics sections">']
    gfx += [f'        <a href="#topic-{sid}">{html.escape(title)}</a>' for sid, title, _, _ in SECTIONS]
    gfx.append("      </nav>")
    if before:
        gfx += ['      <div class="before">', '        <h3>Before you start</h3>',
                f'        {before}', '      </div>']

    for sid, stitle, intro, groups in SECTIONS:
        gfx.append(f'      <div class="topic" id="topic-{sid}">')
        gfx.append(f"        <h3>{html.escape(stitle)}</h3>")
        gfx.append(f'        <p class="topic-intro">{intro}</p>')
        for gtitle, page, cards in groups:
            r.page = page
            sections = pages[page][2]
            if len(groups) > 1:
                gfx.append(f'        <p class="subgroup">{html.escape(gtitle)}</p>')
            gfx.append('        <div class="grid">')
            for sec_title, short, cvar in cards:
                fid = f"{page}/{slug(sec_title)}"
                shown = sec_title[:-len(MOD_SUFFIX)] if sec_title.endswith(MOD_SUFFIX) else sec_title
                group = stitle if len(groups) == 1 else f"{stitle} · {gtitle}"
                features[fid] = {
                    "group": group, "title": shown, "cvar": cvar or "",
                    "rend2": REND2.get(fid, ""), "mod": fid in MOD,
                    "sections": [{"title": shown, "html": r.markdown(sections[sec_title])}],
                    "media": MEDIA.get(fid, []),
                }
                gfx.append("          " + card_html(fid, html.escape(shown), short, cvar))
            gfx.append("        </div>")
        gfx.append("      </div>")

    force = []
    for card in FORCE:
        features[card["id"]] = {
            "group": "Force powers", "title": card["title"], "cvar": card["cvar"],
            "sections": [{"title": card["title"], "html": r.markdown(card["doc"])}],
            "media": MEDIA.get(card["id"], []),
        }
        force.append("        " + card_html(card["id"], card["title"], card["short"], card["cvar"],
                                            " force", f"--c:var(--{card['color']})"))

    stale = [k for k in MEDIA if k not in features]
    if stale:
        sys.exit("MEDIA for unknown cards: " + ", ".join(stale))

    js = "window.FEATURES = " + json.dumps(features, ensure_ascii=False, indent=1) + ";" + NL
    (ROOT / "assets" / "features.js").write_text(js, encoding="utf-8")

    index = ROOT / "index.html"
    page = index.read_text(encoding="utf-8")
    # Keep cards and their generated modal data on the same version after deployment.
    version = hashlib.sha256(js.encode("utf-8")).hexdigest()[:12]
    page = re.sub(r'assets/features\.js(?:\?v=[a-zA-Z0-9-]+)?',
                  "assets/features.js?v=" + version, page)
    for marker, body in (("graphics", NL.join(gfx)), ("force", NL.join(force))):
        page, n = re.subn(rf"(<!-- cards:{marker} -->\n).*?(\s*<!-- /cards:{marker} -->)",
                          lambda mm: mm.group(1) + body + mm.group(2), page, flags=re.S)
        if n != 1:
            sys.exit(f"marker cards:{marker} not found in index.html")
    index.write_text(page, encoding="utf-8")

    print(f"{len(features)} cards")
    if unlisted:
        print("doc sections not on the site (add them to tools/cards.py or SKIP):")
        print(NL.join("  " + u for u in unlisted))


if __name__ == "__main__":
    main()
