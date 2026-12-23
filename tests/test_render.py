"""Run with: python3 tests/test_render.py"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from render import decode, render  # noqa: E402


def body(text, folder="/tmp"):
    return render(text, folder).body


def has(text, *parts):
    out = body(text)
    for part in parts:
        assert part in out, f"{part!r} not in {out!r}"


def lacks(text, *parts):
    out = body(text)
    for part in parts:
        assert part not in out, f"{part!r} in {out!r}"


def test_headings():
    doc = render("# Hello, World!\n## Same\n## Same\n### `code` & more", "/tmp")
    assert [h[2] for h in doc.headings] == ["hello-world", "same", "same-1", "code--more"], doc.headings
    assert 'id="same-1"' in doc.body


def test_tables_tasks_strike():
    has("|a|b|\n|-|-|\n|1|2|", '<div class="table"><table>', "<td>1</td>", "</table></div>")
    has("- [x] done\n- [ ] todo", '<li class="task">', "disabled checked>done", "disabled>todo")
    lacks("- [link](x) y", "checkbox")
    has("~~gone~~", "<s>gone</s>")


def test_alerts():
    has("> [!WARNING]\n> Hot *stuff*", 'class="alert warning"', "Warning</p>", "<p>Hot <em>stuff</em></p>")
    has("> [!tip] My title\n> body", 'class="alert tip"', "My title</p>", "<p>body</p>")
    has("> [!NOTE]\n>\n> later", 'class="alert note"', "<p>later</p>")
    lacks("> [!NOTE]\n> x", "[!NOTE]")
    has("> plain", "<blockquote>")


def test_front_matter():
    has("---\ntitle: Hi <b>\ntags:\n  - a\n---\n# Doc", "<dt>title</dt><dd>Hi &lt;b&gt;</dd>", "  - a", "<h1")
    has("---\n\ntext\n\n---\n", "<hr", "<p>text</p>")


def test_code():
    has("```python\ndef f(): pass\n```", 'data-lang="python"', '<span class="k">def</span>')
    has("```nonsense\n<b>\n```", "&lt;b&gt;")
    has("    <indented>", "&lt;indented&gt;")
    lacks("```\n$x$\n```", 'class="math"')
    lacks("`$x$`", 'class="math"')


def test_links():
    has("see https://a.com/x_(y). ok", 'href="https://a.com/x_(y)"', "</a>. ok")
    has("(https://a.com/b)", 'href="https://a.com/b"')
    assert body("[https://a.com](https://a.com)").count("<a ") == 1
    assert body('<a href="https://a.com">https://a.com</a>').count("<a ") == 1
    lacks("[x](javascript:alert(1))", "<a ")


def test_math():
    has(r"energy $E = mc^2$ here", '<span class="math">E = mc^2</span>')
    has("$$\nx^2\n\ny\n$$", '<div class="math" data-display>x^2\n\ny</div>')
    has("$$ a < b $$", "a &lt; b")
    has(r"so \(a_1\) and" + "\n\n\\[\nb = 2\n- c\n\\]\n", '<span class="math">a_1</span>', '<div class="math" data-display>b = 2\n- c</div>')
    for money in ("costs $5 and $10", "US$5/US$10", r"\$5 and \$6", "$HOME and $PATH", "A$9 tool.** Extra gain over it, in A$**", "`x`${userId}-${id}", r"f \(see note\) g", r"\[not a link\]"):
        assert not render(money, "/tmp").has_math, money
    for tex in ("$x$", "$ABCD$", r"$\sin\theta \cos\phi$", r"$P_{\text{core loss}} = 5$", "$a + b$", "$2x+1$"):
        assert render(tex, "/tmp").has_math, tex


def test_wikilinks():
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / ".obsidian").mkdir()
        (Path(tmp) / "sub").mkdir()
        (Path(tmp) / "Other Note.md").write_text("x")
        (Path(tmp) / "pic.png").write_bytes(b"")
        out = body("[[Other Note|alias]] [[Other Note#Big Part]] ![[pic.png|200]] [[missing]] a[[0,1]]", f"{tmp}/sub")
        assert 'Other%20Note.md">alias</a>' in out, out
        assert 'Other%20Note.md#big-part"' in out, out
        assert 'pic.png" alt="pic.png" width="200">' in out, out
        assert "[[missing]]" in out and "a[[0,1]]" in out, out


def test_decode():
    assert decode("\ufeffhé".encode()) == "hé"
    assert decode(b"caf\xe9") == "café"
    assert decode("hi".encode("utf-16")) == "hi" or decode("hi".encode("utf-16")).endswith("hi")
    assert "<p>b</p>" in body("a\r\n\r\nb")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
