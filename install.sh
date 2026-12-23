#!/bin/bash
# Installs LiteMarkdown for the current user and makes it the default for markdown files.
#   ./install.sh             install or update
#   ./install.sh uninstall   remove it and put the previous default back
set -e
cd "$(dirname "$0")"
data=${XDG_DATA_HOME:-$HOME/.local/share}
config=${XDG_CONFIG_HOME:-$HOME/.config}
app=$data/litemarkdown
bin=$HOME/.local/bin/litemarkdown
desktop=$data/applications/litemarkdown.desktop
icon=$data/icons/hicolor/scalable/apps/litemarkdown.svg
previous=$config/litemarkdown/previous-default

refresh() {
  update-desktop-database "$data/applications" 2>/dev/null || true
  gtk-update-icon-cache -q -t -f "$data/icons/hicolor" 2>/dev/null || true
}

# Prints the default app for markdown, or sets it when given one.
# GIO is what file managers use; xdg-mime can disagree with it.
default_app() {
  /usr/bin/python3 - "$1" <<'END'
import sys
from gi.repository import Gio
wanted = sys.argv[1]
if not wanted:
    app = Gio.AppInfo.get_default_for_type("text/markdown", False)
    print(app.get_id() if app else "")
for app in Gio.AppInfo.get_all():
    if wanted and app.get_id() == wanted:
        app.set_as_default_for_type("text/markdown")
END
}

# Prints what is missing, one item per line.
missing() {
  if [ ! -x /usr/bin/python3 ]; then echo "Python 3"; return; fi
  /usr/bin/python3 - <<'END'
try:
    import gi
except ImportError:
    print("PyGObject (Python bindings for GTK)")
else:
    try:
        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2
        if (WebKit2.get_major_version(), WebKit2.get_minor_version()) < (2, 40):
            print("WebKitGTK 2.40 or newer")
    except (ImportError, ValueError):
        print("GTK 3 and WebKitGTK 4.1")
try:
    import markdown_it
    if int(markdown_it.__version__.split(".")[0]) < 3:
        print("markdown-it-py 3 or newer (found %s)" % markdown_it.__version__)
except ImportError:
    print("markdown-it-py 3 or newer")
try:
    import pygments
except ImportError:
    print("Pygments")
END
}

if [ "$1" = uninstall ]; then
  rm -rf "$app" "$bin" "$desktop" "$icon"
  if [ -f "$config/mimeapps.list" ]; then
    sed -i -E '/^text\/markdown=/{s/([=;])litemarkdown\.desktop;?/\1/; /=$/d}' "$config/mimeapps.list"
  fi
  if [ -s "$previous" ]; then default_app "$(cat "$previous")" || true; fi
  rm -rf "$config/litemarkdown"
  refresh
  echo "LiteMarkdown removed."
  exit
fi

need=$(missing)
if [ -n "$need" ]; then
  echo "LiteMarkdown needs a few things that aren't installed:"
  echo "$need" | sed 's/^/  - /'
  echo
  if command -v apt >/dev/null; then
    echo "Install them with:"
    echo "  sudo apt install python3-gi gir1.2-webkit2-4.1 python3-markdown-it python3-pygments"
  elif command -v dnf >/dev/null; then
    echo "Install them with:"
    echo "  sudo dnf install python3-gobject gtk3 webkit2gtk4.1 python3-markdown-it-py python3-pygments"
  elif command -v pacman >/dev/null; then
    echo "Install them with:"
    echo "  sudo pacman -S python-gobject gtk3 webkit2gtk-4.1 python-markdown-it-py python-pygments"
  fi
  echo "Then run ./install.sh again. Nothing was changed."
  exit 1
fi

mkdir -p "$HOME/.local/bin" "$config/litemarkdown" "$(dirname "$desktop")" "$(dirname "$icon")"
old=$(default_app)
if [ -n "$old" ] && [ "$old" != litemarkdown.desktop ]; then echo "$old" > "$previous"; fi

rm -rf "$app"
cp -r src "$app"
cp src/litemarkdown.svg "$icon"
ln -sf "$app/launch.py" "$bin"
/usr/bin/python3 -m compileall -q "$app"

cat > "$desktop" <<END
[Desktop Entry]
Type=Application
Name=LiteMarkdown
GenericName=Markdown Reader
Comment=Read markdown files
Exec="$app/launch.py" %F
Icon=litemarkdown
Terminal=false
Categories=Office;Viewer;
MimeType=text/markdown;
Keywords=markdown;md;reader;preview;notes;
StartupWMClass=litemarkdown
StartupNotify=true
END

refresh
default_app litemarkdown.desktop
if [ "$(default_app)" = litemarkdown.desktop ]; then
  echo "LiteMarkdown is installed and opens your markdown files."
else
  echo "LiteMarkdown is installed, but another app is still the default for markdown files."
  echo "To change that, right-click a .md file and choose Open With."
fi
