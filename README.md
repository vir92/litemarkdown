# LiteMarkdown

A small, quiet markdown reader for Linux. Double-click a `.md` file and read it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/dark.png">
  <img alt="LiteMarkdown showing a page with a formula, a diagram and a table" src="docs/light.png">
</picture>

It only reads. There is no editor, no file tree, no account and nothing left running after you close it.

## What it does

- Shows tables, task lists, callouts, front matter and highlighted code with a copy button.
- Draws math (`$x^2$`, `$$…$$`) and Mermaid diagrams, offline. Click a wide diagram to see it full size.
- Updates by itself when the file changes, and keeps your place.
- Opens links to other `.md` files in the same window, with a Back button. `[[Wiki links]]` work too.
- Follows your light or dark theme.
- Prints, or saves a PDF, always in light colours.

## Install

It needs GTK 3, WebKitGTK 4.1, and two Python packages. On Ubuntu 24.04, Linux Mint 22 and newer:

```bash
sudo apt install python3-gi gir1.2-webkit2-4.1 python3-markdown-it python3-pygments
git clone https://github.com/vir92/litemarkdown
cd litemarkdown
./install.sh
```

The installer works for your user only, without `sudo`. It makes LiteMarkdown the default for markdown files and remembers your old default. If a package is missing, it tells you which one and changes nothing.

To update, run `git pull` and `./install.sh` again. To remove it and get your old default back:

```bash
./install.sh uninstall
```

So far it has been tested only on Linux Mint 22.3 (Cinnamon, X11). Reports from other systems are welcome.

## Keys

| Keys | Action |
|---|---|
| `Ctrl+F` | Find |
| `Ctrl+B` | Outline |
| `Ctrl+E` | Open the file in your text editor |
| `Ctrl+O` | Open another file |
| `Ctrl+P` | Print or save a PDF |
| `Ctrl++` `Ctrl+-` `Ctrl+0` | Text size |
| `Alt+Left` | Back |
| `F11` | Full screen |

## Good to know

- Scripts inside a document never run. Images on the web are loaded, as in a browser.
- Files around 1 MB take a few seconds to open.
- An empty `.md` file opens in another app, because Linux doesn't treat empty files as markdown.

## Working on it

The code is in `src`: `render.py` turns markdown into HTML, `app.py` is the window, and `page.css` and `page.js` are the page. Run it without installing, and run the tests, with:

```bash
src/launch.py docs/sample.md
python3 tests/test_render.py
```

## Credits

LiteMarkdown is under the [MIT licence](LICENSE) and was written with Claude Code. It includes unmodified copies of [KaTeX](https://katex.org) 0.16.22 and [Mermaid](https://mermaid.js.org) 11.17.2, both MIT licensed. Parsing is done by [markdown-it-py](https://github.com/executablebooks/markdown-it-py), and highlighting by [Pygments](https://pygments.org).
