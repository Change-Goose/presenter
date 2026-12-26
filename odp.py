"""ODP-Export ohne Zusatzpakete: Texte, Bilder, Formen und Notizen. Animationen und Python entfallen."""
import io, re, time, zipfile
from html import escape
from pathlib import Path

NS = " ".join(f'xmlns:{k}="urn:oasis:names:tc:opendocument:xmlns:{v}:1.0"' for k, v in (
    ("office", "office"), ("style", "style"), ("text", "text"), ("draw", "drawing"), ("presentation", "presentation"),
    ("fo", "xsl-fo-compatible"), ("svg", "svg-compatible"))) + ' xmlns:xlink="http://www.w3.org/1999/xlink" office:version="1.2"'
MIME = "application/vnd.oasis.opendocument.presentation"


def _x(s):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(s)))


def build(project, cfg, media, notes=True):
    W, H = project["stage"]["w"], project["stage"]["h"]
    k = 28.0 / W
    pal = cfg["palettes"][cfg["palette"]]
    styles, pages, used = [], [], {}

    def color(v, d):
        c = str(pal.get(v) or {"white": "#ffffff", "black": "#000000"}.get(v) or d)
        return c if re.fullmatch(r"#[0-9a-fA-F]{6}", c) else d

    def style(family, body):
        name = f"s{len(styles)}"
        styles.append(f'<style:style style:name="{name}" style:family="{family}">{body}</style:style>')
        return name

    def box(x, y, w, h):
        return f'svg:x="{x * k:.3f}cm" svg:y="{y * k:.3f}cm" svg:width="{w * k:.3f}cm" svg:height="{h * k:.3f}cm"'

    def graphic(fill=None):
        f = f'draw:fill="solid" draw:fill-color="{fill}"' if fill else 'draw:fill="none"'
        return style("graphic", f'<style:graphic-properties {f} draw:stroke="none" draw:auto-grow-height="false" fo:padding="0cm"/>')

    def image(src, pos):
        f = media / Path(str(src)).name
        if not src or not f.is_file():
            return ""
        used[f.name] = f
        return f'<draw:frame draw:style-name="{graphic()}" {pos}><draw:image xlink:href="Pictures/{_x(f.name)}" xlink:type="simple"/></draw:frame>'

    def text(lines, pos, size, col, align="left", bold=False, italic=False):
        p = style("paragraph", f'<style:paragraph-properties fo:text-align="{align}"/><style:text-properties '
                  f'fo:font-size="{size * k / 2.54 * 72:.1f}pt" fo:color="{col}" fo:font-weight="{"bold" if bold else "normal"}" '
                  f'fo:font-style="{"italic" if italic else "normal"}"/>')
        body = "".join(f'<text:p text:style-name="{p}">{_x(t)}</text:p>' for t in lines)
        return f'<draw:frame draw:style-name="{graphic()}" {pos}><draw:text-box>{body}</draw:text-box></draw:frame>'

    for n, s in enumerate(project["slides"], 1):
        parts = [image(s.get("bgImage"), box(0, 0, W, H))]
        for e in sorted(s.get("elements", []), key=lambda e: e.get("z") or 0):
            if e.get("hidden"):
                continue
            t, pos = e.get("type"), box(e["x"], e["y"], e["w"], e["h"])
            if t == "text":
                vals = {"slide": n, "total": len(project["slides"]), "title": project.get("title", ""), "name": s.get("name", ""),
                        "date": time.strftime("%d.%m.%Y"), "clock": time.strftime("%H:%M")}
                lines = [re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: str(vals.get(m[1], m[0])),
                                re.sub(r"^\s*[-•*]\s+", "• ", re.sub(r"\*\*|__|`", "", ln))) for ln in str(e["text"]).split("\n")]
                parts.append(text(lines, pos, float(e["size"]), color(e["color"], "#000000"), e["align"],
                                  str(e["weight"]) >= "600", e["italic"]))
            elif t == "image":
                parts.append(image(e.get("src"), pos))
            elif t == "shape":
                tag = "ellipse" if e.get("kind") in ("ellipse", "circle") else "rect"
                parts.append(f'<draw:{tag} draw:style-name="{graphic(color(e["fill"], None) if e["fill"] != "transparent" else None)}" {pos}/>')
            elif t != "audio":
                parts.append(text([f"[{t}: nur in PRESENTER abspielbar]"], pos, 32, "#888888", "center"))
        if notes and s.get("notes"):
            body = "".join(f"<text:p>{_x(t)}</text:p>" for t in str(s["notes"]).split("\n"))
            parts.append(f'<presentation:notes><draw:frame presentation:class="notes" svg:x="2cm" svg:y="14cm" svg:width="17cm" svg:height="12cm"><draw:text-box>{body}</draw:text-box></draw:frame></presentation:notes>')
        dp = style("drawing-page", f'<style:drawing-page-properties draw:fill="solid" draw:fill-color="{color(s.get("bg"), color("background", "#ffffff"))}"/>')
        pages.append(f'<draw:page draw:name="page{n}" draw:style-name="{dp}" draw:master-page-name="M">{"".join(parts)}</draw:page>')

    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {NS}><office:automatic-styles>{"".join(styles)}'
               f'</office:automatic-styles><office:body><office:presentation>{"".join(pages)}</office:presentation></office:body></office:document-content>')
    master = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {NS}><office:automatic-styles><style:page-layout style:name="PL">'
              f'<style:page-layout-properties fo:page-width="28cm" fo:page-height="{H * k:.3f}cm" fo:margin="0cm" style:print-orientation="landscape"/>'
              f'</style:page-layout></office:automatic-styles><office:master-styles><style:master-page style:name="M" style:page-layout-name="PL"/></office:master-styles></office:document-styles>')
    entries = "".join(f'<manifest:file-entry manifest:full-path="{_x(p)}" manifest:media-type="{m}"/>' for p, m in
                      [("/", MIME), ("content.xml", "text/xml"), ("styles.xml", "text/xml")] + [(f"Pictures/{n}", "") for n in used])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", MIME, compress_type=zipfile.ZIP_STORED)
        z.writestr("content.xml", content)
        z.writestr("styles.xml", master)
        z.writestr("META-INF/manifest.xml", '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">' + entries + "</manifest:manifest>")
        for n, f in used.items():
            z.write(f, "Pictures/" + n)
    return buf.getvalue()
