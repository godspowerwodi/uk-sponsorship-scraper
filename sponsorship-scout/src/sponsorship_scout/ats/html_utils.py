"""
Shared, link-free semantic HTML sanitizer for scraped Job Descriptions.

Preserves clean structural HTML tags (h2, h3, h4, p, ul, ol, li, br, strong, em)
with ALL attributes stripped, removes ALL hyperlinks (<a> tags) and site chrome
(cookie banners, navbars, headers, footers, forms, buttons, scripts, SVGs),
so job detail pages render cleanly without cramped walls of text or boilerplate.
"""

from __future__ import annotations

import html as _html
import re
from typing import Optional
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

_ALLOWED_TAGS = {"h2", "h3", "h4", "p", "ul", "ol", "li", "br", "strong", "em"}
_HEADING_MAP = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h4", "h5": "h4", "h6": "h4"}
_INLINE_MAP = {"b": "strong", "i": "em"}
_DROP_ALWAYS = {
    "script", "style", "noscript", "template", "svg", "iframe", "object", "embed",
    "form", "input", "button", "select", "textarea", "option", "fieldset",
    "img", "picture", "figure", "figcaption", "video", "audio", "source", "canvas",
    "hr", "meta", "link", "title", "head",
}
_DROP_FULL_PAGE = {"nav", "header", "footer", "aside"}
_BLOCK_CHILDREN = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "dl", "table", "div", "section", "article", "blockquote"}

_CHROME_LINK_TEXT_RE = re.compile(
    r"^(?:"
    r"apply\s+for\s+this\s+job|apply\s+now|save\s+this\s+job|print\s+this\s+job|share\s+this\s+job|"
    r"back\s+to\s+(?:search|results|jobs?)|skip\s+to\s+main\s+content|"
    r"display\s+in\s+welsh\s*(?:\(cymraeg\))?|cymraeg|"
    r"accept\s+analytics\s+cookies|do\s+not\s+accept\s+analytics\s+cookies|reject\s+analytics\s+cookies|"
    r"cookie\s+policy|privacy\s+policy|privacy\s+notice|accessibility\s+statement|terms\s+and\s+conditions|"
    r"opens\s+in\s+a\s+new\s+tab|\(opens\s+in\s+a\s+new\s+tab\)"
    r")$",
    re.IGNORECASE,
)

_CHROME_CONTAINER_ATTR_RE = re.compile(
    r"(?:cookie|consent|skip[-_]?link|breadcrumb|back[-_]?link|phase[-_]?banner|"
    r"site[-_]?header|site[-_]?footer|nhsuk[-_]header|nhsuk[-_]footer|nhsuk[-_]breadcrumb|"
    r"nhsuk[-_]back[-_]link|govuk[-_]header|govuk[-_]footer|govuk[-_]phase[-_]banner|"
    r"support[-_]?links|language[-_]?switcher|welsh|social[-_]?share)",
    re.IGNORECASE,
)

_NHS_CHROME_TEXT_RE = re.compile(
    r"(?:cookies\s+on\s+nhs\s+jobs|accept\s+analytics\s+cookies|do\s+not\s+accept\s+analytics\s+cookies|"
    r"support\s+links\s+the\s+following\s+links\s+open\s+in\s+a\s+new\s+tab|"
    r"we['’]ve\s+put\s+some\s+small\s+files\s+called\s+cookies|"
    r"display\s+in\s+welsh\s*\(cymraeg\)|©\s*crown\s+copyright)",
    re.IGNORECASE,
)

_INLINE_NOISE_RE = re.compile(
    r"\s*\(opens\s+in\s+a\s+new\s+tab\)|\bopens\s+in\s+a\s+new\s+tab\b",
    re.IGNORECASE,
)

_HTML_TAG_PROBE_RE = re.compile(r"</?(?:p|div|br|ul|ol|li|h[1-6]|strong|b|em|i|span|table|section|article|dl)\b", re.IGNORECASE)


def _attr_blob(tag: Tag) -> str:
    parts = []
    for k in ("id", "class", "role", "aria-label", "data-testid"):
        val = tag.get(k)
        if isinstance(val, list):
            parts.extend(str(x) for x in val)
        elif val:
            parts.append(str(val))
    return " ".join(parts)


def _convert_dl_to_ul(soup: BeautifulSoup, dl: Tag) -> None:
    """Convert definition lists (<dl><dt>Label</dt><dd>Value</dd></dl>) into clean <ul> items."""
    ul = soup.new_tag("ul")
    current_dt: Optional[str] = None
    items_added = 0

    for child in list(dl.children):
        if not isinstance(child, Tag):
            continue
        name = (child.name or "").lower()
        if name == "div":
            # GOV.UK / NHS summary-list rows wrap <dt>/<dd> inside <div class="nhsuk-summary-list__row">
            dt = child.find("dt")
            dd = child.find("dd")
            dt_text = " ".join(dt.get_text(" ", strip=True).split()) if dt else ""
            dd_text = " ".join(dd.get_text(" ", strip=True).split()) if dd else ""
            if dt_text or dd_text:
                li = soup.new_tag("li")
                if dt_text:
                    st = soup.new_tag("strong")
                    st.string = dt_text.rstrip(":") + ":"
                    li.append(st)
                    if dd_text:
                        li.append(NavigableString(" " + dd_text))
                else:
                    li.string = dd_text
                ul.append(li)
                items_added += 1
        elif name == "dt":
            current_dt = " ".join(child.get_text(" ", strip=True).split())
        elif name == "dd":
            dd_text = " ".join(child.get_text(" ", strip=True).split())
            if current_dt or dd_text:
                li = soup.new_tag("li")
                if current_dt:
                    st = soup.new_tag("strong")
                    st.string = current_dt.rstrip(":") + ":"
                    li.append(st)
                    if dd_text:
                        li.append(NavigableString(" " + dd_text))
                    current_dt = None
                else:
                    li.string = dd_text
                ul.append(li)
                items_added += 1

    if items_added:
        dl.replace_with(ul)
    else:
        dl.decompose()


def _trim_html_cleanly(html_str: str, max_chars: int) -> str:
    if len(html_str) <= max_chars:
        return html_str
    cut = html_str[:max_chars]
    # Prefer cutting at the end of a top-level closing block tag
    last_close = max(
        cut.rfind("</p>"),
        cut.rfind("</ul>"),
        cut.rfind("</ol>"),
        cut.rfind("</h2>"),
        cut.rfind("</h3>"),
        cut.rfind("</h4>"),
    )
    if last_close > int(max_chars * 0.55):
        end_tag = cut.find(">", last_close)
        if end_tag != -1:
            return cut[: end_tag + 1].strip()
    # Fallback: re-parse to auto-close any truncated tags cleanly
    return str(BeautifulSoup(cut, "html.parser")).strip()


def sanitize_jd_html(
    raw_html: Optional[str],
    *,
    is_full_page: bool = False,
    max_chars: int = 24000,
) -> str:
    """
    Sanitize raw ATS or full-page job description HTML into clean, link-free semantic HTML.
    Keeps ONLY: h2, h3, h4, p, ul, ol, li, br, strong, em (zero attributes, zero <a> hyperlinks).
    """
    if not raw_html or not isinstance(raw_html, str):
        return ""

    s = raw_html.strip()
    if not s:
        return ""

    # Unescape double-encoded HTML fragments (e.g. Greenhouse &lt;p&gt;...&lt;/p&gt;)
    if "&lt;" in s and not _HTML_TAG_PROBE_RE.search(s):
        unescaped = _html.unescape(s)
        if _HTML_TAG_PROBE_RE.search(unescaped):
            s = unescaped

    # If the input is pure plain text (no HTML markup), wrap cleanly into <p> paragraphs
    if not _HTML_TAG_PROBE_RE.search(s):
        text = strip_scraped_chrome_plain(_html.unescape(s))
        if not text:
            return ""
        paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        if len(paras) > 1:
            html_out = "\n".join(f"<p>{_html.escape(p)}</p>" for p in paras)
            return _trim_html_cleanly(html_out, max_chars)
        return text[:max_chars]

    soup = BeautifulSoup(s, "html.parser")

    # Remove HTML comments
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()

    # Remove non-content elements always
    for tag_name in _DROP_ALWAYS:
        for el in soup.find_all(tag_name):
            el.decompose()

    if is_full_page:
        for tag_name in _DROP_FULL_PAGE:
            for el in soup.find_all(tag_name):
                el.decompose()

        # Remove cookie banners, skip-links, breadcrumbs, phase banners, Welsh switchers
        for el in list(soup.find_all(True)):
            if not getattr(el, "attrs", None):
                continue
            blob = _attr_blob(el)
            if blob and _CHROME_CONTAINER_ATTR_RE.search(blob):
                el.decompose()

        # Isolate primary content container (<main>, #maincontent, [role="main"], <article>)
        root: Optional[Tag] = None
        for selector in ("main", "#maincontent", "#main-content", '[role="main"]', "article"):
            candidate = soup.select_one(selector)
            if candidate and len(candidate.get_text(" ", strip=True)) >= 200:
                root = candidate
                break
        if root is None and soup.body is not None:
            root = soup.body
        if root is not None:
            soup = BeautifulSoup(str(root), "html.parser")

    # Convert definition lists (<dl>) into readable <ul> items before unwrapping containers
    for dl in list(soup.find_all("dl")):
        _convert_dl_to_ul(soup, dl)

    # Strip ALL hyperlinks (<a>): remove pure chrome/action links, unwrap inline text links
    for a in list(soup.find_all("a")):
        txt = " ".join(a.get_text(" ", strip=True).split())
        if not txt or _CHROME_LINK_TEXT_RE.match(txt):
            a.decompose()
        else:
            a.unwrap()

    # Remove standalone full-page chrome blocks ("Supporting documents", "Apply for this job", cookie blurbs)
    if is_full_page:
        for el in list(soup.find_all(["div", "section", "p", "h1", "h2", "h3", "h4", "li"])):
            if el.parent is None:
                continue
            txt = " ".join(el.get_text(" ", strip=True).split())
            if not txt:
                continue
            if _CHROME_LINK_TEXT_RE.match(txt):
                el.decompose()
                continue
            if len(txt) < 420 and _NHS_CHROME_TEXT_RE.search(txt):
                el.decompose()
                continue

    # Preserve cell boundaries between adjacent <td>/<th> cells in a <tr> before bottom-up unwrapping
    for tr in list(soup.find_all("tr")):
        cells = [
            ch for ch in tr.children
            if isinstance(ch, Tag) and (ch.name or "").lower() in ("td", "th") and ch.get_text(" ", strip=True)
        ]
        for idx_c in range(len(cells) - 1):
            cells[idx_c].insert_after(soup.new_tag("br"))

    # Walk tags bottom-up so inner elements are normalized before outer wrappers
    for tag in reversed(list(soup.find_all(True))):
        if tag.parent is None:
            continue
        name = (tag.name or "").lower()

        if name in _HEADING_MAP:
            tag.name = _HEADING_MAP[name]
            tag.attrs = {}
            # Headings are already bold — unwrap nested <strong>/<em> inside headings
            for inner in tag.find_all(["strong", "b", "em", "i"]):
                inner.unwrap()
            continue

        if name in _INLINE_MAP:
            tag.name = _INLINE_MAP[name]
            tag.attrs = {}
            continue

        if name in _ALLOWED_TAGS:
            tag.attrs = {}
            continue

        # Preserve paragraph boundaries for <div>/<tr>/<section> that hold direct text without block children
        if name in ("div", "tr", "blockquote"):
            has_block_child = any(
                isinstance(ch, Tag) and (ch.name or "").lower() in _BLOCK_CHILDREN
                for ch in tag.children
            )
            txt = " ".join(tag.get_text(" ", strip=True).split())
            if txt and not has_block_child:
                tag.name = "p"
                tag.attrs = {}
                continue

        # Any other tag (span, table, tbody, td, th, u, font, section, article, etc.) -> unwrap
        tag.unwrap()

    # Clean residual "(opens in a new tab)" / noisy spacing in text nodes
    for node in list(soup.find_all(string=True)):
        if isinstance(node, Comment):
            node.extract()
            continue
        cleaned = _INLINE_NOISE_RE.sub("", str(node))
        cleaned = re.sub(r"[ \t\r\n]+", " ", cleaned)
        if cleaned != str(node):
            node.replace_with(NavigableString(cleaned))

    # Drop empty allowed tags (except <br>) bottom-up
    for tag in reversed(list(soup.find_all(True))):
        if tag.parent is None:
            continue
        if tag.name == "br":
            continue
        if not tag.get_text(" ", strip=True):
            tag.decompose()

    # Remove orphaned <li> outside <ul>/<ol> by converting to <p>
    for li in list(soup.find_all("li")):
        if li.parent is None or li.parent.name not in ("ul", "ol"):
            li.name = "p"

    # Serialize cleanly with readable newlines between top-level blocks
    html_out = str(soup).strip()
    # Collapse 3+ consecutive <br/> into a single <br/>
    html_out = re.sub(r"(?:<br\s*/?>\s*){2,}", "<br/>", html_out, flags=re.IGNORECASE)
    # Remove leading/trailing <br/> inside <p> or <li>
    html_out = re.sub(r"<(p|li)>\s*(?:<br\s*/?>\s*)+", r"<\1>", html_out, flags=re.IGNORECASE)
    html_out = re.sub(r"(?:\s*<br\s*/?>)+\s*</(p|li)>", r"</\1>", html_out, flags=re.IGNORECASE)
    # Put clean newlines between adjacent block tags
    html_out = re.sub(r">\s*<(h[2-4]|p|ul|ol)\b", r">\n<\1", html_out)
    html_out = re.sub(r"[ \t]{2,}", " ", html_out).strip()

    # Final safety assertion: ensure zero <a> tags survive
    if "<a " in html_out.lower() or "<a>" in html_out.lower():
        html_out = re.sub(r"</?a\b[^>]*>", "", html_out, flags=re.IGNORECASE)

    return _trim_html_cleanly(html_out, max_chars)


def strip_scraped_chrome_plain(text: Optional[str]) -> str:
    """
    Strip NHS Jobs / GOV.UK cookie banners, Welsh toggles, and footer links from plain text
    (used for legacy flat descriptions during D1 FTS5 indexing and plain-text fallbacks).
    """
    s = str(text or "").strip()
    if not s:
        return ""

    head_probe = s[:2200]
    if re.search(r"cookies\s+on\s+nhs\s+jobs|skip\s+to\s+main\s+content|accept\s+analytics\s+cookies", head_probe, re.IGNORECASE):
        m_apply = re.search(r"\bApply\s+for\s+this\s+job\b", s[:2400], re.IGNORECASE)
        if m_apply:
            s = s[m_apply.end():]
        else:
            m_beta = re.search(r"will\s+help\s+us\s+to\s+improve\s+this\s+service\.?", s[:2000], re.IGNORECASE)
            if m_beta:
                s = s[m_beta.end():]
            else:
                m_sum = re.search(r"\b(?:Job\s+summary|Job\s+overview|Main\s+duties\s+of\s+the\s+job)\b", s[:2200], re.IGNORECASE)
                if m_sum and m_sum.start() > 0:
                    s = s[m_sum.start():]

    m_footer = re.search(
        r"\bSupport\s+links\s+The\s+following\s+links\s+open\s+in\s+a\s+new\s+tab\b|\bPrivacy\s+policy\s+Opens\s+in\s+a\s+new\s+tab\b",
        s,
        re.IGNORECASE,
    )
    if m_footer and m_footer.start() > 120:
        s = s[:m_footer.start()]

    s = re.sub(r"\s*Supporting\s+documents\s+Privacy\s+notice[\s\S]{0,220}?\(opens\s+in\s+a\s+new\s+tab\)\s*", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*©\s*Crown\s+copyright\s*$", "", s, flags=re.IGNORECASE)
    s = _INLINE_NOISE_RE.sub("", s)
    return s.strip()
