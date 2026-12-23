"""Markdown -> HTML for LiteMarkdown. No GTK in here, so it can be tested on its own."""

import html
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from markdown_it import MarkdownIt
from markdown_it.token import Token

MARKDOWN_SUFFIXES = {".md", ".markdown", ".mkd", ".mdown", ".mdwn"}


@dataclass
class Document:
    body: str
    headings: list = field(default_factory=list)  # (level, text, slug)
    has_math: bool = False


def is_markdown(path):
    return Path(path).suffix.lower() in MARKDOWN_SUFFIXES


def decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return data.decode("utf-16", errors="replace")
        return data.decode("cp1252", errors="replace")


def render(text, folder):
    """Render markdown text. `folder` is where relative [[wiki links]] are looked up."""
    text = text.replace("\r\n", "\n")
    meta, text = _split_front_matter(text)
    md = _parser()
    env = {"folder": Path(folder), "math": False}
    tokens = md.parse(text, env)
    headings = _number_headings(tokens)
    tokens = _alerts(tokens)
    for i, token in enumerate(tokens):
        if token.type == "inline" and token.children:
            if i >= 2 and tokens[i - 2].type == "list_item_open":
                _task_item(tokens[i - 2], token)
            token.children = _autolink(token.children)
    body = meta + md.renderer.render(tokens, md.options, env)
    return Document(body, headings, env["math"])


@lru_cache(maxsize=1)
def _parser():
    md = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    md.validateLink = lambda url: not re.match(
        r"\s*(javascript|vbscript|data(?!:image/)):", url, re.I
    )
    md.inline.ruler.before("escape", "math_inline", _math_inline)
    md.inline.ruler.before("link", "wikilink", _wikilink)
    md.block.ruler.before(
        "fence", "math_block", _math_block, {"alt": ["paragraph", "blockquote", "list"]}
    )
    rules = {
        "fence": lambda s, t, i, o, e: _code(t[i].content, t[i].info.strip()),
        "code_block": lambda s, t, i, o, e: _code(t[i].content, ""),
        "table_open": lambda s, t, i, o, e: '<div class="table"><table>\n',
        "table_close": lambda s, t, i, o, e: "</table></div>\n",
        "math_inline": _render_math,
        "math_block": _render_math,
    }
    for name, rule in rules.items():
        md.add_render_rule(name, rule)
    return md


# ---- front matter ---------------------------------------------------------

_FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.S)


def _split_front_matter(text):
    match = _FRONT.match(text)
    if not match or not re.match(r"\s*(#|[\w\"'][^:\n]*:)", match[1]):
        return "", text
    rows = []
    for line in match[1].split("\n"):
        pair = re.match(r"([\w\"'][^:]*):(?:\s+(.*))?$", line)
        if pair:
            rows.append([pair[1].strip("\"'"), (pair[2] or "").strip().strip("\"'")])
        elif rows and line.strip():
            rows[-1][1] += "\n" + line
    items = "".join(
        f"<dt>{html.escape(k)}</dt><dd>{html.escape(v.strip(chr(10)))}</dd>" for k, v in rows
    )
    block = f'<details class="meta"><summary>Properties</summary><dl>{items}</dl></details>\n'
    return block, text[match.end():]


# ---- code -----------------------------------------------------------------


@lru_cache(maxsize=64)
def _lexer(lang):
    from pygments.lexers import get_lexer_by_name
    from pygments.util import ClassNotFound

    try:
        return get_lexer_by_name(lang, stripnl=False)
    except ClassNotFound:
        return None


def _code(code, info):
    lang = re.split(r"[\s{,:]", info, maxsplit=1)[0].lower() if info else ""
    lexer = _lexer(lang) if lang and len(code) < 200_000 else None
    if lexer:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter

        body = highlight(code, lexer, HtmlFormatter(nowrap=True))
    else:
        body = html.escape(code)
    return f'<div class="code" data-lang="{html.escape(lang)}"><pre><code>{body}</code></pre></div>\n'


# ---- headings, alerts, tasks, bare links ----------------------------------


def _plain(inline):
    parts = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline", "math_inline"):
            parts.append(child.content)
        elif child.type == "image":
            parts.append(_plain(child))
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return "".join(parts).strip()


def _number_headings(tokens):
    """Give headings GitHub-style ids so #anchors work, and collect the outline."""
    seen, outline = {}, []
    for i, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        text = _plain(tokens[i + 1])
        slug = slugify(text) or "section"
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        if count:
            slug = f"{slug}-{count}"
        token.attrSet("id", slug)
        if text:
            outline.append((int(token.tag[1]), text, slug))
    return outline


def slugify(text):
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


_ALERT = re.compile(r"\[!(\w+)\][+-]?[ \t]*(.*)")
_ALERT_KIND = {
    "tip": "tip", "success": "tip", "hint": "tip", "check": "tip", "done": "tip",
    "important": "important", "example": "important",
    "warning": "warning", "attention": "warning", "question": "warning",
    "caution": "caution", "danger": "caution", "error": "caution", "bug": "caution",
    "failure": "caution",
}


def _alerts(tokens):
    """Turn `> [!NOTE]` quotes into callouts."""
    out, i = [], 0
    while i < len(tokens):
        token = tokens[i]
        out.append(token)
        i += 1
        if token.type != "blockquote_open" or i + 1 >= len(tokens):
            continue
        inline = tokens[i + 1]
        match = _ALERT.match(inline.content) if inline.type == "inline" else None
        if not match:
            continue
        kind = match[1].lower()
        token.attrSet("class", f"alert {_ALERT_KIND.get(kind, 'note')}")
        title = Token("html_block", "", 0)
        title.content = f'<p class="alert-title">{html.escape(match[2] or kind.capitalize())}</p>\n'
        out.append(title)
        breaks = [n for n, c in enumerate(inline.children) if c.type in ("softbreak", "hardbreak")]
        if breaks:
            inline.children = inline.children[breaks[0] + 1:]
        else:
            i += 3  # the marker was the whole paragraph
    return out


def _task_item(item, inline):
    first = inline.children[0]
    match = re.match(r"\[([ xX])\]\s+", first.content) if first.type == "text" else None
    if not match:
        return
    first.content = first.content[match.end():]
    box = Token("html_inline", "", 0)
    box.content = f'<input type="checkbox" disabled{"" if match[1] == " " else " checked"}>'
    inline.children.insert(0, box)
    item.attrSet("class", "task")


_URL = re.compile(r"https?://[^\s<>\"`]+")


def _autolink(children):
    out, depth = [], 0
    for child in children:
        if child.type == "link_open" or (child.type == "html_inline" and child.content[:2].lower() == "<a"):
            depth += 1
        elif child.type == "link_close" or (child.type == "html_inline" and child.content[:3].lower() == "</a"):
            depth -= 1
        if child.type != "text" or depth > 0 or "://" not in child.content:
            out.append(child)
            continue
        text, last = child.content, 0
        for match in _URL.finditer(text):
            url = match[0].rstrip(".,;:!?'*_")
            while url.endswith(")") and url.count(")") > url.count("("):
                url = url[:-1]
            out += [_text(text[last:match.start()]), _link(url, url)]
            last = match.start() + len(url)
        out.append(_text(text[last:]))
    return out


def _text(content):
    token = Token("text", "", 0)
    token.content = content
    return token


def _link(url, label):
    token = Token("html_inline", "", 0)
    token.content = f'<a href="{html.escape(url)}">{html.escape(label)}</a>'
    return token


# ---- [[wiki links]] -------------------------------------------------------

_WIKI = re.compile(r"(!?)\[\[([^\[\]|\n]+)(?:\|([^\[\]\n]+))?\]\]")


def _wikilink(state, silent):
    match = _WIKI.match(state.src, state.pos)
    if not match:
        return False
    embed, target, alias = match[1], match[2].strip(), match[3]
    name, _, anchor = target.partition("#")
    path = _find_note(state.env["folder"], name)
    if not path:
        return False
    if not silent:
        url = "file://" + quote(str(path))
        if embed and not is_markdown(path):
            token = state.push("html_inline", "", 0)
            width = f' width="{alias}"' if alias and alias.isdigit() else ""
            token.content = f'<img src="{html.escape(url)}" alt="{html.escape(name)}"{width}>'
        else:
            url += f"#{quote(slugify(anchor))}" if anchor else ""
            state.push("html_inline", "", 0).content = _link(url, alias or target).content
    state.pos = match.end()
    return True


def _find_note(folder, name):
    if not name:
        return None
    roots = [folder] + [p for p in folder.parents if (p / ".obsidian").is_dir()][:1]
    for root in roots:
        for candidate in (root / name, root / f"{name}.md"):
            try:
                if candidate.is_file():
                    return candidate.resolve()
            except OSError:
                return None
    return None


# ---- math -----------------------------------------------------------------
# $x$ and $$x$$, plus \(x\) and \[x\] when the content really looks like TeX.

_DOLLAR = re.compile(r"\$(?=[^\s$])((?:\\.|[^$\\\n])*?(?:\\.|[^\s$\\]))\$(?![\w${])")
_DOUBLE = re.compile(r"\$\$(.+?)\$\$", re.S)
_PAREN = re.compile(r"\\\((.+?)\\\)", re.S)
_BRACKET = re.compile(r"\\\[(.+?)\\\]", re.S)
_TEXISH = re.compile(r"[\\^_=]")
_TEX_WORDS = re.compile(r"\\(?:text|mathrm|operatorname)\s*\{[^}]*\}|\\[a-zA-Z]+")
_PROSE = re.compile(r"[A-Za-z]{3,}[^A-Za-z]{1,4}[A-Za-z]{2,}")


def _math_inline(state, silent):
    src, pos = state.src, state.pos
    if src[pos] == "$":
        display = src.startswith("$$", pos)
        match = (_DOUBLE if display else _DOLLAR).match(src, pos)
        if match and not display and _PROSE.search(_TEX_WORDS.sub(" ", match[1])):
            return False  # "$9 tool, up from A$" is money, not math
    elif src[pos] == "\\":
        display = src.startswith("\\[", pos)
        match = (_BRACKET if display else _PAREN).match(src, pos)
        if match and not _TEXISH.search(match[1]):
            return False
    else:
        return False
    if not match or match.end() > state.posMax:
        return False
    if not silent:
        token = state.push("math_inline", "", 0)
        token.content = match[1].strip()
        token.meta = {"display": display}
    state.pos = match.end()
    return True


def _math_block(state, start, end, silent):
    if state.is_code_block(start):
        return False
    first = state.src[state.bMarks[start] + state.tShift[start]:state.eMarks[start]].rstrip()
    if first.startswith("$$"):
        close = "$$"
    elif first.startswith("\\["):
        close = "\\]"
    else:
        return False
    first, line, lines = first[2:], start, []
    if close in first:
        if not first.endswith(close):
            return False
        lines.append(first[:-2])
    else:
        lines.append(first)
        while True:
            line += 1
            if line >= end or (state.sCount[line] < state.blkIndent and not state.isEmpty(line)):
                return False
            text = state.src[state.bMarks[line] + state.tShift[line]:state.eMarks[line]].rstrip()
            if text.endswith(close):
                lines.append(text[:-2])
                break
            lines.append(text)
    tex = "\n".join(lines).strip()
    if not tex or (close == "\\]" and not _TEXISH.search(tex)):
        return False
    if silent:
        return True
    token = state.push("math_block", "", 0)
    token.content = tex
    token.meta = {"display": True}
    token.map = [start, line + 1]
    state.line = line + 1
    return True


def _render_math(renderer, tokens, i, options, env):
    env["math"] = True
    token = tokens[i]
    display = token.meta["display"]
    tag = "div" if token.type == "math_block" else "span"
    flag = " data-display" if display else ""
    return f'<{tag} class="math"{flag}>{html.escape(token.content)}</{tag}>'
