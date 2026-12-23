"""LiteMarkdown: a small, quiet markdown reader. Start it with launch.py."""

import base64
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit2  # noqa: E402

APP_ID = "io.github.vir92.LiteMarkdown"
SUFFIXES = (".md", ".markdown", ".mkd", ".mdown", ".mdwn")
WORLD = "litemarkdown"
HERE = Path(__file__).resolve().parent
SETTINGS = Path(GLib.get_user_config_dir()) / "litemarkdown" / "settings.json"
DEFAULTS = {"theme": "auto", "zoom": 1.0, "width": 940, "height": 860, "outline": False}

PALETTE = {
    "light": dict(page="#ffffff", text="#24282c", muted="#6a7178", line="#e4e7e9", wash="#f0f2f3", accent="#1f7a55"),
    "dark": dict(page="#1e2022", text="#d3d7da", muted="#959ca3", line="#34383b", wash="#2c2f32", accent="#7cc8a4"),
}

CHROME = """
.reader, .reader headerbar, .reader searchbar, .reader searchbar > revealer > box, .reader .outline, .reader .outline list {
  background: %(page)s; color: %(text)s; }
.reader headerbar { border: none; border-bottom: 1px solid %(page)s; box-shadow: none; min-height: 46px; padding: 0 8px; }
.reader.scrolled headerbar, .reader searchbar > revealer > box { border-bottom: 1px solid %(line)s; box-shadow: none; }
.reader searchbar > revealer > box { padding: 6px 10px; }
.reader headerbar .title { color: %(muted)s; font-weight: 500; }
.reader headerbar button, .reader searchbar button, .reader popover button {
  background: none; border: none; box-shadow: none; color: %(muted)s; border-radius: 8px;
  min-height: 32px; min-width: 32px; padding: 0; }
.reader headerbar button:hover, .reader headerbar button:checked, .reader searchbar button:hover, .reader popover button:hover {
  background: %(wash)s; color: %(text)s; }
.reader button:focus { outline: none; box-shadow: none; }
.reader button:focus:not(:hover) { box-shadow: inset 0 0 0 2px alpha(%(accent)s, 0.55); }
.reader searchbar entry { background: %(wash)s; color: %(text)s; border: none; box-shadow: none; border-radius: 8px; min-height: 32px; }
.reader searchbar label, .reader searchbar entry image { color: %(muted)s; }
.reader .outline { border-right: 1px solid %(line)s; }
.reader .outline row { padding: 5px 10px; margin: 0 8px; border-radius: 7px; background: none; color: %(muted)s; }
.reader .outline row:hover { background: %(wash)s; color: %(text)s; }
.reader .outline row:selected { background: %(wash)s; color: %(accent)s; font-weight: 600; }
.reader popover { background: %(page)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 12px; padding: 8px; }
.reader popover button.row { padding: 0 10px; color: %(text)s; }
.reader popover button.on { background: %(wash)s; color: %(accent)s; font-weight: 600; }
.reader popover .dim, .reader .welcome .dim { color: %(muted)s; }
.reader popover separator { background: %(line)s; margin: 6px 4px; min-height: 1px; }
.reader .welcome { background: %(page)s; }
.reader .welcome .big { font-size: 1.35em; font-weight: 600; color: %(text)s; }
.reader .welcome button { background: none; border: none; box-shadow: none; color: %(text)s; border-radius: 8px; padding: 7px 14px; }
.reader .welcome button:hover { background: %(wash)s; }
.reader .welcome button.main { background: %(accent)s; color: %(page)s; font-weight: 600; padding: 8px 20px; }
"""


def load_settings():
    try:
        return {**DEFAULTS, **json.loads(SETTINGS.read_text())}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def icon_button(icon, tip, cls=Gtk.Button):
    button = cls()
    image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
    image.show()
    button.add(image)
    button.set_tooltip_text(tip)
    button.get_accessible().set_name(tip)
    button.set_valign(Gtk.Align.CENTER)
    return button


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="LiteMarkdown")
        self.app = app
        self.path = None
        self.monitor = None
        self.history = []  # (path, scroll) to go back to
        self.scroll = 0
        self.job = 0
        self.reload_timer = 0
        self.has_katex = False
        self.syncing_outline = False

        self.set_default_size(app.settings["width"], app.settings["height"])
        self.set_icon_name("litemarkdown")
        self.get_style_context().add_class("reader")
        self._build_header()
        self._build_body()
        self._build_shortcuts()
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self._on_drop)
        self.connect("delete-event", self._on_close)
        self.apply_theme()

    # ---- building the window ----

    def _build_header(self):
        bar = Gtk.HeaderBar(show_close_button=True, title="LiteMarkdown", has_subtitle=False)
        self.set_titlebar(bar)
        self.bar = bar

        self.back = icon_button("go-previous-symbolic", "Back (Alt+Left)")
        self.back.connect("clicked", lambda *_: self.go_back())
        self.back.set_no_show_all(True)
        self.outline_button = icon_button("view-list-symbolic", "Outline (Ctrl+B)", Gtk.ToggleButton)
        self.outline_button.connect("toggled", self._on_outline_toggled)
        self.outline_button.set_no_show_all(True)
        bar.pack_start(self.outline_button)
        bar.pack_start(self.back)

        self.menu_button = icon_button("open-menu-symbolic", "Menu", Gtk.MenuButton)
        self.menu_button.set_popover(self._build_menu())
        self.find_button = icon_button("edit-find-symbolic", "Find (Ctrl+F)", Gtk.ToggleButton)
        self.find_button.set_no_show_all(True)
        bar.pack_end(self.menu_button)
        bar.pack_end(self.find_button)

    def _build_menu(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=230)

        zoom = Gtk.Box(homogeneous=True)
        self.zoom_label = Gtk.Button(tooltip_text="Reset size (Ctrl+0)")
        smaller = icon_button("list-remove-symbolic", "Smaller text (Ctrl+−)")
        larger = icon_button("list-add-symbolic", "Larger text (Ctrl++)")
        smaller.connect("clicked", lambda *_: self.app.zoom_by(-0.1))
        larger.connect("clicked", lambda *_: self.app.zoom_by(0.1))
        self.zoom_label.connect("clicked", lambda *_: self.app.set_zoom(1.0))
        for button in (smaller, self.zoom_label, larger):
            zoom.add(button)
        box.add(zoom)

        themes = Gtk.Box(homogeneous=True, spacing=2)
        self.theme_buttons = {}
        for name, label in (("auto", "Auto"), ("light", "Light"), ("dark", "Dark")):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _b, n=name: self.app.set_theme(n))
            self.theme_buttons[name] = button
            themes.add(button)
        box.add(themes)
        box.add(Gtk.Separator())

        self.file_rows = []
        for label, keys, action, needs_file in (
            ("Open…", "Ctrl+O", self.choose_file, False),
            ("Edit", "Ctrl+E", self.edit, True),
            ("Print or save PDF", "Ctrl+P", self.print_page, True),
            ("Show in folder", "", self.show_in_folder, True),
        ):
            row = Gtk.Button()
            row.get_style_context().add_class("row")
            line = Gtk.Box()
            line.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
            hint = Gtk.Label(label=keys)
            hint.get_style_context().add_class("dim")
            line.pack_end(hint, False, False, 0)
            row.add(line)
            row.connect("clicked", lambda _b, run=action: (self.menu_button.get_popover().popdown(), run()))
            if needs_file:
                self.file_rows.append(row)
            box.add(row)

        popover = Gtk.Popover()
        popover.add(box)
        box.show_all()
        popover.connect("map", lambda *_: GLib.idle_add(self.set_focus, None))  # no focus ring until Tab is used
        return popover

    def _build_body(self):
        manager = WebKit2.UserContentManager()
        manager.register_script_message_handler_in_world("litemarkdown", WORLD)
        manager.connect("script-message-received::litemarkdown", self._on_message)
        self.manager = manager
        self._add_script(self.app.js)

        settings = WebKit2.Settings(
            enable_javascript_markup=False,  # documents can't run scripts; only page.js can
            enable_webgl=False,
            enable_webaudio=False,
            enable_media_stream=False,
            enable_page_cache=False,
            enable_smooth_scrolling=True,
            enable_developer_extras=False,
            hardware_acceleration_policy=WebKit2.HardwareAccelerationPolicy.NEVER,
        )
        self.web = WebKit2.WebView(web_context=self.app.web_context, user_content_manager=manager, settings=settings)
        self.web.set_zoom_level(self.app.settings["zoom"])
        self.web.drag_dest_unset()  # let the window take dropped files
        self.web.connect("decide-policy", self._on_navigate)
        self.web.connect("context-menu", self._on_context_menu)

        self.search = Gtk.SearchEntry(width_chars=32, placeholder_text="Find in this file")
        self.matches = Gtk.Label(width_chars=11, xalign=0)
        previous = icon_button("go-up-symbolic", "Previous match (Shift+Enter)")
        following = icon_button("go-down-symbolic", "Next match (Enter)")
        row = Gtk.Box(spacing=6)
        for child in (self.search, previous, following, self.matches):
            row.add(child)
        self.search_bar = Gtk.SearchBar()
        self.search_bar.add(row)
        self.search_bar.connect_entry(self.search)
        self.search_bar.bind_property("search-mode-enabled", self.find_button, "active", 1 | 2)
        self.search_bar.connect("notify::search-mode-enabled", self._on_search_toggled)
        finder = self.web.get_find_controller()
        finder.connect("counted-matches", self._on_counted)
        self.search.connect("search-changed", self._on_search)
        self.search.connect("key-press-event", self._on_search_key)
        previous.connect("clicked", lambda *_: finder.search_previous())
        following.connect("clicked", lambda *_: finder.search_next())

        self.outline = Gtk.ListBox(activate_on_single_click=True)
        self.outline.connect("row-activated", self._on_outline_row)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, width_request=250)
        scroller.get_style_context().add_class("outline")
        self.outline.set_margin_top(6)
        self.outline.set_margin_bottom(16)
        scroller.add(self.outline)
        self.sidebar = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT, transition_duration=160)
        self.sidebar.add(scroller)

        reader = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        reader.pack_start(self.search_bar, False, False, 0)
        columns = Gtk.Box()
        columns.pack_start(self.sidebar, False, False, 0)
        columns.pack_start(self.web, True, True, 0)
        reader.pack_start(columns, True, True, 0)

        self.stack = Gtk.Stack()
        self.stack.add_named(self._build_welcome(), "welcome")
        self.stack.add_named(reader, "reader")
        self.add(self.stack)
        self.stack.show_all()

    def _build_welcome(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        icon = Gtk.Image(icon_name="litemarkdown", pixel_size=72, margin_bottom=10)
        title = Gtk.Label(label="Open a markdown file")
        title.get_style_context().add_class("big")
        hint = Gtk.Label(label="Or drop one anywhere in this window.")
        hint.get_style_context().add_class("dim")
        button = Gtk.Button(label="Choose file", halign=Gtk.Align.CENTER, margin_top=12)
        button.get_style_context().add_class("main")
        button.connect("clicked", lambda *_: self.choose_file())
        for child in (icon, title, hint, button):
            box.add(child)

        recent = self.app.recent_files()
        if recent:
            label = Gtk.Label(label="Recent", margin_top=28)
            label.get_style_context().add_class("dim")
            box.add(label)
            for path in recent:
                row = Gtk.Button(tooltip_text=str(path))
                name = Gtk.Label(label=path.name, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=36)
                place = Gtk.Label(label=path.parent.name, ellipsize=Pango.EllipsizeMode.END, max_width_chars=24)
                place.get_style_context().add_class("dim")
                line = Gtk.Box(spacing=24)
                line.pack_start(name, False, False, 0)
                line.pack_end(place, False, False, 0)
                row.add(line)
                row.connect("clicked", lambda _b, p=path: self.open(p))
                box.add(row)
        outer = Gtk.EventBox()
        outer.get_style_context().add_class("welcome")
        outer.add(box)
        return outer

    def _build_shortcuts(self):
        keys = Gtk.AccelGroup()
        self.add_accel_group(keys)
        for combos, action in (
            ("<Ctrl>o", self.choose_file),
            ("<Ctrl>e", self.edit),
            ("<Ctrl>p", self.print_page),
            ("<Ctrl>f", self.find),
            ("<Ctrl>b F9", lambda: self.outline_button.get_visible() and self.outline_button.clicked()),
            ("<Ctrl>w <Ctrl>q", self.close),
            ("<Ctrl>r F5", self.reload),
            ("<Ctrl>plus <Ctrl>equal <Ctrl>KP_Add", lambda: self.app.zoom_by(0.1)),
            ("<Ctrl>minus <Ctrl>KP_Subtract", lambda: self.app.zoom_by(-0.1)),
            ("<Ctrl>0 <Ctrl>KP_0", lambda: self.app.set_zoom(1.0)),
            ("<Alt>Left", self.go_back),
            ("F11", self.toggle_fullscreen),
        ):
            for combo in combos.split():
                key, mods = Gtk.accelerator_parse(combo)
                keys.connect(key, mods, 0, lambda *_a, run=action: (run(), True)[1])

    # ---- opening files ----

    def open(self, path, anchor="", y=0, remember=False):
        path = Path(path)
        if remember and self.path:
            self.history.append((self.path, self.scroll))
        changed = path != self.path
        self.path = path
        self.back.set_visible(bool(self.history))
        self.find_button.show()
        for row in self.file_rows:
            row.set_sensitive(True)
        self.set_title(f"{path.name} – {path.parent.name or '/'}")  # also what the header shows
        self.bar.set_tooltip_text(str(path))
        self.stack.set_visible_child_name("reader")
        if changed:
            self._watch(path)
            self.search_bar.set_search_mode(False)

        self.job += 1
        job = self.job

        # Big files take a moment to parse, so keep that off the UI thread.
        def work():
            import render  # here rather than at the top, so the window appears sooner

            try:
                document = render.render(render.decode(path.read_bytes()), path.parent)
                if not document.body.strip():
                    document.body = _notice("This file is empty", html.escape(path.name))
                else:
                    GLib.idle_add(self.app.remember, path)
            except OSError as error:
                document = render.Document(_notice("Can’t open this file", f"{html.escape(str(path))}<br>{html.escape(error.strerror or str(error))}"))
            GLib.idle_add(self._show, job, document, anchor, y)

        GLib.Thread.new("render", work)

    def _show(self, job, document, anchor, y):
        if job != self.job:
            return
        if document.has_math and not self.has_katex:
            self._add_katex()
        self._fill_outline(document.headings)
        self.scroll = y
        where = f' data-anchor="{html.escape(anchor)}"' if anchor else f' data-y="{y}"' if y else ""
        katex = f"<style>{self.app.katex()[0]}</style>" if document.has_math else ""
        page = (
            f'<!doctype html><html data-theme="{self.app.theme()}"{where}><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; base-uri \'none\'; '
            "form-action 'none'; img-src file: data: http: https:; media-src file: http: https:; "
            "style-src 'unsafe-inline'\">"
            f"{katex}<style>{self.app.css}</style></head><body><main>{document.body}</main></body></html>"
        )
        self.base = self.path.as_uri()
        self.web.load_html(page, self.base)
        self.web.grab_focus()

    def _add_katex(self):
        self.has_katex = True
        self.manager.remove_all_scripts()
        self._add_script(self.app.katex()[1])
        self._add_script(self.app.js)

    def _add_script(self, source):
        self.manager.add_script(
            WebKit2.UserScript.new_for_world(
                source, WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.END, WORLD, None, None,
            )
        )

    def _watch(self, path):
        if self.monitor:
            self.monitor.cancel()
        try:
            self.monitor = Gio.File.new_for_path(str(path)).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", self._on_file_changed)
        except GLib.Error:
            self.monitor = None

    def _on_file_changed(self, _monitor, _file, _other, event):
        if event in (Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_OUT, Gio.FileMonitorEvent.ATTRIBUTE_CHANGED):
            return
        if self.reload_timer:
            GLib.source_remove(self.reload_timer)
        self.reload_timer = GLib.timeout_add(150, self._reload_soon)

    def _reload_soon(self):
        self.reload_timer = 0
        if self.path.exists():
            self.reload()
        return False

    def reload(self):
        if self.path:
            self.open(self.path, y=self.scroll)

    def go_back(self):
        if self.history:
            path, y = self.history.pop()
            self.open(path, y=y)

    # ---- things happening in the page ----

    def run_js(self, code):
        self.web.evaluate_javascript(code, -1, WORLD, None, None, None, None)

    def _on_message(self, _manager, result):
        message = json.loads(result.get_js_value().to_string())
        if "copy" in message:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(message["copy"], -1)
            return
        if "diagrams" in message:
            self.run_js(self.app.mermaid())
            return
        self.scroll = message["y"]
        style = self.get_style_context()
        (style.add_class if self.scroll > 4 else style.remove_class)("scrolled")
        self._select_heading(message["heading"])

    def _on_navigate(self, _web, decision, kind):
        if kind == WebKit2.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri() or ""
        page, _, anchor = uri.partition("#")
        clicked = action.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
        if page == self.base and kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            decision.use()
            return True
        decision.ignore()
        if clicked:
            self.follow(page, unquote(anchor), uri)
        return True

    def follow(self, page, anchor, uri):
        if not page.startswith("file://"):
            if re.match(r"(https?|mailto):", uri):
                Gtk.show_uri_on_window(self, uri, Gdk.CURRENT_TIME)
            return
        path = Path(unquote(page[7:]))
        if path.suffix.lower() in SUFFIXES and path.is_file():
            self.open(path, anchor=anchor, remember=True)
            return
        if not path.exists():
            self.open(path, remember=True)  # shows the "can't open" page, with Back available
            return
        # Open harmless files directly; anything that could run gets shown in its folder instead.
        kind = Gio.content_type_guess(str(path), None)[0] or ""
        safe = path.is_dir() or kind.startswith(("image/", "audio/", "video/")) or kind in ("application/pdf", "text/plain")
        if safe:
            Gtk.show_uri_on_window(self, path.as_uri(), Gdk.CURRENT_TIME)
        else:
            self.show_in_folder(path)

    def _on_context_menu(self, _web, menu, _event, _hit):
        keep = {
            WebKit2.ContextMenuAction.COPY,
            WebKit2.ContextMenuAction.COPY_LINK_TO_CLIPBOARD,
            WebKit2.ContextMenuAction.COPY_IMAGE_TO_CLIPBOARD,
            WebKit2.ContextMenuAction.SELECT_ALL,
        }
        for item in menu.get_items():
            if item.get_stock_action() not in keep:
                menu.remove(item)
        return menu.get_n_items() == 0

    # ---- outline ----

    def _fill_outline(self, headings):
        self.outline.foreach(lambda row: row.destroy())
        self.rows = {}
        top = min((level for level, _, _ in headings), default=1)
        # A single title at the top shouldn't push everything else in by a step.
        if [level for level, _, _ in headings].count(top) == 1 and len(headings) > 1:
            top += 1
        for level, text, slug in headings:
            depth = max(level - top, 0)
            if depth > 2:
                continue
            label = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, margin_start=depth * 14)
            row = Gtk.ListBoxRow(tooltip_text=text if len(text) > 28 else None)
            row.add(label)
            row.slug = slug
            self.rows[slug] = row
            self.outline.add(row)
        self.outline.show_all()
        useful = len(self.rows) > 1
        self.outline_button.set_visible(useful)
        self.sidebar.set_reveal_child(useful and self.app.settings["outline"])
        self.syncing_outline = True
        self.outline_button.set_active(self.app.settings["outline"])
        self.syncing_outline = False

    def _on_outline_toggled(self, button):
        self.sidebar.set_reveal_child(button.get_active())
        if not self.syncing_outline:
            self.app.settings["outline"] = button.get_active()
            self.app.save_settings()

    def _on_outline_row(self, _list, row):
        self.run_js(f"pageGo({json.dumps(row.slug)})")
        self.web.grab_focus()

    def _select_heading(self, slug):
        row = self.rows.get(slug)
        if not row:
            return
        self.outline.select_row(row)
        view = self.outline.get_adjustment()
        box = row.get_allocation()
        if view and box.height > 1:
            view.clamp_page(box.y - 30, box.y + box.height + 30)

    # ---- find ----

    def find(self):
        if self.path:
            self.search_bar.set_search_mode(True)
            self.search.grab_focus()

    def _on_search_toggled(self, bar, _param):
        if not bar.get_search_mode():
            self.web.get_find_controller().search_finish()
            self.web.grab_focus()

    def _on_search(self, entry):
        finder = self.web.get_find_controller()
        text = entry.get_text()
        if not text:
            finder.search_finish()
            self.matches.set_text("")
            return
        options = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND
        finder.count_matches(text, options, 9999)
        finder.search(text, options, 9999)

    def _on_counted(self, _finder, count):
        self.matches.set_text("No matches" if not count else "1 match" if count == 1 else f"{count} matches")

    def _on_search_key(self, _entry, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            finder = self.web.get_find_controller()
            if event.state & Gdk.ModifierType.SHIFT_MASK:
                finder.search_previous()
            else:
                finder.search_next()
            return True
        return False

    # ---- menu actions ----

    def choose_file(self):
        dialog = Gtk.FileChooserNative.new("Open a markdown file", self, Gtk.FileChooserAction.OPEN, None, None)
        kinds = Gtk.FileFilter()
        kinds.set_name("Markdown")
        for suffix in SUFFIXES:
            kinds.add_pattern(f"*{suffix}")
        everything = Gtk.FileFilter()
        everything.set_name("All files")
        everything.add_pattern("*")
        dialog.add_filter(kinds)
        dialog.add_filter(everything)
        if self.path:
            dialog.set_current_folder(str(self.path.parent))
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            self.open(dialog.get_filename(), remember=True)
        dialog.destroy()

    def edit(self):
        editor = Gio.AppInfo.get_default_for_type("text/plain", False)
        if self.path and editor:
            editor.launch([Gio.File.new_for_path(str(self.path))], None)

    def print_page(self):
        if self.path:
            WebKit2.PrintOperation.new(self.web).run_dialog(self)

    def show_in_folder(self, path=None):
        path = path or self.path
        if not path:
            return
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        try:
            bus.call_sync(
                "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1",
                "ShowItems", GLib.Variant("(ass)", ([path.as_uri()], "")), None, 0, 3000, None,
            )
        except GLib.Error:
            Gtk.show_uri_on_window(self, path.parent.as_uri(), Gdk.CURRENT_TIME)

    def toggle_fullscreen(self):
        state = self.get_window().get_state()
        (self.unfullscreen if state & Gdk.WindowState.FULLSCREEN else self.fullscreen)()

    def _on_drop(self, _widget, context, _x, _y, data, _info, time):
        files = [Gio.File.new_for_uri(uri).get_path() for uri in data.get_uris()]
        files = [f for f in files if f and Path(f).is_file()]
        if files:
            self.open(files[0], remember=True)
            for extra in files[1:]:
                self.app.show_file(extra)
        context.finish(bool(files), False, time)

    def _on_close(self, *_):
        if not self.is_maximized() and not self.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
            self.app.settings["width"], self.app.settings["height"] = self.get_size()
        self.app.save_settings()
        if self.monitor:
            self.monitor.cancel()
        return False

    # ---- look ----

    def apply_theme(self):
        theme = self.app.theme()
        color = Gdk.RGBA()
        color.parse(PALETTE[theme]["page"])
        self.web.set_background_color(color)
        self.run_js(f"document.documentElement.dataset.theme = '{theme}'")
        for name, button in self.theme_buttons.items():
            style = button.get_style_context()
            (style.add_class if name == self.app.settings["theme"] else style.remove_class)("on")
        self.apply_zoom()

    def apply_zoom(self):
        zoom = self.app.settings["zoom"]
        self.web.set_zoom_level(zoom)
        self.zoom_label.set_label(f"{round(zoom * 100)}%")


def _notice(title, detail):
    return f'<div class="notice"><h1>{title}</h1><p>{detail}</p></div>'


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.settings = load_settings()
        self.chrome = Gtk.CssProvider()
        self.katex_parts = None
        self.mermaid_script = ""

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.css = (HERE / "page.css").read_text()
        self.js = (HERE / "page.js").read_text()
        self.web_context = WebKit2.WebContext.new_ephemeral()
        self.web_context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
        gtk = Gtk.Settings.get_default()
        gtk.props.gtk_icon_theme_name = "Adwaita"  # small, so windows open faster than with a big icon theme
        gtk.connect("notify::gtk-theme-name", self._on_system_theme)
        # GNOME says dark with a setting; Cinnamon, Xfce and MATE say it with the theme's name.
        self.scheme = None
        source = Gio.SettingsSchemaSource.get_default()
        schema = source and source.lookup("org.gnome.desktop.interface", True)
        if schema and schema.has_key("color-scheme"):
            self.scheme = Gio.Settings.new("org.gnome.desktop.interface")
            self.scheme.connect("changed::color-scheme", self._on_system_theme)
        self.system_dark = self._is_system_dark()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.chrome, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        )
        self._restyle()

    def do_activate(self):
        window = Window(self)
        for row in window.file_rows:
            row.set_sensitive(False)
        window.show_all()

    def do_open(self, files, _count, _hint):
        for file in files:
            if file.get_path():
                self.show_file(file.get_path())

    def show_file(self, path):
        path = Path(os.path.abspath(path))
        for window in self.get_windows():
            if getattr(window, "path", None) == path:
                window.present()
                return
        window = Window(self)
        window.open(path)
        window.show_all()
        window.present()

    def katex(self):
        """The math renderer as (stylesheet, script). Read only when a document has math.

        Fonts are handed over as raw bytes. Letting WebKit load them, even from data: URLs,
        holds back the first paint by half a second.
        """
        if not self.katex_parts:
            css = (HERE / "katex/katex.min.css").read_text()
            faces = []
            for block in re.findall(r"@font-face\{([^}]*)\}", css):
                file = re.search(r"url\((fonts/[^)]+\.woff2)\)", block)[1]
                name, style, weight = (
                    re.search(rf"font-{key}:\"?([^;\"}}]+)", block)[1] for key in ("family", "style", "weight")
                )
                data = base64.b64encode((HERE / "katex" / file).read_bytes()).decode()
                faces.append([name, {"style": style, "weight": weight}, data])
            script = (HERE / "katex/katex.min.js").read_text() + f";globalThis.pageFonts={json.dumps(faces)};"
            self.katex_parts = re.sub(r"@font-face\{[^}]*\}", "", css), script
        return self.katex_parts

    def mermaid(self):
        if not self.mermaid_script:
            self.mermaid_script = (HERE / "mermaid/mermaid.min.js").read_text() + "\n;pageDraw(); void 0;"
        return self.mermaid_script

    # ---- settings shared by every window ----

    def theme(self):
        choice = self.settings["theme"]
        return choice if choice in PALETTE else "dark" if self.system_dark else "light"

    def set_theme(self, name):
        self.settings["theme"] = name
        self._restyle()
        self.save_settings()

    def _is_system_dark(self):
        gtk = Gtk.Settings.get_default().props
        return bool(
            (self.scheme and self.scheme.get_string("color-scheme") == "prefer-dark")
            or gtk.gtk_application_prefer_dark_theme
            or "dark" in gtk.gtk_theme_name.lower()
        )

    def _on_system_theme(self, *_):
        self.system_dark = self._is_system_dark()
        self._restyle()

    def _restyle(self):
        self.chrome.load_from_data((CHROME % PALETTE[self.theme()]).encode())
        for window in self.get_windows():
            if isinstance(window, Window):
                window.apply_theme()

    def zoom_by(self, step):
        self.set_zoom(self.settings["zoom"] + step)

    def set_zoom(self, zoom):
        self.settings["zoom"] = round(min(max(zoom, 0.6), 2.5), 1)
        for window in self.get_windows():
            if isinstance(window, Window):
                window.apply_zoom()
        self.save_settings()

    def save_settings(self):
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps(self.settings, indent=2))

    def remember(self, path):
        data = Gtk.RecentData()
        data.display_name = path.name
        data.mime_type = "text/markdown"
        data.app_name = "litemarkdown"
        data.app_exec = "litemarkdown %u"
        Gtk.RecentManager.get_default().add_full(path.as_uri(), data)

    def recent_files(self):
        items = [i for i in Gtk.RecentManager.get_default().get_items() if i.get_mime_type() == "text/markdown"]
        items.sort(key=lambda i: i.get_modified(), reverse=True)
        paths = (i.get_uri_display() for i in items if i.is_local())
        return [Path(p) for p in paths if p and os.path.isfile(p)][:5]


def main():
    GLib.set_prgname("litemarkdown")
    GLib.set_application_name("LiteMarkdown")
    Gdk.set_program_class("litemarkdown")
    sys.exit(App().run(sys.argv))
