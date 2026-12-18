#!/usr/bin/env python3
"""
IndLan 2.1.6 Desktop IDE
A professional, offline-ready desktop coding environment inspired by VS Code and IDLE.
Supports bilingual Hindi+English IndLan and Python editing, project management,
integrated terminal with interactive input(), step-by-step debugging, and light/dark themes.
"""

import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font as tkfont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lexer import tokenize, LexError
from ind_parser import parse, ParseError
from interpreter import Interpreter, IndLanRuntimeError, IndLanStoppedError, DebugController
from py_bridge import IndLanImportError, register_gui_dispatcher
from ide_components import (
    VERSION,
    THEMES,
    TEMPLATES,
    PROJECT_TEMPLATES,
    SettingsManager,
    ProjectManager,
    CodeFormatter,
    DiagnosticsChecker,
    CodeEditorTab,
)

APP_TITLE = f"IndLan {VERSION} IDE — CODE IN YOUR LANGUAGE."


class _StreamRedirector(io.TextIOBase):
    """Thread-safe stdout/stderr stream forwarding output directly to the IDE callback."""

    def __init__(self, emit_fn):
        super().__init__()
        self._emit_fn = emit_fn

    def write(self, s):
        if s:
            self._emit_fn(s)
        return len(s) if s else 0

    def flush(self):
        pass


class IndLanIDE(tk.Tk):
    """Main Professional Desktop IDE for IndLan 2.1.6."""

    def __init__(self, settings_path=None, initial_folder=None):
        super().__init__()
        self.settings = SettingsManager(settings_path=settings_path)
        self.theme_name = self.settings.get("theme", "dark")
        if self.theme_name not in THEMES:
            self.theme_name = "dark"
        self.theme = THEMES[self.theme_name]

        self.title(APP_TITLE)
        self.geometry("1440x900")
        self.minsize(960, 620)
        self.configure(bg=self.theme["bg"])

        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "indlan_icon.ico")
        if os.path.exists(icon_path):
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass

        # Runtime & debug state
        self.active_interpreter = None
        self.active_debugger = None
        self.active_subproc = None
        self.is_running = False
        self._run_lock = threading.Lock()
        self._waiting_for_input = False
        self._input_queue = queue.Queue()
        self._terminal_input_mark = "end"
        self._shell_history = []
        self._shell_hist_idx = -1

        # Project state
        start_dir = initial_folder or self.settings.get("last_folder", "")
        if not start_dir or not os.path.isdir(start_dir):
            start_dir = os.getcwd()
        self.project_root = os.path.normpath(os.path.abspath(start_dir))
        self.project_meta = ProjectManager.load_project(self.project_root)

        # UI state
        self.sidebar_visible = True
        self.bottom_visible = True
        self.active_sidebar_view = "explorer"
        self._find_bar_visible = False
        self._replace_visible = False
        self._tree_path_map = {}  # tree item id -> full path
        self._diag_after_id = None
        self._last_run_start = 0.0

        self._setup_ttk_styles()
        self._build_menu()
        self._build_toolbar()
        self._build_main_layout()
        self._build_statusbar()
        self._bind_shortcuts()

        # Route GUI calls (e.g. matplotlib.pyplot) from interpreter worker
        # threads onto this Tk main thread. Tkinter objects are not
        # thread-safe, so the worker hands work to a plain queue that the
        # main thread drains via self.after().
        self._gui_call_queue = queue.Queue()
        self._accepting_gui_calls = True
        register_gui_dispatcher(self._dispatch_gui_call)
        self.after(50, self._pump_gui_calls)

        # Initial tab or project open files
        self._restore_initial_tabs()
        self.refresh_explorer()
        self.update_status_bar()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ #
    # Styles & Themes
    # ------------------------------------------------------------------ #

    def _setup_ttk_styles(self):
        t = self.theme
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure("TFrame", background=t["bg"])
        style.configure("Sidebar.TFrame", background=t["sidebar_bg"])
        style.configure("Panel.TFrame", background=t["panel_bg"])

        style.configure("TPanedwindow", background=t["border"])
        style.configure("Sash", sashthickness=4, gripcount=0, background=t["border"])

        style.configure("TNotebook", background=t["tab_bg"], borderwidth=0, tabmargins=[0, 0, 0, 0])
        style.configure(
            "TNotebook.Tab",
            background=t["tab_bg"],
            foreground=t["muted"],
            padding=[14, 6],
            font=("Segoe UI", 9),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", t["tab_active_bg"]), ("active", t["panel_bg"])],
            foreground=[("selected", t["text"]), ("active", t["text"])],
        )

        style.configure(
            "Panel.TNotebook",
            background=t["panel_bg"],
            borderwidth=0,
        )
        style.configure(
            "Panel.TNotebook.Tab",
            background=t["panel_bg"],
            foreground=t["muted"],
            padding=[12, 4],
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
        )
        style.map(
            "Panel.TNotebook.Tab",
            background=[("selected", t["panel_bg"])],
            foreground=[("selected", t["accent"])],
        )

        style.configure(
            "Treeview",
            background=t["sidebar_bg"],
            foreground=t["text"],
            fieldbackground=t["sidebar_bg"],
            borderwidth=0,
            rowheight=24,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=t["panel_bg"],
            foreground=t["muted"],
            borderwidth=0,
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Treeview",
            background=[("selected", t["select_bg"])],
            foreground=[("selected", t["text"])],
        )

        style.configure(
            "TScrollbar",
            background=t["panel_bg"],
            troughcolor=t["bg"],
            borderwidth=0,
            arrowcolor=t["muted"],
        )

    def apply_theme(self, theme_name):
        if theme_name not in THEMES:
            return
        self.theme_name = theme_name
        self.theme = THEMES[theme_name]
        self.settings.set("theme", theme_name)
        self.settings.save()
        t = self.theme

        self.configure(bg=t["bg"])
        self._setup_ttk_styles()
        self._build_menu()

        # Recolor major containers
        self.toolbar.configure(bg=t["toolbar_bg"], highlightbackground=t["border"])
        for w in self._toolbar_buttons:
            kind = getattr(w, "_btn_kind", "normal")
            if kind == "run":
                w.configure(bg=t["accent"], fg="#FFFFFF", activebackground=t["accent2"], activeforeground="#FFFFFF")
            elif kind == "stop":
                w.configure(bg=t["panel_bg"], fg=t["error"], activebackground=t["border"], activeforeground=t["error"])
            elif kind == "sep":
                w.configure(bg=t["border"])
            else:
                w.configure(bg=t["panel_bg"], fg=t["text"], activebackground=t["select_bg"], activeforeground=t["text"])
        self._brand_badge.configure(bg=t["toolbar_bg"], fg=t["accent"])

        self.activity_bar.configure(bg=t["activity_bg"])
        for view_key, btn in self._activity_buttons.items():
            is_active = view_key == self.active_sidebar_view and self.sidebar_visible
            btn.configure(
                bg=t["sidebar_bg"] if is_active else t["activity_bg"],
                fg=t["accent"] if is_active else t["muted"],
                activebackground=t["sidebar_bg"],
                activeforeground=t["accent"],
            )

        self.sidebar.configure(bg=t["sidebar_bg"])
        self._sidebar_header.configure(bg=t["panel_bg"])
        self._sidebar_title.configure(bg=t["panel_bg"], fg=t["text"])
        for vframe in self._sidebar_views.values():
            vframe.configure(bg=t["sidebar_bg"])
        self._recolor_widget_tree(self.sidebar, t["sidebar_bg"], t["text"], t["input_bg"])

        self.editor_container.configure(bg=t["bg"])
        self.find_bar.configure(bg=t["panel_bg"])
        self._recolor_widget_tree(self.find_bar, t["panel_bg"], t["text"], t["input_bg"])

        self.bottom_frame.configure(bg=t["panel_bg"])
        self._bottom_header.configure(bg=t["panel_bg"])
        self._recolor_widget_tree(self._bottom_header, t["panel_bg"], t["text"], t["input_bg"])

        term_font_size = int(self.settings.get("terminal_font_size", 11))
        font_fam = self.settings.get("font_family", "Consolas")
        for txt_widget in (self.terminal, self.output_text, self.debug_log):
            txt_widget.configure(
                bg=t["editor_bg"],
                fg=t["text"],
                insertbackground=t["cursor"],
                selectbackground=t["select_bg"],
                font=(font_fam, term_font_size),
            )
            txt_widget.tag_configure("stdout", foreground=t["text"])
            txt_widget.tag_configure("stderr", foreground=t["error"])
            txt_widget.tag_configure("info", foreground=t["info"])
            txt_widget.tag_configure("success", foreground=t["success"])
            txt_widget.tag_configure("prompt", foreground=t["accent2"])

        self._debug_entry_frame.configure(bg=t["panel_bg"])
        self._debug_prompt_lbl.configure(bg=t["panel_bg"], fg=t["accent"])
        self.debug_expr_entry.configure(bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"])

        self.statusbar.configure(bg=t["accent"] if self.is_running else t["statusbar_bg"])
        for lbl in self._status_labels:
            lbl.configure(
                bg=t["accent"] if self.is_running else t["statusbar_bg"],
                fg="#FFFFFF" if self.is_running else t["muted"],
            )

        for tab in self.get_all_editors():
            tab.apply_theme(t)

        self.update_status_bar()

    def _recolor_widget_tree(self, widget, bg, fg, entry_bg):
        for child in widget.winfo_children():
            cls = child.winfo_class()
            try:
                if cls in ("Frame", "LabelFrame"):
                    child.configure(bg=bg)
                elif cls == "Label":
                    child.configure(bg=bg, fg=fg)
                elif cls == "Button":
                    child.configure(bg=self.theme["panel_bg"], fg=fg, activebackground=self.theme["select_bg"], activeforeground=fg)
                elif cls == "Entry":
                    child.configure(bg=entry_bg, fg=fg, insertbackground=self.theme["cursor"])
                elif cls == "Listbox":
                    child.configure(bg=bg, fg=fg, selectbackground=self.theme["select_bg"])
            except Exception:
                pass
            self._recolor_widget_tree(child, bg, fg, entry_bg)

    # ------------------------------------------------------------------ #
    # Menu & Toolbar
    # ------------------------------------------------------------------ #

    def _build_menu(self):
        t = self.theme
        menubar = tk.Menu(
            self, bg=t["panel_bg"], fg=t["text"],
            activebackground=t["accent"], activeforeground="#FFFFFF", borderwidth=0
        )

        def mk_menu():
            return tk.Menu(
                menubar, tearoff=0, bg=t["sidebar_bg"], fg=t["text"],
                activebackground=t["accent"], activeforeground="#FFFFFF"
            )

        # File Menu
        file_menu = mk_menu()
        file_menu.add_command(label="New File (Ctrl+N)", command=self.new_file)
        file_menu.add_command(label="New Python File", command=lambda: self.new_file(ext=".py"))
        file_menu.add_command(label="Open File... (Ctrl+O)", command=self.open_file)
        file_menu.add_command(label="Open Folder...", command=self.open_folder)
        file_menu.add_separator()
        file_menu.add_command(label="Save (Ctrl+S)", command=self.save_file)
        file_menu.add_command(label="Save As... (Ctrl+Shift+S)", command=self.save_file_as)
        file_menu.add_command(label="Save All", command=self.save_all_files)
        file_menu.add_separator()
        self.recent_menu = mk_menu()
        self._populate_recent_menu()
        file_menu.add_cascade(label="Recent Projects", menu=self.recent_menu)
        file_menu.add_separator()
        file_menu.add_command(label="Close Tab (Ctrl+W)", command=self.close_current_tab)
        file_menu.add_command(label="Exit", command=self.on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        # Edit Menu
        edit_menu = mk_menu()
        edit_menu.add_command(label="Undo (Ctrl+Z)", command=self.undo_action)
        edit_menu.add_command(label="Redo (Ctrl+Y)", command=self.redo_action)
        edit_menu.add_separator()
        edit_menu.add_command(label="Cut (Ctrl+X)", command=lambda: self._editor_event("<<Cut>>"))
        edit_menu.add_command(label="Copy (Ctrl+C)", command=lambda: self._editor_event("<<Copy>>"))
        edit_menu.add_command(label="Paste (Ctrl+V)", command=lambda: self._editor_event("<<Paste>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Find (Ctrl+F)", command=self.show_search)
        edit_menu.add_command(label="Replace (Ctrl+H)", command=self.show_replace)
        edit_menu.add_command(label="Go to Line... (Ctrl+G)", command=self.goto_line_dialog)
        edit_menu.add_command(label="Format Document", command=self.format_current_file)
        menubar.add_cascade(label="Edit", menu=edit_menu)

        # View Menu
        view_menu = mk_menu()
        view_menu.add_command(label="Command Palette... (Ctrl+Shift+P)", command=self.show_command_palette)
        view_menu.add_separator()
        view_menu.add_command(label="Toggle Sidebar", command=self.toggle_sidebar)
        view_menu.add_command(label="Toggle Terminal Panel (Ctrl+`)", command=self.toggle_bottom_panel)
        view_menu.add_command(label="Toggle Word Wrap", command=self.toggle_word_wrap)
        view_menu.add_separator()
        view_menu.add_command(label="Dark Theme", command=lambda: self.apply_theme("dark"))
        view_menu.add_command(label="Light Theme", command=lambda: self.apply_theme("light"))
        view_menu.add_separator()
        view_menu.add_command(label="Zoom In (Ctrl++)", command=self.increase_font)
        view_menu.add_command(label="Zoom Out (Ctrl+-)", command=self.decrease_font)
        view_menu.add_command(label="Reset Zoom (Ctrl+0)", command=self.reset_font)
        view_menu.add_separator()
        view_menu.add_command(label="Next Tab (Ctrl+Tab)", command=self.next_tab)
        view_menu.add_command(label="Previous Tab (Ctrl+Shift+Tab)", command=self.prev_tab)
        menubar.add_cascade(label="View", menu=view_menu)

        # Project Menu
        proj_menu = mk_menu()
        proj_menu.add_command(label="New Project... (Ctrl+Shift+N)", command=self.new_project_dialog)
        proj_menu.add_command(label="Open Project...", command=self.open_folder)
        proj_menu.add_command(label="Import Existing Project...", command=self.import_project_dialog)
        proj_menu.add_command(label="Save Project", command=self.save_project)
        proj_menu.add_command(label="Project Settings...", command=self.project_settings_dialog)
        proj_menu.add_separator()
        proj_menu.add_command(label="Run Project Entry File", command=self.run_project_entry)
        menubar.add_cascade(label="Project", menu=proj_menu)

        # Run Menu
        run_menu = mk_menu()
        run_menu.add_command(label="Run Current File (F5)", command=self.run_code)
        run_menu.add_command(label="Stop Execution (Shift+F5)", command=self.stop_execution)
        run_menu.add_separator()
        run_menu.add_command(label="Clear Terminal", command=self.clear_terminal)
        run_menu.add_command(label="Clear Output", command=self.clear_output)
        menubar.add_cascade(label="Run", menu=run_menu)

        # Debug Menu
        debug_menu = mk_menu()
        debug_menu.add_command(label="Start Debugging", command=self.debug_code)
        debug_menu.add_command(label="Continue", command=self.debug_continue)
        debug_menu.add_command(label="Pause", command=self.debug_pause)
        debug_menu.add_command(label="Stop Debugging (Shift+F5)", command=self.stop_execution)
        debug_menu.add_separator()
        debug_menu.add_command(label="Step Over (F10)", command=self.debug_step_over)
        debug_menu.add_command(label="Step Into (F11)", command=self.debug_step_into)
        debug_menu.add_command(label="Step Out (Shift+F11)", command=self.debug_step_out)
        debug_menu.add_separator()
        debug_menu.add_command(label="Toggle Breakpoint (F9)", command=self.toggle_breakpoint_current)
        menubar.add_cascade(label="Debug", menu=debug_menu)

        # Templates Menu
        tmpl_menu = mk_menu()
        for name in TEMPLATES.keys():
            tmpl_menu.add_command(label=name, command=lambda n=name: self.insert_template(n))
        menubar.add_cascade(label="Templates", menu=tmpl_menu)

        # Settings & Help
        settings_menu = mk_menu()
        settings_menu.add_command(label="Preferences / Settings...", command=self.show_settings_dialog)
        menubar.add_cascade(label="Settings", menu=settings_menu)

        help_menu = mk_menu()
        help_menu.add_command(label="IndLan Language Reference", command=self.show_docs)
        help_menu.add_command(label="Keyboard Shortcuts", command=self.show_shortcuts)
        help_menu.add_command(label=f"About IndLan {VERSION}", command=self.show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.config(menu=menubar)

    def _populate_recent_menu(self):
        self.recent_menu.delete(0, "end")
        recents = self.settings.get("recent_projects", [])
        if not recents:
            self.recent_menu.add_command(label="(No recent projects)", state="disabled")
            return
        for path in recents:
            self.recent_menu.add_command(label=path, command=lambda p=path: self.open_project_folder(p))

    def _build_toolbar(self):
        t = self.theme
        self.toolbar = tk.Frame(self, bg=t["toolbar_bg"], height=40, padx=8, pady=5, highlightthickness=1, highlightbackground=t["border"])
        self.toolbar.pack(side="top", fill="x")
        self._toolbar_buttons = []

        def add_btn(label, cmd, kind="normal", tip=None):
            if kind == "run":
                bg, fg, abg, afg = t["accent"], "#FFFFFF", t["accent2"], "#FFFFFF"
            elif kind == "stop":
                bg, fg, abg, afg = t["panel_bg"], t["error"], t["border"], t["error"]
            else:
                bg, fg, abg, afg = t["panel_bg"], t["text"], t["select_bg"], t["text"]

            btn = tk.Button(
                self.toolbar, text=label, command=cmd,
                bg=bg, fg=fg, activebackground=abg, activeforeground=afg,
                relief="flat", bd=0, padx=9, pady=4,
                font=("Segoe UI", 9, "bold" if kind == "run" else "normal"),
                cursor="hand2",
            )
            btn._btn_kind = kind
            btn.pack(side="left", padx=2)
            self._toolbar_buttons.append(btn)
            return btn

        def add_sep():
            sep = tk.Frame(self.toolbar, width=1, height=22, bg=t["border"])
            sep._btn_kind = "sep"
            sep.pack(side="left", padx=6)
            self._toolbar_buttons.append(sep)

        add_btn("New File", self.new_file)
        add_btn("Open File", self.open_file)
        add_btn("Open Folder", self.open_folder)
        add_btn("Save", self.save_file)
        add_btn("Save All", self.save_all_files)
        add_sep()
        self.run_btn = add_btn("▶ Run", self.run_code, kind="run")
        self.stop_btn = add_btn("■ Stop", self.stop_execution, kind="stop")
        self.debug_btn = add_btn("🐞 Debug", self.debug_code)
        add_sep()
        add_btn("Format", self.format_current_file)
        add_btn("Find", self.show_search)
        add_btn("Terminal", self.toggle_bottom_panel)

        # Debug stepping buttons (shown right of separator)
        add_sep()
        self.dbg_continue_btn = add_btn("▶ Continue", self.debug_continue)
        self.dbg_pause_btn = add_btn("⏸ Pause", self.debug_pause)
        self.dbg_over_btn = add_btn("↷ Over", self.debug_step_over)
        self.dbg_into_btn = add_btn("↓ Into", self.debug_step_into)
        self.dbg_out_btn = add_btn("↑ Out", self.debug_step_out)
        self._set_debug_controls_state(running=False, paused=False)

        self._brand_badge = tk.Label(
            self.toolbar,
            text=f"INDLAN {VERSION}  |  CODE IN YOUR LANGUAGE.",
            bg=t["toolbar_bg"], fg=t["accent"],
            font=("Segoe UI", 9, "bold"),
        )
        self._brand_badge.pack(side="right", padx=8)

    # ------------------------------------------------------------------ #
    # Main Layout: Activity Bar + Sidebar + Editor + Bottom Panel
    # ------------------------------------------------------------------ #

    def _build_main_layout(self):
        t = self.theme
        body = tk.Frame(self, bg=t["bg"])
        body.pack(fill="both", expand=True)

        # Left Activity Bar
        self.activity_bar = tk.Frame(body, bg=t["activity_bg"], width=48)
        self.activity_bar.pack(side="left", fill="y")
        self.activity_bar.pack_propagate(False)

        self._activity_buttons = {}
        activity_items = [
            ("explorer", "📁", "Explorer"),
            ("search", "🔍", "Search in Folder"),
            ("debug", "🐞", "Run & Debug"),
            ("templates", "📦", "Project & Templates"),
        ]
        for key, icon, label in activity_items:
            btn = tk.Button(
                self.activity_bar,
                text=icon,
                command=lambda k=key: self.select_sidebar_view(k),
                bg=t["sidebar_bg"] if key == "explorer" else t["activity_bg"],
                fg=t["accent"] if key == "explorer" else t["muted"],
                activebackground=t["sidebar_bg"],
                activeforeground=t["accent"],
                relief="flat",
                bd=0,
                font=("Segoe UI", 14),
                height=2,
                cursor="hand2",
            )
            btn.pack(fill="x", pady=1)
            self._activity_buttons[key] = btn

        settings_btn = tk.Button(
            self.activity_bar,
            text="⚙",
            command=self.show_settings_dialog,
            bg=t["activity_bg"],
            fg=t["muted"],
            activebackground=t["sidebar_bg"],
            activeforeground=t["accent"],
            relief="flat",
            bd=0,
            font=("Segoe UI", 15),
            height=2,
            cursor="hand2",
        )
        settings_btn.pack(side="bottom", fill="x", pady=4)
        self._activity_buttons["settings"] = settings_btn

        # Resizable PanedWindow: Sidebar | Right Workspace
        self.main_paned = ttk.PanedWindow(body, orient="horizontal")
        self.main_paned.pack(side="left", fill="both", expand=True)

        # Sidebar Container
        self.sidebar = tk.Frame(self.main_paned, bg=t["sidebar_bg"], width=270)
        self.main_paned.add(self.sidebar, weight=0)

        self._sidebar_header = tk.Frame(self.sidebar, bg=t["panel_bg"], height=32)
        self._sidebar_header.pack(fill="x")
        self._sidebar_title = tk.Label(
            self._sidebar_header, text="EXPLORER", bg=t["panel_bg"], fg=t["text"],
            font=("Segoe UI", 9, "bold"), anchor="w"
        )
        self._sidebar_title.pack(side="left", padx=10, pady=6)

        self._sidebar_views = {}
        self._build_explorer_view()
        self._build_search_view()
        self._build_debug_view()
        self._build_templates_view()
        self.select_sidebar_view("explorer", allow_toggle=False)

        # Right Workspace PanedWindow: Editor Area (top) | Bottom Panel (bottom)
        self.workspace_paned = ttk.PanedWindow(self.main_paned, orient="vertical")
        self.main_paned.add(self.workspace_paned, weight=4)

        # Editor Container (Find/Replace Bar + Tabs)
        self.editor_container = tk.Frame(self.workspace_paned, bg=t["bg"])
        self.workspace_paned.add(self.editor_container, weight=3)

        self._build_find_replace_bar()

        self.notebook = ttk.Notebook(self.editor_container)
        self.notebook.pack(fill="both", expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.notebook.bind("<Button-2>", self._on_tab_middle_click)
        self.notebook.bind("<Button-3>", self._on_tab_right_click)

        # Bottom Panel (Terminal, Output, Problems, Debug Console)
        self.bottom_frame = tk.Frame(self.workspace_paned, bg=t["panel_bg"], height=230)
        self.workspace_paned.add(self.bottom_frame, weight=1)
        self._build_bottom_panel()

    def _build_explorer_view(self):
        t = self.theme
        frame = tk.Frame(self.sidebar, bg=t["sidebar_bg"])
        self._sidebar_views["explorer"] = frame

        # Explorer Action Strip
        actions = tk.Frame(frame, bg=t["sidebar_bg"], pady=4, padx=4)
        actions.pack(fill="x")
        for lbl, cmd in [
            ("+ File", self.explorer_new_file),
            ("+ Folder", self.explorer_new_folder),
            ("Rename", self.explorer_rename),
            ("Delete", self.explorer_delete),
            ("↻", self.refresh_explorer),
        ]:
            tk.Button(
                actions, text=lbl, command=cmd,
                bg=t["panel_bg"], fg=t["text"], activebackground=t["select_bg"],
                relief="flat", font=("Segoe UI", 8), padx=5, pady=2, cursor="hand2"
            ).pack(side="left", padx=1)

        self.project_lbl = tk.Label(
            frame, text="", bg=t["sidebar_bg"], fg=t["accent"],
            font=("Segoe UI", 9, "bold"), anchor="w"
        )
        self.project_lbl.pack(fill="x", padx=8, pady=(2, 4))

        tree_wrap = tk.Frame(frame, bg=t["sidebar_bg"])
        tree_wrap.pack(fill="both", expand=True)

        self.file_tree = ttk.Treeview(tree_wrap, show="tree", selectmode="browse")
        y_sc = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.file_tree.yview)
        x_sc = ttk.Scrollbar(frame, orient="horizontal", command=self.file_tree.xview)
        self.file_tree.configure(yscrollcommand=y_sc.set, xscrollcommand=x_sc.set)

        y_sc.pack(side="right", fill="y")
        self.file_tree.pack(side="left", fill="both", expand=True)
        x_sc.pack(side="bottom", fill="x")

        self.file_tree.bind("<<TreeviewOpen>>", self._on_tree_expand)
        self.file_tree.bind("<Double-Button-1>", self._on_tree_double_click)
        self.file_tree.bind("<Return>", self._on_tree_double_click)
        self.file_tree.bind("<Button-3>", self._on_tree_context_menu)

        self.tree_menu = tk.Menu(
            self, tearoff=0, bg=t["sidebar_bg"], fg=t["text"],
            activebackground=t["accent"], activeforeground="#FFFFFF"
        )
        self.tree_menu.add_command(label="Open File", command=self._open_selected_tree_file)
        self.tree_menu.add_command(label="Run File", command=self._run_selected_tree_file)
        self.tree_menu.add_separator()
        self.tree_menu.add_command(label="New File...", command=self.explorer_new_file)
        self.tree_menu.add_command(label="New Folder...", command=self.explorer_new_folder)
        self.tree_menu.add_command(label="Rename...", command=self.explorer_rename)
        self.tree_menu.add_command(label="Delete", command=self.explorer_delete)
        self.tree_menu.add_separator()
        self.tree_menu.add_command(label="Copy Full Path", command=self.explorer_copy_path)
        self.tree_menu.add_command(label="Refresh", command=self.refresh_explorer)

    def _build_search_view(self):
        t = self.theme
        frame = tk.Frame(self.sidebar, bg=t["sidebar_bg"])
        self._sidebar_views["search"] = frame

        tk.Label(frame, text="Search in Project Folder:", bg=t["sidebar_bg"], fg=t["muted"], font=("Segoe UI", 8)).pack(anchor="w", padx=8, pady=(8, 2))
        self.folder_search_var = tk.StringVar()
        ent = tk.Entry(frame, textvariable=self.folder_search_var, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat")
        ent.pack(fill="x", padx=8, pady=4)
        ent.bind("<Return>", lambda e: self.search_in_folder())

        tk.Button(
            frame, text="Search Files", command=self.search_in_folder,
            bg=t["panel_bg"], fg=t["text"], relief="flat", font=("Segoe UI", 9), cursor="hand2"
        ).pack(fill="x", padx=8, pady=(0, 6))

        self.search_results_list = tk.Listbox(
            frame, bg=t["sidebar_bg"], fg=t["text"],
            selectbackground=t["select_bg"], borderwidth=0, highlightthickness=0, font=("Segoe UI", 8)
        )
        self.search_results_list.pack(fill="both", expand=True, padx=6, pady=4)
        self.search_results_list.bind("<Double-Button-1>", self._on_search_result_click)
        self._search_result_map = []

    def _build_debug_view(self):
        t = self.theme
        frame = tk.Frame(self.sidebar, bg=t["sidebar_bg"])
        self._sidebar_views["debug"] = frame

        btn_row = tk.Frame(frame, bg=t["sidebar_bg"], pady=4, padx=6)
        btn_row.pack(fill="x")
        for lbl, cmd in [("▶ Debug", self.debug_code), ("Continue", self.debug_continue), ("■ Stop", self.stop_execution)]:
            tk.Button(
                btn_row, text=lbl, command=cmd, bg=t["panel_bg"], fg=t["text"],
                relief="flat", font=("Segoe UI", 8), padx=6, pady=3, cursor="hand2"
            ).pack(side="left", padx=2)

        tk.Label(frame, text="VARIABLES", bg=t["sidebar_bg"], fg=t["accent"], font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(6, 2))
        self.vars_tree = ttk.Treeview(frame, columns=("name", "type", "value"), show="headings", height=7)
        self.vars_tree.heading("name", text="Name")
        self.vars_tree.heading("type", text="Type")
        self.vars_tree.heading("value", text="Value")
        self.vars_tree.column("name", width=75)
        self.vars_tree.column("type", width=55)
        self.vars_tree.column("value", width=110)
        self.vars_tree.pack(fill="both", expand=True, padx=6, pady=2)

        tk.Label(frame, text="CALL STACK", bg=t["sidebar_bg"], fg=t["accent"], font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(6, 2))
        self.stack_tree = ttk.Treeview(frame, columns=("func", "loc"), show="headings", height=4)
        self.stack_tree.heading("func", text="Function")
        self.stack_tree.heading("loc", text="Location")
        self.stack_tree.column("func", width=110)
        self.stack_tree.column("loc", width=130)
        self.stack_tree.pack(fill="x", padx=6, pady=2)

        tk.Label(frame, text="BREAKPOINTS", bg=t["sidebar_bg"], fg=t["accent"], font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(6, 2))
        self.bp_listbox = tk.Listbox(
            frame, bg=t["sidebar_bg"], fg=t["text"], selectbackground=t["select_bg"],
            borderwidth=0, highlightthickness=0, height=5, font=("Segoe UI", 8)
        )
        self.bp_listbox.pack(fill="x", padx=6, pady=(0, 6))
        self.bp_listbox.bind("<Double-Button-1>", self._on_bp_click)
        self._bp_items = []

    def _build_templates_view(self):
        t = self.theme
        frame = tk.Frame(self.sidebar, bg=t["sidebar_bg"])
        self._sidebar_views["templates"] = frame

        tk.Label(frame, text="PROJECT ACTIONS", bg=t["sidebar_bg"], fg=t["accent"], font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(8, 4))
        for lbl, cmd in [
            ("New Project...", self.new_project_dialog),
            ("Open Project...", self.open_folder),
            ("Import Project...", self.import_project_dialog),
            ("Save Project", self.save_project),
            ("Project Settings...", self.project_settings_dialog),
        ]:
            tk.Button(
                frame, text=lbl, command=cmd, bg=t["panel_bg"], fg=t["text"],
                relief="flat", anchor="w", padx=10, pady=4, font=("Segoe UI", 9), cursor="hand2"
            ).pack(fill="x", padx=8, pady=2)

        tk.Label(frame, text="CODE TEMPLATES", bg=t["sidebar_bg"], fg=t["accent"], font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(12, 4))
        for tmpl_name in TEMPLATES.keys():
            tk.Button(
                frame, text=tmpl_name, command=lambda n=tmpl_name: self.insert_template(n),
                bg=t["panel_bg"], fg=t["text"], relief="flat", anchor="w",
                padx=10, pady=4, font=("Segoe UI", 8), cursor="hand2"
            ).pack(fill="x", padx=8, pady=2)

    def select_sidebar_view(self, view_key, allow_toggle=True):
        if allow_toggle and self.active_sidebar_view == view_key and self.sidebar_visible:
            self.toggle_sidebar()
            return
        if not self.sidebar_visible:
            self.toggle_sidebar()
        self.active_sidebar_view = view_key
        titles = {
            "explorer": "EXPLORER",
            "search": "SEARCH",
            "debug": "RUN & DEBUG",
            "templates": "PROJECT & TEMPLATES",
        }
        self._sidebar_title.config(text=titles.get(view_key, "EXPLORER"))
        for k, f in self._sidebar_views.items():
            if k == view_key:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()
        t = self.theme
        for k, btn in self._activity_buttons.items():
            if k == "settings":
                continue
            btn.configure(
                bg=t["sidebar_bg"] if k == view_key else t["activity_bg"],
                fg=t["accent"] if k == view_key else t["muted"],
            )

    def toggle_sidebar(self):
        if self.sidebar_visible:
            self.main_paned.forget(self.sidebar)
            self.sidebar_visible = False
        else:
            self.main_paned.insert(0, self.sidebar, weight=0)
            self.sidebar_visible = True
        t = self.theme
        for k, btn in self._activity_buttons.items():
            if k == "settings":
                continue
            active = self.sidebar_visible and k == self.active_sidebar_view
            btn.configure(
                bg=t["sidebar_bg"] if active else t["activity_bg"],
                fg=t["accent"] if active else t["muted"],
            )

    # ------------------------------------------------------------------ #
    # Inline Find & Replace Bar
    # ------------------------------------------------------------------ #

    def _build_find_replace_bar(self):
        t = self.theme
        self.find_bar = tk.Frame(self.editor_container, bg=t["panel_bg"], padx=8, pady=5)

        row1 = tk.Frame(self.find_bar, bg=t["panel_bg"])
        row1.pack(fill="x")
        tk.Label(row1, text="Find:", bg=t["panel_bg"], fg=t["muted"], width=8, anchor="w", font=("Segoe UI", 9)).pack(side="left")
        self.find_entry = tk.Entry(row1, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat", width=30)
        self.find_entry.pack(side="left", padx=4)
        self.find_entry.bind("<Return>", lambda e: self.find_next())
        self.find_entry.bind("<Escape>", lambda e: self.hide_find_bar())

        self.match_case_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            row1, text="Aa", variable=self.match_case_var, bg=t["panel_bg"], fg=t["text"],
            selectcolor=t["input_bg"], activebackground=t["panel_bg"], font=("Segoe UI", 8)
        ).pack(side="left", padx=4)

        for lbl, cmd in [("Next", self.find_next), ("Prev", self.find_prev)]:
            tk.Button(row1, text=lbl, command=cmd, bg=t["sidebar_bg"], fg=t["text"], relief="flat", padx=8, pady=2, font=("Segoe UI", 8)).pack(side="left", padx=2)
        tk.Button(row1, text="✕", command=self.hide_find_bar, bg=t["panel_bg"], fg=t["muted"], relief="flat", padx=6).pack(side="right")

        self.replace_row = tk.Frame(self.find_bar, bg=t["panel_bg"])
        tk.Label(self.replace_row, text="Replace:", bg=t["panel_bg"], fg=t["muted"], width=8, anchor="w", font=("Segoe UI", 9)).pack(side="left")
        self.replace_entry = tk.Entry(self.replace_row, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat", width=30)
        self.replace_entry.pack(side="left", padx=4)
        self.replace_entry.bind("<Escape>", lambda e: self.hide_find_bar())
        for lbl, cmd in [("Replace", self.replace_one), ("Replace All", self.replace_all)]:
            tk.Button(self.replace_row, text=lbl, command=cmd, bg=t["sidebar_bg"], fg=t["text"], relief="flat", padx=8, pady=2, font=("Segoe UI", 8)).pack(side="left", padx=2)

    def show_search(self):
        self.find_bar.pack(side="top", fill="x", before=self.notebook)
        self.replace_row.pack_forget()
        self._find_bar_visible = True
        self._replace_visible = False
        editor = self.get_current_editor()
        if editor:
            try:
                sel = editor.text.get("sel.first", "sel.last")
                if sel and "\n" not in sel:
                    self.find_entry.delete(0, "end")
                    self.find_entry.insert(0, sel)
            except tk.TclError:
                pass
        self.find_entry.focus_set()
        self.find_entry.select_range(0, "end")

    def show_replace(self):
        self.show_search()
        self.replace_row.pack(fill="x", pady=(4, 0))
        self._replace_visible = True

    def hide_find_bar(self):
        self.find_bar.pack_forget()
        self._find_bar_visible = False
        self._replace_visible = False
        editor = self.get_current_editor()
        if editor:
            editor.text.focus_set()

    def find_next(self):
        editor = self.get_current_editor()
        query = self.find_entry.get()
        if not editor or not query:
            return
        nocase = 0 if self.match_case_var.get() else 1
        pos = editor.text.search(query, "insert+1c", "end", nocase=nocase)
        if not pos:
            pos = editor.text.search(query, "1.0", "end", nocase=nocase)
        if pos:
            end_pos = f"{pos}+{len(query)}c"
            editor.text.tag_remove("sel", "1.0", "end")
            editor.text.tag_add("sel", pos, end_pos)
            editor.text.mark_set("insert", end_pos)
            editor.text.see(pos)
            self.set_exec_status(f"Match found at {pos}")
        else:
            self.set_exec_status(f"No matches for '{query}'")

    def find_prev(self):
        editor = self.get_current_editor()
        query = self.find_entry.get()
        if not editor or not query:
            return
        nocase = 0 if self.match_case_var.get() else 1
        pos = editor.text.search(query, "insert-1c", "1.0", backwards=True, nocase=nocase)
        if not pos:
            pos = editor.text.search(query, "end", "1.0", backwards=True, nocase=nocase)
        if pos:
            end_pos = f"{pos}+{len(query)}c"
            editor.text.tag_remove("sel", "1.0", "end")
            editor.text.tag_add("sel", pos, end_pos)
            editor.text.mark_set("insert", pos)
            editor.text.see(pos)

    def replace_one(self):
        editor = self.get_current_editor()
        query = self.find_entry.get()
        repl = self.replace_entry.get()
        if not editor or not query:
            return
        try:
            sel = editor.text.get("sel.first", "sel.last")
            matches = (sel == query) if self.match_case_var.get() else (sel.lower() == query.lower())
            if matches:
                editor.text.delete("sel.first", "sel.last")
                editor.text.insert("insert", repl)
                editor.highlight_syntax()
        except tk.TclError:
            pass
        self.find_next()

    def replace_all(self):
        editor = self.get_current_editor()
        query = self.find_entry.get()
        repl = self.replace_entry.get()
        if not editor or not query:
            return
        content = editor.get_content()
        if self.match_case_var.get():
            count = content.count(query)
            new_content = content.replace(query, repl)
        else:
            import re
            pattern = re.compile(re.escape(query), re.IGNORECASE)
            new_content, count = pattern.subn(lambda m: repl, content)
        if count > 0:
            editor.text.delete("1.0", "end")
            editor.text.insert("1.0", new_content)
            editor.highlight_syntax()
            editor.gutter.redraw()
        self.set_exec_status(f"Replaced {count} occurrence(s)")

    # ------------------------------------------------------------------ #
    # Bottom Panel: Terminal, Output, Problems, Debug Console
    # ------------------------------------------------------------------ #

    def _build_bottom_panel(self):
        t = self.theme
        font_fam = self.settings.get("font_family", "Consolas")
        term_size = int(self.settings.get("terminal_font_size", 11))

        self._bottom_header = tk.Frame(self.bottom_frame, bg=t["panel_bg"], height=28)
        self._bottom_header.pack(fill="x")

        tk.Label(
            self._bottom_header, text="CONSOLE & DIAGNOSTICS",
            bg=t["panel_bg"], fg=t["muted"], font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=10)

        for lbl, cmd in [("✕ Hide", self.toggle_bottom_panel), ("Clear", self.clear_active_bottom_tab), ("■ Stop", self.stop_execution)]:
            tk.Button(
                self._bottom_header, text=lbl, command=cmd,
                bg=t["panel_bg"], fg=t["text"], relief="flat", padx=8, pady=2, font=("Segoe UI", 8), cursor="hand2"
            ).pack(side="right", padx=2)

        self.bottom_notebook = ttk.Notebook(self.bottom_frame, style="Panel.TNotebook")
        self.bottom_notebook.pack(fill="both", expand=True)

        # 1. Terminal Tab (interactive input() + local shell commands)
        term_tab = tk.Frame(self.bottom_notebook, bg=t["editor_bg"])
        self.bottom_notebook.add(term_tab, text="  Terminal  ")
        self.terminal = tk.Text(
            term_tab, bg=t["editor_bg"], fg=t["text"],
            insertbackground=t["cursor"], selectbackground=t["select_bg"],
            font=(font_fam, term_size), borderwidth=0, highlightthickness=0, padx=8, pady=6
        )
        t_scroll = ttk.Scrollbar(term_tab, orient="vertical", command=self.terminal.yview)
        self.terminal.configure(yscrollcommand=t_scroll.set)
        t_scroll.pack(side="right", fill="y")
        self.terminal.pack(side="left", fill="both", expand=True)

        self.terminal.bind("<Return>", self._on_terminal_return)
        self.terminal.bind("<BackSpace>", self._on_terminal_backspace)
        self.terminal.bind("<KeyPress>", self._on_terminal_keypress)
        self.terminal.bind("<Up>", self._on_terminal_history_up)
        self.terminal.bind("<Down>", self._on_terminal_history_down)

        # 2. Output Tab
        out_tab = tk.Frame(self.bottom_notebook, bg=t["editor_bg"])
        self.bottom_notebook.add(out_tab, text="  Output  ")
        self.output_text = tk.Text(
            out_tab, bg=t["editor_bg"], fg=t["text"],
            insertbackground=t["cursor"], selectbackground=t["select_bg"],
            font=(font_fam, term_size), borderwidth=0, highlightthickness=0, padx=8, pady=6, state="disabled"
        )
        o_scroll = ttk.Scrollbar(out_tab, orient="vertical", command=self.output_text.yview)
        self.output_text.configure(yscrollcommand=o_scroll.set)
        o_scroll.pack(side="right", fill="y")
        self.output_text.pack(side="left", fill="both", expand=True)

        # 3. Problems Tab
        prob_tab = tk.Frame(self.bottom_notebook, bg=t["sidebar_bg"])
        self.bottom_notebook.add(prob_tab, text="  Problems  ")
        self.problems_tree = ttk.Treeview(prob_tab, columns=("severity", "file", "line", "message"), show="headings")
        self.problems_tree.heading("severity", text="Severity")
        self.problems_tree.heading("file", text="File")
        self.problems_tree.heading("line", text="Line")
        self.problems_tree.heading("message", text="Message")
        self.problems_tree.column("severity", width=80, anchor="center")
        self.problems_tree.column("file", width=160)
        self.problems_tree.column("line", width=60, anchor="center")
        self.problems_tree.column("message", width=600)
        p_scroll = ttk.Scrollbar(prob_tab, orient="vertical", command=self.problems_tree.yview)
        self.problems_tree.configure(yscrollcommand=p_scroll.set)
        p_scroll.pack(side="right", fill="y")
        self.problems_tree.pack(side="left", fill="both", expand=True)
        self.problems_tree.bind("<Double-Button-1>", self._on_problem_double_click)

        # 4. Debug Console Tab
        dbg_tab = tk.Frame(self.bottom_notebook, bg=t["editor_bg"])
        self.bottom_notebook.add(dbg_tab, text="  Debug Console  ")
        self.debug_log = tk.Text(
            dbg_tab, bg=t["editor_bg"], fg=t["text"],
            insertbackground=t["cursor"], selectbackground=t["select_bg"],
            font=(font_fam, term_size), borderwidth=0, highlightthickness=0, padx=8, pady=6, state="disabled"
        )
        d_scroll = ttk.Scrollbar(dbg_tab, orient="vertical", command=self.debug_log.yview)
        self.debug_log.configure(yscrollcommand=d_scroll.set)
        d_scroll.pack(side="right", fill="y")
        self.debug_log.pack(side="top", fill="both", expand=True)

        self._debug_entry_frame = tk.Frame(dbg_tab, bg=t["panel_bg"], padx=6, pady=4)
        self._debug_entry_frame.pack(side="bottom", fill="x")
        self._debug_prompt_lbl = tk.Label(self._debug_entry_frame, text="debug>", bg=t["panel_bg"], fg=t["accent"], font=(font_fam, term_size, "bold"))
        self._debug_prompt_lbl.pack(side="left", padx=(2, 6))
        self.debug_expr_entry = tk.Entry(self._debug_entry_frame, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat", font=(font_fam, term_size))
        self.debug_expr_entry.pack(side="left", fill="x", expand=True)
        self.debug_expr_entry.bind("<Return>", self._on_debug_expr_eval)

        for w in (self.terminal, self.output_text, self.debug_log):
            w.tag_configure("stdout", foreground=t["text"])
            w.tag_configure("stderr", foreground=t["error"])
            w.tag_configure("info", foreground=t["info"])
            w.tag_configure("success", foreground=t["success"])
            w.tag_configure("prompt", foreground=t["accent2"])

        self.log_terminal(f"IndLan {VERSION} IDE Ready — CODE IN YOUR LANGUAGE.\n", "info")
        self._show_shell_prompt()

    def toggle_bottom_panel(self):
        if self.bottom_visible:
            self.workspace_paned.forget(self.bottom_frame)
            self.bottom_visible = False
        else:
            self.workspace_paned.add(self.bottom_frame, weight=1)
            self.bottom_visible = True

    def ensure_bottom_tab(self, index):
        if not self.bottom_visible:
            self.toggle_bottom_panel()
        self.bottom_notebook.select(index)

    def clear_active_bottom_tab(self):
        idx = self.bottom_notebook.index("current")
        if idx == 0:
            self.clear_terminal()
        elif idx == 1:
            self.clear_output()
        elif idx == 2:
            for item in self.problems_tree.get_children():
                self.problems_tree.delete(item)
        elif idx == 3:
            self.debug_log.configure(state="normal")
            self.debug_log.delete("1.0", "end")
            self.debug_log.configure(state="disabled")

    def clear_terminal(self):
        self.terminal.delete("1.0", "end")
        if not self.is_running:
            self._show_shell_prompt()

    def clear_output(self):
        self.output_text.configure(state="normal")
        self.output_text.delete("1.0", "end")
        self.output_text.configure(state="disabled")

    def log_terminal(self, text, tag="stdout"):
        self.terminal.insert("end", text, tag)
        self.terminal.see("end")
        self._terminal_input_mark = self.terminal.index("end-1c")

    def log_output(self, text, tag="stdout"):
        self.output_text.configure(state="normal")
        self.output_text.insert("end", text, tag)
        self.output_text.see("end")
        self.output_text.configure(state="disabled")

    def log_debug(self, text, tag="stdout"):
        self.debug_log.configure(state="normal")
        self.debug_log.insert("end", text, tag)
        self.debug_log.see("end")
        self.debug_log.configure(state="disabled")

    def _show_shell_prompt(self):
        folder_name = os.path.basename(self.project_root) or self.project_root
        self.log_terminal(f"indlan [{folder_name}]> ", "prompt")
        self.terminal.mark_set("insert", "end")

    def _on_terminal_keypress(self, event):
        if event.keysym in ("Up", "Down", "Left", "Right", "Home", "End", "Prior", "Next", "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return None
        # Allow copy shortcut
        if (event.state & 0x4) and event.keysym.lower() == "c":
            return None
        if self.is_running and not self._waiting_for_input:
            return "break"
        # Keep cursor at or after input mark
        if self.terminal.compare("insert", "<", self._terminal_input_mark):
            self.terminal.mark_set("insert", "end")
        return None

    def _on_terminal_backspace(self, event):
        if self.is_running and not self._waiting_for_input:
            return "break"
        if self.terminal.compare("insert", "<=", self._terminal_input_mark):
            return "break"
        return None

    def _on_terminal_history_up(self, event):
        if self.is_running or not self._shell_history:
            return "break"
        if self._shell_hist_idx == -1:
            self._shell_hist_idx = len(self._shell_history) - 1
        elif self._shell_hist_idx > 0:
            self._shell_hist_idx -= 1
        self.terminal.delete(self._terminal_input_mark, "end-1c")
        self.terminal.insert(self._terminal_input_mark, self._shell_history[self._shell_hist_idx])
        return "break"

    def _on_terminal_history_down(self, event):
        if self.is_running or self._shell_hist_idx == -1:
            return "break"
        self.terminal.delete(self._terminal_input_mark, "end-1c")
        if self._shell_hist_idx < len(self._shell_history) - 1:
            self._shell_hist_idx += 1
            self.terminal.insert(self._terminal_input_mark, self._shell_history[self._shell_hist_idx])
        else:
            self._shell_hist_idx = -1
        return "break"

    def _on_terminal_return(self, event):
        user_line = self.terminal.get(self._terminal_input_mark, "end-1c")
        self.terminal.insert("end", "\n")
        self.terminal.see("end")

        if self._waiting_for_input:
            self._waiting_for_input = False
            self._input_queue.put(user_line)
            return "break"

        if self.is_running:
            return "break"

        cmd = user_line.strip()
        if cmd:
            self._shell_history.append(cmd)
            self._shell_hist_idx = -1
            self._execute_shell_command(cmd)
        else:
            self._show_shell_prompt()
        return "break"

    def _execute_shell_command(self, cmd):
        if cmd in ("clear", "cls"):
            self.clear_terminal()
            return
        if cmd == "cd" or cmd.startswith("cd "):
            target = cmd[3:].strip().strip('"').strip("'")
            if not target:
                self.log_terminal(self.project_root + "\n", "info")
                self._show_shell_prompt()
                return
            new_dir = os.path.normpath(os.path.join(self.project_root, target)) if not os.path.isabs(target) else os.path.normpath(target)
            if os.path.isdir(new_dir):
                self.open_project_folder(new_dir)
                self.log_terminal(f"Directory: {new_dir}\n", "info")
            else:
                self.log_terminal(f"Directory not found: {new_dir}\n", "stderr")
            self._show_shell_prompt()
            return

        def worker():
            try:
                proc = subprocess.Popen(
                    cmd,
                    shell=True,
                    cwd=self.project_root,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self.active_subproc = proc
                out, err = proc.communicate()
                self.active_subproc = None

                def done():
                    if out:
                        self.log_terminal(out, "stdout")
                    if err:
                        self.log_terminal(err, "stderr")
                    self._show_shell_prompt()

                self.after(0, done)
            except Exception as e:
                self.after(0, lambda err_msg=str(e): (self.log_terminal(f"{err_msg}\n", "stderr"), self._show_shell_prompt()))

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------ #
    # Status Bar
    # ------------------------------------------------------------------ #

    def _build_statusbar(self):
        t = self.theme
        self.statusbar = tk.Frame(self, bg=t["statusbar_bg"], height=24)
        self.statusbar.pack(side="bottom", fill="x")

        self.status_exec_lbl = tk.Label(self.statusbar, text="● Ready", bg=t["statusbar_bg"], fg=t["muted"], padx=10, font=("Segoe UI", 8, "bold"))
        self.status_exec_lbl.pack(side="left")

        self.status_project_lbl = tk.Label(self.statusbar, text="", bg=t["statusbar_bg"], fg=t["muted"], padx=8, font=("Segoe UI", 8))
        self.status_project_lbl.pack(side="left")

        self.status_theme_lbl = tk.Label(self.statusbar, text="", bg=t["statusbar_bg"], fg=t["muted"], padx=8, font=("Segoe UI", 8))
        self.status_theme_lbl.pack(side="right")

        self.status_lang_lbl = tk.Label(self.statusbar, text="IndLan", bg=t["statusbar_bg"], fg=t["muted"], padx=8, font=("Segoe UI", 8))
        self.status_lang_lbl.pack(side="right")

        self.status_indent_lbl = tk.Label(self.statusbar, text="Spaces: 4", bg=t["statusbar_bg"], fg=t["muted"], padx=8, font=("Segoe UI", 8))
        self.status_indent_lbl.pack(side="right")

        self.status_cursor_lbl = tk.Label(self.statusbar, text="Ln 1, Col 1", bg=t["statusbar_bg"], fg=t["muted"], padx=8, font=("Segoe UI", 8))
        self.status_cursor_lbl.pack(side="right")

        self._status_labels = [
            self.status_exec_lbl, self.status_project_lbl, self.status_theme_lbl,
            self.status_lang_lbl, self.status_indent_lbl, self.status_cursor_lbl,
        ]

    def set_exec_status(self, text, running=None):
        self.status_exec_lbl.config(text=text)
        if running is not None:
            t = self.theme
            bg = t["accent"] if running else t["statusbar_bg"]
            fg = "#FFFFFF" if running else t["muted"]
            self.statusbar.configure(bg=bg)
            for lbl in self._status_labels:
                lbl.configure(bg=bg, fg=fg)

    def update_status_bar(self, *args):
        editor = self.get_current_editor()
        proj_name = self.project_meta.get("name", os.path.basename(self.project_root))
        self.status_project_lbl.config(text=f"Project: {proj_name}")
        self.status_theme_lbl.config(text=f"Theme: {self.theme_name.capitalize()}")
        if editor:
            ln, col = editor.get_cursor_position()
            self.status_cursor_lbl.config(text=f"Ln {ln}, Col {col}")
            self.status_indent_lbl.config(text=f"Spaces: {editor.tab_size}")
            self.status_lang_lbl.config(text=editor.language_mode)

    # ------------------------------------------------------------------ #
    # Tabs & Editor Management
    # ------------------------------------------------------------------ #

    def get_all_editors(self):
        editors = []
        for tab_id in self.notebook.tabs():
            w = self.nametowidget(tab_id)
            if isinstance(w, CodeEditorTab):
                editors.append(w)
        return editors

    def get_current_editor(self):
        sel = self.notebook.select()
        if not sel:
            return None
        w = self.nametowidget(sel)
        return w if isinstance(w, CodeEditorTab) else None

    def _tab_label_for(self, editor, fallback="untitled.ind"):
        name = os.path.basename(editor.file_path) if editor.file_path else fallback
        return f"  {'● ' if editor.is_modified else ''}{name}  "

    def _on_editor_modified(self, editor):
        for tab_id in self.notebook.tabs():
            if self.nametowidget(tab_id) is editor:
                current_txt = self.notebook.tab(tab_id, "text").strip().lstrip("● ")
                self.notebook.tab(tab_id, text=self._tab_label_for(editor, current_txt or "untitled.ind"))
                break
        self._schedule_diagnostics(editor)

    def _on_editor_cursor_move(self, editor):
        if editor is self.get_current_editor():
            self.update_status_bar()
            self._schedule_diagnostics(editor)

    def _on_tab_changed(self, event=None):
        self.update_status_bar()
        editor = self.get_current_editor()
        if editor:
            self._run_diagnostics(editor)
            editor.gutter.redraw()

    def _on_tab_middle_click(self, event):
        try:
            idx = self.notebook.index(f"@{event.x},{event.y}")
            self.close_tab_at(idx)
        except tk.TclError:
            pass

    def _on_tab_right_click(self, event):
        try:
            idx = self.notebook.index(f"@{event.x},{event.y}")
            self.notebook.select(idx)
        except tk.TclError:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.theme["sidebar_bg"], fg=self.theme["text"], activebackground=self.theme["accent"], activeforeground="#FFFFFF")
        menu.add_command(label="Close Tab (Ctrl+W)", command=self.close_current_tab)
        menu.add_command(label="Close Other Tabs", command=self.close_other_tabs)
        menu.add_command(label="Save", command=self.save_file)
        menu.tk_popup(event.x_root, event.y_root)

    def add_tab(self, name="untitled.ind", file_path=None, initial_content=None):
        if file_path:
            norm_target = os.path.normcase(os.path.abspath(file_path))
            for existing in self.get_all_editors():
                if existing.file_path and os.path.normcase(existing.file_path) == norm_target:
                    self.notebook.select(existing)
                    return existing

        tab = CodeEditorTab(
            self.notebook,
            theme=self.theme,
            settings=self.settings,
            file_path=file_path,
            on_modified_change=self._on_editor_modified,
            on_cursor_move=self._on_editor_cursor_move,
            on_breakpoint_change=lambda ed: self._refresh_breakpoints_view(),
            on_run_request=self.run_code,
        )
        if initial_content is not None and not file_path:
            tab.set_content(initial_content, mark_clean=True)

        self.notebook.add(tab, text=self._tab_label_for(tab, name))
        self.notebook.select(tab)
        self._run_diagnostics(tab)
        self.update_status_bar()
        return tab

    def _restore_initial_tabs(self):
        opened = False
        for rel in self.project_meta.get("open_files", []):
            full = os.path.join(self.project_root, rel) if not os.path.isabs(rel) else rel
            if os.path.isfile(full):
                self.add_tab(os.path.basename(full), file_path=full)
                opened = True
        if not opened:
            main_ind = os.path.join(self.project_root, "main.ind")
            if os.path.isfile(main_ind):
                self.add_tab("main.ind", file_path=main_ind)
            else:
                self.add_tab("untitled.ind", initial_content=TEMPLATES["Data Science (Hindi)"])

    def new_file(self, ext=".ind"):
        name = f"untitled{ext}"
        self.add_tab(name, initial_content="")

    def open_file(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(
                initialdir=self.project_root,
                filetypes=[
                    ("IndLan & Python", "*.ind *.py"),
                    ("IndLan Files", "*.ind"),
                    ("Python Files", "*.py"),
                    ("Data & Text", "*.csv *.json *.txt"),
                    ("All Files", "*.*"),
                ],
            )
        if path and os.path.isfile(path):
            self.add_tab(os.path.basename(path), file_path=path)

    def save_file(self, editor=None):
        editor = editor or self.get_current_editor()
        if not editor:
            return False
        if editor.file_path:
            with open(editor.file_path, "w", encoding="utf-8") as f:
                f.write(editor.get_content())
            editor.mark_saved()
            self.set_exec_status(f"Saved: {os.path.basename(editor.file_path)}")
            self._run_diagnostics(editor)
            self.refresh_explorer()
            return True
        return self.save_file_as(editor)

    def save_file_as(self, editor=None):
        editor = editor or self.get_current_editor()
        if not editor:
            return False
        path = filedialog.asksaveasfilename(
            initialdir=self.project_root,
            defaultextension=".ind",
            filetypes=[
                ("IndLan Files", "*.ind"),
                ("Python Files", "*.py"),
                ("JSON Files", "*.json"),
                ("CSV Files", "*.csv"),
                ("Text Files", "*.txt"),
                ("All Files", "*.*"),
            ],
        )
        if not path:
            return False
        editor.file_path = os.path.normpath(os.path.abspath(path))
        with open(editor.file_path, "w", encoding="utf-8") as f:
            f.write(editor.get_content())
        editor.mark_saved()
        for tab_id in self.notebook.tabs():
            if self.nametowidget(tab_id) is editor:
                self.notebook.tab(tab_id, text=self._tab_label_for(editor))
                break
        self.set_exec_status(f"Saved: {os.path.basename(editor.file_path)}")
        self._run_diagnostics(editor)
        self.update_status_bar()
        self.refresh_explorer()
        return True

    def save_all_files(self):
        saved = 0
        for editor in self.get_all_editors():
            if editor.is_modified:
                if self.save_file(editor):
                    saved += 1
        self.set_exec_status(f"Saved {saved} file(s)" if saved else "All files already saved")

    def close_tab_at(self, idx):
        tab_id = self.notebook.tabs()[idx]
        editor = self.nametowidget(tab_id)
        if isinstance(editor, CodeEditorTab) and editor.is_modified:
            fname = os.path.basename(editor.file_path) if editor.file_path else "untitled.ind"
            choice = messagebox.askyesnocancel("Unsaved Changes", f"Save changes to '{fname}' before closing?")
            if choice is None:
                return
            if choice is True and not self.save_file(editor):
                return
        self.notebook.forget(tab_id)
        if len(self.notebook.tabs()) == 0:
            self.add_tab("untitled.ind", initial_content="")

    def close_current_tab(self):
        if self.notebook.tabs():
            self.close_tab_at(self.notebook.index("current"))

    def close_other_tabs(self):
        cur = self.get_current_editor()
        for tab_id in list(self.notebook.tabs()):
            w = self.nametowidget(tab_id)
            if w is not cur:
                idx = self.notebook.index(tab_id)
                self.close_tab_at(idx)

    def next_tab(self):
        total = self.notebook.index("end")
        if total > 1:
            cur = self.notebook.index("current")
            self.notebook.select((cur + 1) % total)

    def prev_tab(self):
        total = self.notebook.index("end")
        if total > 1:
            cur = self.notebook.index("current")
            self.notebook.select((cur - 1) % total)

    # ------------------------------------------------------------------ #
    # Explorer & Project Management
    # ------------------------------------------------------------------ #

    def refresh_explorer(self):
        self.project_lbl.config(text=f"📂 {self.project_meta.get('name', os.path.basename(self.project_root))}")
        for item in self.file_tree.get_children():
            self.file_tree.delete(item)
        self._tree_path_map.clear()
        self._insert_tree_children("", self.project_root)

    def _insert_tree_children(self, parent_id, dir_path):
        try:
            entries = os.listdir(dir_path)
        except Exception as e:
            self.file_tree.insert(parent_id, "end", text=f"⚠ {e}")
            return

        dirs = []
        files = []
        for name in entries:
            if name in ("__pycache__", ".git", ".pytest_cache"):
                continue
            full = os.path.normpath(os.path.join(dir_path, name))
            if os.path.isdir(full):
                dirs.append((name, full))
            else:
                files.append((name, full))

        dirs.sort(key=lambda x: x[0].lower())
        files.sort(key=lambda x: x[0].lower())

        for name, full in dirs:
            node_id = self.file_tree.insert(parent_id, "end", text=f"📁 {name}", open=False)
            self._tree_path_map[node_id] = full
            # Add dummy child so expand arrow appears if non-empty
            try:
                if os.listdir(full):
                    self.file_tree.insert(node_id, "end", text="__placeholder__")
            except Exception:
                pass

        icon_map = {".ind": "🟠", ".py": "🐍", ".csv": "📊", ".json": "🧾", ".txt": "📄"}
        for name, full in files:
            ext = os.path.splitext(name)[1].lower()
            icon = icon_map.get(ext, "📄")
            node_id = self.file_tree.insert(parent_id, "end", text=f"{icon} {name}")
            self._tree_path_map[node_id] = full

    def _on_tree_expand(self, event=None):
        node_id = self.file_tree.focus()
        if not node_id or node_id not in self._tree_path_map:
            return
        full_path = self._tree_path_map[node_id]
        if not os.path.isdir(full_path):
            return
        children = self.file_tree.get_children(node_id)
        if len(children) == 1 and self.file_tree.item(children[0], "text") == "__placeholder__":
            self.file_tree.delete(children[0])
            self._insert_tree_children(node_id, full_path)

    def _on_tree_double_click(self, event=None):
        self._open_selected_tree_file()

    def _get_selected_tree_path(self):
        sel = self.file_tree.selection()
        if not sel:
            return self.project_root
        return self._tree_path_map.get(sel[0], self.project_root)

    def _open_selected_tree_file(self):
        path = self._get_selected_tree_path()
        if os.path.isfile(path):
            self.open_file(path)

    def _run_selected_tree_file(self):
        path = self._get_selected_tree_path()
        if os.path.isfile(path):
            editor = self.add_tab(os.path.basename(path), file_path=path)
            self.notebook.select(editor)
            self.run_code()

    def _on_tree_context_menu(self, event):
        row = self.file_tree.identify_row(event.y)
        if row:
            self.file_tree.selection_set(row)
        self.tree_menu.tk_popup(event.x_root, event.y_root)

    def _target_dir_from_selection(self):
        path = self._get_selected_tree_path()
        return path if os.path.isdir(path) else os.path.dirname(path)

    def explorer_new_file(self):
        target_dir = self._target_dir_from_selection()
        name = simpledialog.askstring("New File", "Enter file name (e.g. script.ind or helper.py):", parent=self)
        if not name:
            return
        name = name.strip()
        if not os.path.splitext(name)[1]:
            name += ".ind"
        full = os.path.normpath(os.path.join(target_dir, name))
        if os.path.exists(full):
            messagebox.showwarning("File Exists", f"'{name}' already exists.")
            return
        with open(full, "w", encoding="utf-8") as f:
            f.write("")
        self.refresh_explorer()
        self.open_file(full)

    def explorer_new_folder(self):
        target_dir = self._target_dir_from_selection()
        name = simpledialog.askstring("New Folder", "Enter folder name:", parent=self)
        if not name:
            return
        full = os.path.normpath(os.path.join(target_dir, name.strip()))
        os.makedirs(full, exist_ok=True)
        self.refresh_explorer()

    def explorer_rename(self):
        path = self._get_selected_tree_path()
        if os.path.normcase(path) == os.path.normcase(self.project_root):
            return
        old_name = os.path.basename(path)
        new_name = simpledialog.askstring("Rename", f"Rename '{old_name}' to:", initialvalue=old_name, parent=self)
        if not new_name or new_name.strip() == old_name:
            return
        new_path = os.path.normpath(os.path.join(os.path.dirname(path), new_name.strip()))
        try:
            os.rename(path, new_path)
            for ed in self.get_all_editors():
                if ed.file_path and os.path.normcase(ed.file_path) == os.path.normcase(path):
                    ed.file_path = new_path
                    for tab_id in self.notebook.tabs():
                        if self.nametowidget(tab_id) is ed:
                            self.notebook.tab(tab_id, text=self._tab_label_for(ed))
            self.refresh_explorer()
        except Exception as e:
            messagebox.showerror("Rename Failed", str(e))

    def explorer_delete(self):
        path = self._get_selected_tree_path()
        if os.path.normcase(path) == os.path.normcase(self.project_root):
            return
        name = os.path.basename(path)
        if not messagebox.askyesno("Confirm Delete", f"Delete '{name}'?"):
            return
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            self.refresh_explorer()
        except Exception as e:
            messagebox.showerror("Delete Failed", str(e))

    def explorer_copy_path(self):
        path = self._get_selected_tree_path()
        self.clipboard_clear()
        self.clipboard_append(path)
        self.set_exec_status("Copied path to clipboard")

    def open_folder(self):
        folder = filedialog.askdirectory(initialdir=self.project_root, title="Open Project Folder")
        if folder:
            self.open_project_folder(folder)

    def open_project_folder(self, folder):
        folder = os.path.normpath(os.path.abspath(folder))
        if not os.path.isdir(folder):
            messagebox.showerror("Invalid Folder", f"Folder not found:\n{folder}")
            return
        self.project_root = folder
        self.project_meta = ProjectManager.load_project(folder)
        self.settings.set("last_folder", folder)
        self.settings.add_recent_project(folder)
        self._populate_recent_menu()
        self.refresh_explorer()
        self.update_status_bar()
        self.set_exec_status(f"Opened folder: {os.path.basename(folder)}")

    def new_project_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("New IndLan Project")
        dlg.geometry("480x270")
        dlg.configure(bg=self.theme["bg"])
        dlg.transient(self)
        dlg.grab_set()

        t = self.theme
        tk.Label(dlg, text="Project Name:", bg=t["bg"], fg=t["text"], font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
        name_var = tk.StringVar(value="MyIndLanProject")
        tk.Entry(dlg, textvariable=name_var, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat").pack(fill="x", padx=16)

        tk.Label(dlg, text="Location:", bg=t["bg"], fg=t["text"], font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(10, 2))
        loc_row = tk.Frame(dlg, bg=t["bg"])
        loc_row.pack(fill="x", padx=16)
        loc_var = tk.StringVar(value=self.settings.get("default_project_dir"))
        tk.Entry(loc_row, textvariable=loc_var, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat").pack(side="left", fill="x", expand=True)
        tk.Button(
            loc_row, text="Browse",
            command=lambda: loc_var.set(filedialog.askdirectory(initialdir=loc_var.get() or os.path.expanduser("~")) or loc_var.get()),
            bg=t["panel_bg"], fg=t["text"], relief="flat", padx=8
        ).pack(side="left", padx=(6, 0))

        tk.Label(dlg, text="Template:", bg=t["bg"], fg=t["text"], font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(10, 2))
        tmpl_var = tk.StringVar(value="Data Science (Hindi)")
        ttk.Combobox(dlg, textvariable=tmpl_var, values=list(PROJECT_TEMPLATES.keys()), state="readonly").pack(fill="x", padx=16)

        def create():
            try:
                proj_dir, meta = ProjectManager.create_project(loc_var.get(), name_var.get(), tmpl_var.get())
                dlg.destroy()
                self.open_project_folder(proj_dir)
                self.open_file(os.path.join(proj_dir, meta["entry"]))
            except Exception as e:
                messagebox.showerror("Project Error", str(e), parent=dlg)

        tk.Button(dlg, text="Create Project", command=create, bg=t["accent"], fg="#FFFFFF", relief="flat", font=("Segoe UI", 9, "bold"), padx=14, pady=6).pack(pady=16)

    def import_project_dialog(self):
        folder = filedialog.askdirectory(initialdir=self.project_root, title="Select Existing Folder to Import")
        if not folder:
            return
        try:
            proj_dir, meta = ProjectManager.import_project(folder)
            self.open_project_folder(proj_dir)
            entry = os.path.join(proj_dir, meta.get("entry", "main.ind"))
            if os.path.isfile(entry):
                self.open_file(entry)
        except Exception as e:
            messagebox.showerror("Import Failed", str(e))

    def save_project(self):
        self.save_all_files()
        open_files = []
        active_file = ""
        cur = self.get_current_editor()
        for ed in self.get_all_editors():
            if ed.file_path:
                try:
                    rel = os.path.relpath(ed.file_path, self.project_root)
                except ValueError:
                    rel = ed.file_path
                open_files.append(rel)
                if ed is cur:
                    active_file = rel
        self.project_meta["open_files"] = open_files
        self.project_meta["active_file"] = active_file
        ProjectManager.save_project(self.project_root, self.project_meta)
        self.set_exec_status(f"Project saved: {self.project_meta.get('name', '')}")

    def project_settings_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Project Settings")
        dlg.geometry("420x230")
        dlg.configure(bg=self.theme["bg"])
        dlg.transient(self)
        dlg.grab_set()
        t = self.theme

        tk.Label(dlg, text="Project Name:", bg=t["bg"], fg=t["text"]).pack(anchor="w", padx=16, pady=(12, 2))
        name_var = tk.StringVar(value=self.project_meta.get("name", ""))
        tk.Entry(dlg, textvariable=name_var, bg=t["input_bg"], fg=t["text"], relief="flat").pack(fill="x", padx=16)

        tk.Label(dlg, text="Entry File:", bg=t["bg"], fg=t["text"]).pack(anchor="w", padx=16, pady=(10, 2))
        entry_var = tk.StringVar(value=self.project_meta.get("entry", "main.ind"))
        tk.Entry(dlg, textvariable=entry_var, bg=t["input_bg"], fg=t["text"], relief="flat").pack(fill="x", padx=16)

        tk.Label(dlg, text="Project Tab Size:", bg=t["bg"], fg=t["text"]).pack(anchor="w", padx=16, pady=(10, 2))
        tab_var = tk.IntVar(value=int(self.project_meta.get("tab_size", 4)))
        tk.Spinbox(dlg, from_=2, to=8, textvariable=tab_var, bg=t["input_bg"], fg=t["text"], relief="flat").pack(anchor="w", padx=16)

        def save():
            self.project_meta["name"] = name_var.get().strip() or os.path.basename(self.project_root)
            self.project_meta["entry"] = entry_var.get().strip() or "main.ind"
            self.project_meta["tab_size"] = int(tab_var.get())
            ProjectManager.save_project(self.project_root, self.project_meta)
            self.refresh_explorer()
            self.update_status_bar()
            dlg.destroy()

        tk.Button(dlg, text="Save Project Settings", command=save, bg=t["accent"], fg="#FFFFFF", relief="flat", padx=12, pady=5).pack(pady=14)

    def run_project_entry(self):
        entry = self.project_meta.get("entry", "main.ind")
        full = os.path.join(self.project_root, entry)
        if os.path.isfile(full):
            self.open_file(full)
            self.run_code()
        else:
            messagebox.showwarning("Entry File Not Found", f"Project entry file not found:\n{full}")

    # ------------------------------------------------------------------ #
    # Search in Folder
    # ------------------------------------------------------------------ #

    def search_in_folder(self):
        query = self.folder_search_var.get().strip()
        self.search_results_list.delete(0, "end")
        self._search_result_map.clear()
        if not query:
            return
        q_low = query.lower()
        for root_dir, dirs, files in os.walk(self.project_root):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", ".pytest_cache", "dist", "build")]
            for fname in files:
                if os.path.splitext(fname)[1].lower() not in (".ind", ".py", ".csv", ".json", ".txt", ".md"):
                    continue
                full = os.path.join(root_dir, fname)
                try:
                    with open(full, "r", encoding="utf-8", errors="ignore") as f:
                        for idx, line in enumerate(f, start=1):
                            if q_low in line.lower():
                                rel = os.path.relpath(full, self.project_root)
                                self.search_results_list.insert("end", f"{rel}:{idx}  {line.strip()[:60]}")
                                self._search_result_map.append((full, idx))
                                if len(self._search_result_map) >= 200:
                                    return
                except Exception:
                    pass

    def _on_search_result_click(self, event=None):
        sel = self.search_results_list.curselection()
        if not sel:
            return
        full, line = self._search_result_map[sel[0]]
        ed = self.add_tab(os.path.basename(full), file_path=full)
        ed.goto_line(line)

    # ------------------------------------------------------------------ #
    # Diagnostics (Problems Tab)
    # ------------------------------------------------------------------ #

    def _schedule_diagnostics(self, editor):
        if self._diag_after_id is not None:
            try:
                self.after_cancel(self._diag_after_id)
            except Exception:
                pass
        self._diag_after_id = self.after(350, lambda ed=editor: self._run_diagnostics(ed))

    def _run_diagnostics(self, editor):
        self._diag_after_id = None
        if not editor or not editor.winfo_exists():
            return
        issues = DiagnosticsChecker.check(editor.get_content(), editor.file_path)
        for item in self.problems_tree.get_children():
            self.problems_tree.delete(item)
        editor.set_error_line(None)
        for sev, fname, ln, msg in issues:
            self.problems_tree.insert("", "end", values=(sev, fname, ln, msg))
            editor.set_error_line(ln)

    def _on_problem_double_click(self, event=None):
        sel = self.problems_tree.selection()
        if not sel:
            return
        vals = self.problems_tree.item(sel[0], "values")
        if len(vals) >= 3:
            try:
                ln = int(vals[2])
                ed = self.get_current_editor()
                if ed:
                    ed.goto_line(ln)
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # Execution & Debugging Engine
    # ------------------------------------------------------------------ #

    def _set_debug_controls_state(self, running, paused):
        state_pause = "normal" if (running and not paused) else "disabled"
        state_step = "normal" if (running and paused) else "disabled"
        self.dbg_continue_btn.configure(state=state_step)
        self.dbg_pause_btn.configure(state=state_pause)
        self.dbg_over_btn.configure(state=state_step)
        self.dbg_into_btn.configure(state=state_step)
        self.dbg_out_btn.configure(state=state_step)
        self.stop_btn.configure(state="normal" if running else "disabled")

    def _refresh_breakpoints_view(self):
        self.bp_listbox.delete(0, "end")
        self._bp_items.clear()
        for ed in self.get_all_editors():
            label = os.path.basename(ed.file_path) if ed.file_path else "untitled.ind"
            for ln in sorted(ed.breakpoints):
                self.bp_listbox.insert("end", f"● {label} : line {ln}")
                self._bp_items.append((ed, ln))

    def _on_bp_click(self, event=None):
        sel = self.bp_listbox.curselection()
        if not sel:
            return
        ed, ln = self._bp_items[sel[0]]
        if ed in self.get_all_editors():
            self.notebook.select(ed)
            ed.goto_line(ln)

    def _collect_all_breakpoints(self):
        bps = set()
        for ed in self.get_all_editors():
            norm = os.path.normcase(os.path.abspath(ed.file_path)) if ed.file_path else None
            for ln in ed.breakpoints:
                bps.add((norm, ln))
        return bps

    def toggle_breakpoint_current(self):
        ed = self.get_current_editor()
        if ed:
            ed.toggle_breakpoint_at_cursor()

    def run_code(self):
        self._launch_execution(debug_mode=False)

    def debug_code(self):
        self._launch_execution(debug_mode=True)

    def _launch_execution(self, debug_mode=False):
        with self._run_lock:
            if self.is_running:
                messagebox.showinfo("Program Running", "A program is already running. Click Stop (Shift+F5) first.")
                return
            editor = self.get_current_editor()
            if not editor:
                return

            if self.settings.get("auto_save", False) and editor.file_path and editor.is_modified:
                self.save_file(editor)

            source = editor.get_content()
            file_path = editor.file_path
            ext = os.path.splitext(file_path)[1].lower() if file_path else ".ind"

            if ext == ".py":
                self._run_python_file(editor)
                return

            self.is_running = True
            self._waiting_for_input = False
            while not self._input_queue.empty():
                try:
                    self._input_queue.get_nowait()
                except queue.Empty:
                    break

            if self.settings.get("terminal_clear_on_run", False):
                self.terminal.delete("1.0", "end")

            self.ensure_bottom_tab(0)
            label = os.path.basename(file_path) if file_path else "untitled.ind"
            self._last_run_start = time.time()
            mode_str = "Debugging" if debug_mode else "Running"
            self.set_exec_status(f"● {mode_str}: {label}", running=True)
            self.log_terminal(f"\n--- {mode_str} {label} ---\n", "info")
            self.log_output(f"[{time.strftime('%H:%M:%S')}] {mode_str} {file_path or label}\n", "info")
            if debug_mode:
                self.select_sidebar_view("debug", allow_toggle=False)
                self.log_debug(f"--- Debug session started: {label} ---\n", "info")

            # Resolve script directory without global os.chdir()
            base_dir = os.path.dirname(os.path.abspath(file_path)) if file_path else self.project_root
            current_file = os.path.abspath(file_path) if file_path else None
            show_tb = bool(self.settings.get("indlan_debug_tracebacks", True))

            debugger = None
            if debug_mode:
                bps = self._collect_all_breakpoints()
                debugger = DebugController(
                    breakpoints=bps,
                    on_pause=lambda f, ln, vars_snap, stack: self.after(0, lambda: self._on_debug_paused(f, ln, vars_snap, stack)),
                    on_resume=lambda: self.after(0, self._on_debug_resumed),
                    start_paused=(len(bps) == 0),
                )
            self.active_debugger = debugger
            self._set_debug_controls_state(running=True, paused=False)

            def worker():
                old_stdout, old_stderr = sys.stdout, sys.stderr
                sys.stdout = _StreamRedirector(lambda txt: self.after(0, lambda t=txt: (self.log_terminal(t, "stdout"), self.log_output(t, "stdout"))))
                sys.stderr = _StreamRedirector(lambda txt: self.after(0, lambda t=txt: (self.log_terminal(t, "stderr"), self.log_output(t, "stderr"))))

                def ide_input(prompt=""):
                    if prompt:
                        self.after(0, lambda p=prompt: self.log_terminal(p, "prompt"))

                    def arm_input():
                        self._waiting_for_input = True
                        self._terminal_input_mark = self.terminal.index("end-1c")
                        self.ensure_bottom_tab(0)
                        self.terminal.mark_set("insert", "end")
                        self.terminal.focus_set()

                    self.after(0, arm_input)
                    while self.is_running:
                        try:
                            return self._input_queue.get(timeout=0.1)
                        except queue.Empty:
                            continue
                    raise IndLanStoppedError("Input cancelled (program stopped)")

                success = False
                stopped = False
                error_obj = None
                try:
                    tokens = tokenize(source)
                    program = parse(tokens)
                    interp = Interpreter(
                        debug=show_tb,
                        input_func=ide_input,
                        base_dir=base_dir,
                        current_file=current_file,
                        debugger=debugger,
                    )
                    self.active_interpreter = interp
                    interp.run(program)
                    success = True
                except IndLanStoppedError as e:
                    stopped = True
                    error_obj = e
                except (LexError, ParseError, IndLanImportError, IndLanRuntimeError) as e:
                    error_obj = e
                except Exception as e:
                    error_obj = e
                finally:
                    sys.stdout = old_stdout
                    sys.stderr = old_stderr

                elapsed = time.time() - self._last_run_start

                def finish():
                    self.is_running = False
                    self._waiting_for_input = False
                    self.active_interpreter = None
                    self.active_debugger = None
                    self._set_debug_controls_state(running=False, paused=False)
                    for ed in self.get_all_editors():
                        ed.set_debug_line(None)

                    if success:
                        msg = f"✔ Finished in {elapsed:.2f}s (exit code 0)\n"
                        self.log_terminal(msg, "success")
                        self.log_output(msg, "success")
                        self.set_exec_status(f"● Exited (0) • {elapsed:.2f}s", running=False)
                        editor.set_error_line(None)
                    elif stopped:
                        msg = f"■ {error_obj}\n"
                        self.log_terminal(msg, "info")
                        self.log_output(msg, "info")
                        self.set_exec_status("● Stopped", running=False)
                    else:
                        err_text = str(error_obj)
                        self.log_terminal(err_text + "\n", "stderr")
                        self.log_output(err_text + "\n", "stderr")
                        if debug_mode:
                            self.log_debug(err_text + "\n", "stderr")
                        self.set_exec_status("✖ Exited with error", running=False)
                        err_line = getattr(error_obj, "line", None)
                        if err_line:
                            editor.set_error_line(err_line)
                            for item in self.problems_tree.get_children():
                                self.problems_tree.delete(item)
                            self.problems_tree.insert("", "end", values=("Error", label, err_line, err_text.splitlines()[0]))
                    self._show_shell_prompt()

                self.after(0, finish)

            threading.Thread(target=worker, daemon=True).start()

    def _run_python_file(self, editor):
        if not editor.file_path:
            if not self.save_file_as(editor):
                return
        elif editor.is_modified:
            self.save_file(editor)

        py_exe = self.settings.get("python_path", sys.executable) or sys.executable
        file_path = editor.file_path
        cwd = os.path.dirname(file_path)
        self.is_running = True
        self._last_run_start = time.time()
        self.ensure_bottom_tab(0)
        self.set_exec_status(f"● Running Python: {os.path.basename(file_path)}", running=True)
        self.log_terminal(f"\n--- Running {os.path.basename(file_path)} ---\n", "info")
        self._set_debug_controls_state(running=True, paused=False)

        def worker():
            try:
                proc = subprocess.Popen(
                    [py_exe, "-u", file_path],
                    cwd=cwd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.PIPE,
                    text=True,
                )
                self.active_subproc = proc
                out, err = proc.communicate()
                self.active_subproc = None
                rc = proc.returncode
            except Exception as e:
                out, err, rc = "", str(e), 1

            elapsed = time.time() - self._last_run_start

            def done():
                self.is_running = False
                self._set_debug_controls_state(running=False, paused=False)
                if out:
                    self.log_terminal(out, "stdout")
                    self.log_output(out, "stdout")
                if err:
                    self.log_terminal(err, "stderr")
                    self.log_output(err, "stderr")
                if rc == 0:
                    self.log_terminal(f"✔ Python finished in {elapsed:.2f}s\n", "success")
                    self.set_exec_status(f"● Exited (0) • {elapsed:.2f}s", running=False)
                else:
                    self.log_terminal(f"✖ Python exited with code {rc}\n", "stderr")
                    self.set_exec_status(f"✖ Exited ({rc})", running=False)
                self._show_shell_prompt()

            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_debug_paused(self, file_path, line, vars_snapshot, stack):
        self._set_debug_controls_state(running=True, paused=True)
        self.set_exec_status(f"⏸ Paused at line {line}", running=True)
        self.log_debug(f"Paused at {os.path.basename(file_path) if file_path else '<script>'}:{line}\n", "info")

        # Highlight paused line in matching editor tab
        target_ed = self.get_current_editor()
        if file_path:
            norm = os.path.normcase(os.path.abspath(file_path))
            for ed in self.get_all_editors():
                if ed.file_path and os.path.normcase(ed.file_path) == norm:
                    target_ed = ed
                    break
        for ed in self.get_all_editors():
            ed.set_debug_line(line if ed is target_ed else None)
        if target_ed:
            self.notebook.select(target_ed)

        # Populate variables inspector
        for item in self.vars_tree.get_children():
            self.vars_tree.delete(item)
        for name, val in vars_snapshot.items():
            tname = type(val).__name__
            rep = repr(val)
            if len(rep) > 80:
                rep = rep[:77] + "..."
            self.vars_tree.insert("", "end", values=(name, tname, rep))

        # Populate call stack
        for item in self.stack_tree.get_children():
            self.stack_tree.delete(item)
        for frame in reversed(stack):
            fname = os.path.basename(frame["file"]) if frame.get("file") else "<script>"
            self.stack_tree.insert("", "end", values=(frame.get("name", "<module>"), f"{fname}:{frame.get('line', '?')}"))

    def _on_debug_resumed(self):
        self._set_debug_controls_state(running=True, paused=False)
        for ed in self.get_all_editors():
            ed.set_debug_line(None)

    def debug_continue(self):
        if self.active_debugger:
            self.active_debugger.continue_run()

    def debug_pause(self):
        if self.active_debugger:
            self.active_debugger.request_pause()

    def debug_step_over(self):
        if self.active_debugger:
            self.active_debugger.step_over()

    def debug_step_into(self):
        if self.active_debugger:
            self.active_debugger.step_into()

    def debug_step_out(self):
        if self.active_debugger:
            self.active_debugger.step_out()

    def stop_execution(self):
        self._waiting_for_input = False
        self._input_queue.put("")
        if self.active_interpreter:
            self.active_interpreter.request_stop()
        if self.active_debugger:
            self.active_debugger.stop()
        if self.active_subproc and self.active_subproc.poll() is None:
            try:
                self.active_subproc.terminate()
            except Exception:
                pass
        self.set_exec_status("● Stop requested", running=False)

    def _on_debug_expr_eval(self, event=None):
        expr = self.debug_expr_entry.get().strip()
        if not expr:
            return
        self.debug_expr_entry.delete(0, "end")
        self.log_debug(f"> {expr}\n", "prompt")
        if not self.active_debugger or not self.active_debugger.is_paused():
            self.log_debug("Debugger is not paused.\n", "stderr")
            return
        try:
            val = self.active_debugger.evaluate_in_frame(expr)
            self.log_debug(f"{repr(val)}\n", "stdout")
        except Exception as e:
            self.log_debug(f"{e}\n", "stderr")

    # ------------------------------------------------------------------ #
    # Edit Helpers, Command Palette, Settings, Help
    # ------------------------------------------------------------------ #

    def _editor_event(self, virtual_evt):
        ed = self.get_current_editor()
        if ed:
            ed.text.event_generate(virtual_evt)

    def undo_action(self):
        ed = self.get_current_editor()
        if ed:
            try:
                ed.text.edit_undo()
                ed.highlight_syntax()
                ed.gutter.redraw()
            except tk.TclError:
                pass

    def redo_action(self):
        ed = self.get_current_editor()
        if ed:
            try:
                ed.text.edit_redo()
                ed.highlight_syntax()
                ed.gutter.redraw()
            except tk.TclError:
                pass

    def format_current_file(self):
        ed = self.get_current_editor()
        if ed:
            ed.format_document()
            self.set_exec_status("Formatted document")

    def goto_line_dialog(self):
        ed = self.get_current_editor()
        if not ed:
            return
        ln = simpledialog.askinteger("Go to Line", "Line number:", minvalue=1, parent=self)
        if ln:
            ed.goto_line(ln)

    def insert_template(self, tmpl_name):
        if tmpl_name in TEMPLATES:
            ed = self.get_current_editor()
            if ed:
                ed.set_content(TEMPLATES[tmpl_name], mark_clean=False)
                self.set_exec_status(f"Loaded template: {tmpl_name}")

    def toggle_word_wrap(self):
        new_val = not bool(self.settings.get("word_wrap", False))
        self.settings.set("word_wrap", new_val)
        self.settings.save()
        for ed in self.get_all_editors():
            ed.set_word_wrap(new_val)
        self.set_exec_status(f"Word Wrap: {'On' if new_val else 'Off'}")

    def increase_font(self):
        size = min(36, int(self.settings.get("font_size", 13)) + 1)
        self.settings.set("font_size", size)
        self.settings.save()
        for ed in self.get_all_editors():
            ed.set_font(size=size)

    def decrease_font(self):
        size = max(8, int(self.settings.get("font_size", 13)) - 1)
        self.settings.set("font_size", size)
        self.settings.save()
        for ed in self.get_all_editors():
            ed.set_font(size=size)

    def reset_font(self):
        self.settings.set("font_size", 13)
        self.settings.save()
        for ed in self.get_all_editors():
            ed.set_font(size=13)

    def show_command_palette(self):
        t = self.theme
        dlg = tk.Toplevel(self)
        dlg.title("Command Palette")
        dlg.geometry("520x360")
        dlg.configure(bg=t["panel_bg"])
        dlg.transient(self)
        dlg.grab_set()

        commands = [
            ("File: New File (Ctrl+N)", self.new_file),
            ("File: Open File (Ctrl+O)", self.open_file),
            ("File: Open Folder", self.open_folder),
            ("File: Save (Ctrl+S)", self.save_file),
            ("File: Save As (Ctrl+Shift+S)", self.save_file_as),
            ("File: Save All", self.save_all_files),
            ("Project: New Project (Ctrl+Shift+N)", self.new_project_dialog),
            ("Project: Save Project", self.save_project),
            ("Project: Import Existing Project", self.import_project_dialog),
            ("Run: Run Current File (F5)", self.run_code),
            ("Run: Stop Execution (Shift+F5)", self.stop_execution),
            ("Debug: Start Debugging", self.debug_code),
            ("Debug: Toggle Breakpoint (F9)", self.toggle_breakpoint_current),
            ("Edit: Find (Ctrl+F)", self.show_search),
            ("Edit: Replace (Ctrl+H)", self.show_replace),
            ("Edit: Go to Line (Ctrl+G)", self.goto_line_dialog),
            ("Edit: Format Document", self.format_current_file),
            ("View: Toggle Sidebar", self.toggle_sidebar),
            ("View: Toggle Terminal (Ctrl+`)", self.toggle_bottom_panel),
            ("View: Switch to Dark Theme", lambda: self.apply_theme("dark")),
            ("View: Switch to Light Theme", lambda: self.apply_theme("light")),
            ("View: Toggle Word Wrap", self.toggle_word_wrap),
            ("View: Zoom In (Ctrl++)", self.increase_font),
            ("View: Zoom Out (Ctrl+-)", self.decrease_font),
            ("Settings: Open Preferences", self.show_settings_dialog),
        ]

        search_var = tk.StringVar()
        ent = tk.Entry(dlg, textvariable=search_var, bg=t["input_bg"], fg=t["text"], insertbackground=t["cursor"], relief="flat", font=("Segoe UI", 11))
        ent.pack(fill="x", padx=12, pady=10)
        ent.focus_set()

        lb = tk.Listbox(dlg, bg=t["sidebar_bg"], fg=t["text"], selectbackground=t["accent"], selectforeground="#FFFFFF", borderwidth=0, highlightthickness=0, font=("Segoe UI", 10))
        lb.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        visible_cmds = []

        def refresh_list(*_):
            q = search_var.get().strip().lower()
            lb.delete(0, "end")
            visible_cmds.clear()
            for label, fn in commands:
                if q in label.lower():
                    lb.insert("end", label)
                    visible_cmds.append(fn)
            if visible_cmds:
                lb.selection_set(0)

        def run_selected(event=None):
            sel = lb.curselection()
            idx = sel[0] if sel else 0
            if 0 <= idx < len(visible_cmds):
                fn = visible_cmds[idx]
                dlg.destroy()
                self.after(10, fn)

        search_var.trace_add("write", refresh_list)
        ent.bind("<Return>", run_selected)
        ent.bind("<Escape>", lambda e: dlg.destroy())
        lb.bind("<Double-Button-1>", run_selected)
        lb.bind("<Return>", run_selected)
        refresh_list()

    def show_settings_dialog(self):
        t = self.theme
        dlg = tk.Toplevel(self)
        dlg.title("IndLan IDE Settings")
        dlg.geometry("540x520")
        dlg.configure(bg=t["bg"])
        dlg.transient(self)
        dlg.grab_set()

        form = tk.Frame(dlg, bg=t["bg"], padx=18, pady=12)
        form.pack(fill="both", expand=True)

        def add_row(row_idx, label):
            tk.Label(form, text=label, bg=t["bg"], fg=t["text"], anchor="w", font=("Segoe UI", 9)).grid(row=row_idx, column=0, sticky="w", pady=6)

        add_row(0, "Font Family:")
        families = sorted(set(tkfont.families()))
        font_fam_var = tk.StringVar(value=self.settings.get("font_family"))
        ttk.Combobox(form, textvariable=font_fam_var, values=families, width=28).grid(row=0, column=1, sticky="ew", pady=6)

        add_row(1, "Font Size:")
        font_size_var = tk.IntVar(value=int(self.settings.get("font_size", 13)))
        tk.Spinbox(form, from_=8, to=36, textvariable=font_size_var, bg=t["input_bg"], fg=t["text"], relief="flat").grid(row=1, column=1, sticky="w", pady=6)

        add_row(2, "Theme:")
        theme_var = tk.StringVar(value=self.settings.get("theme", "dark"))
        ttk.Combobox(form, textvariable=theme_var, values=["dark", "light"], state="readonly", width=15).grid(row=2, column=1, sticky="w", pady=6)

        add_row(3, "Tab Size:")
        tab_var = tk.IntVar(value=int(self.settings.get("tab_size", 4)))
        tk.Spinbox(form, from_=2, to=8, textvariable=tab_var, bg=t["input_bg"], fg=t["text"], relief="flat").grid(row=3, column=1, sticky="w", pady=6)

        add_row(4, "Auto-Save Before Run:")
        autosave_var = tk.BooleanVar(value=bool(self.settings.get("auto_save", False)))
        tk.Checkbutton(form, variable=autosave_var, bg=t["bg"], selectcolor=t["input_bg"], activebackground=t["bg"]).grid(row=4, column=1, sticky="w", pady=6)

        add_row(5, "Word Wrap:")
        wrap_var = tk.BooleanVar(value=bool(self.settings.get("word_wrap", False)))
        tk.Checkbutton(form, variable=wrap_var, bg=t["bg"], selectcolor=t["input_bg"], activebackground=t["bg"]).grid(row=5, column=1, sticky="w", pady=6)

        add_row(6, "Default Project Directory:")
        proj_dir_var = tk.StringVar(value=self.settings.get("default_project_dir"))
        tk.Entry(form, textvariable=proj_dir_var, bg=t["input_bg"], fg=t["text"], relief="flat", width=34).grid(row=6, column=1, sticky="ew", pady=6)

        add_row(7, "Terminal Font Size:")
        term_size_var = tk.IntVar(value=int(self.settings.get("terminal_font_size", 11)))
        tk.Spinbox(form, from_=8, to=24, textvariable=term_size_var, bg=t["input_bg"], fg=t["text"], relief="flat").grid(row=7, column=1, sticky="w", pady=6)

        add_row(8, "Clear Terminal on Run:")
        clear_run_var = tk.BooleanVar(value=bool(self.settings.get("terminal_clear_on_run", False)))
        tk.Checkbutton(form, variable=clear_run_var, bg=t["bg"], selectcolor=t["input_bg"], activebackground=t["bg"]).grid(row=8, column=1, sticky="w", pady=6)

        add_row(9, "Python Interpreter Path:")
        py_path_var = tk.StringVar(value=self.settings.get("python_path", sys.executable))
        tk.Entry(form, textvariable=py_path_var, bg=t["input_bg"], fg=t["text"], relief="flat", width=34).grid(row=9, column=1, sticky="ew", pady=6)

        add_row(10, "IndLan Debug Tracebacks:")
        tb_var = tk.BooleanVar(value=bool(self.settings.get("indlan_debug_tracebacks", True)))
        tk.Checkbutton(form, variable=tb_var, bg=t["bg"], selectcolor=t["input_bg"], activebackground=t["bg"]).grid(row=10, column=1, sticky="w", pady=6)

        form.columnconfigure(1, weight=1)

        def save_settings():
            self.settings.set("font_family", font_fam_var.get())
            self.settings.set("font_size", int(font_size_var.get()))
            self.settings.set("theme", theme_var.get())
            self.settings.set("tab_size", int(tab_var.get()))
            self.settings.set("auto_save", bool(autosave_var.get()))
            self.settings.set("word_wrap", bool(wrap_var.get()))
            self.settings.set("default_project_dir", proj_dir_var.get().strip())
            self.settings.set("terminal_font_size", int(term_size_var.get()))
            self.settings.set("terminal_clear_on_run", bool(clear_run_var.get()))
            self.settings.set("python_path", py_path_var.get().strip() or sys.executable)
            self.settings.set("indlan_debug_tracebacks", bool(tb_var.get()))
            self.settings.save()

            for ed in self.get_all_editors():
                ed.set_font(family=font_fam_var.get(), size=int(font_size_var.get()))
                ed.set_tab_size(int(tab_var.get()))
                ed.set_word_wrap(bool(wrap_var.get()))
            self.apply_theme(theme_var.get())
            dlg.destroy()

        btn_row = tk.Frame(dlg, bg=t["bg"], pady=10)
        btn_row.pack(fill="x")
        tk.Button(btn_row, text="Save Settings", command=save_settings, bg=t["accent"], fg="#FFFFFF", relief="flat", font=("Segoe UI", 9, "bold"), padx=16, pady=6).pack(side="right", padx=18)
        tk.Button(btn_row, text="Cancel", command=dlg.destroy, bg=t["panel_bg"], fg=t["text"], relief="flat", padx=12, pady=6).pack(side="right")

    def show_shortcuts(self):
        msg = (
            "IndLan IDE Keyboard Shortcuts:\n\n"
            "Ctrl + N           New file\n"
            "Ctrl + O           Open file\n"
            "Ctrl + S           Save\n"
            "Ctrl + Shift + S   Save As\n"
            "Ctrl + Shift + N   New project\n"
            "Ctrl + F           Find\n"
            "Ctrl + H           Replace\n"
            "Ctrl + Z           Undo\n"
            "Ctrl + Y           Redo\n"
            "Ctrl + Plus        Zoom in\n"
            "Ctrl + Minus       Zoom out\n"
            "Ctrl + 0           Reset zoom\n"
            "Ctrl + G           Go to line\n"
            "F5                 Run current file\n"
            "Shift + F5         Stop execution\n"
            "F9                 Toggle breakpoint\n"
            "F10 / F11          Step Over / Step Into\n"
            "Shift + F11        Step Out\n"
            "Ctrl + `           Toggle terminal panel\n"
            "Ctrl + Shift + P   Command palette\n"
        )
        messagebox.showinfo("Keyboard Shortcuts", msg)

    def show_docs(self):
        msg = (
            f"IndLan {VERSION} Language Reference:\n\n"
            "Keywords (Hindi / English):\n"
            "• maano / let        Variable assignment\n"
            "• chhap / print      Print output\n"
            "• agar / if          Conditional branch\n"
            "• nahito_agar / elif Else-if branch\n"
            "• nahito / warna / else  Else branch\n"
            "• jabtak / while     While loop\n"
            "• pratyek / for      For-each loop\n"
            "• kaam / fun         Function definition\n"
            "• vapas / return     Return value\n"
            "• varg / class       Class definition\n"
            "• aayat / import     Import module\n"
            "• se / from          Import specific symbol\n"
            "• ke_roop_mein / as  Module alias\n\n"
            "Standard Modules:\n"
            "• random, time, math (ganit), os, json, string, statistics, calendar, uuid, hashlib\n\n"
            "Data Science:\n"
            "• pandas (csv_padho, csv_likho, shuru, aakhir, vivaran, jaankari, ...)\n"
            "• numpy (sarni, kram, shunya, ek, madhya, yog, ...)\n"
        )
        messagebox.showinfo("IndLan Documentation", msg)

    def show_about(self):
        msg = (
            f"IndLan {VERSION} Desktop IDE\n"
            "CODE IN YOUR LANGUAGE.\n\n"
            "Creator: Bhavya S. Solanki\n"
            "Website: https://www.indlan.me/\n"
            "GitHub: https://github.com/BSS2707/indlan-2.0\n"
            "PyPI: https://pypi.org/project/indlan/\n\n"
            "Offline bilingual IDE for IndLan and Python."
        )
        messagebox.showinfo(f"About IndLan {VERSION}", msg)

    # ------------------------------------------------------------------ #
    # Keyboard Shortcuts & Close
    # ------------------------------------------------------------------ #

    def _bind_shortcuts(self):
        self.bind_all("<Control-n>", lambda e: self.new_file())
        self.bind_all("<Control-N>", lambda e: self.new_file())
        self.bind_all("<Control-o>", lambda e: self.open_file())
        self.bind_all("<Control-O>", lambda e: self.open_file())
        self.bind_all("<Control-s>", lambda e: self.save_file())
        self.bind_all("<Control-Shift-S>", lambda e: self.save_file_as())
        self.bind_all("<Control-Shift-s>", lambda e: self.save_file_as())
        self.bind_all("<Control-Shift-N>", lambda e: self.new_project_dialog())
        self.bind_all("<Control-Shift-n>", lambda e: self.new_project_dialog())
        self.bind_all("<Control-f>", lambda e: self.show_search())
        self.bind_all("<Control-F>", lambda e: self.show_search())
        self.bind_all("<Control-h>", lambda e: self.show_replace())
        self.bind_all("<Control-H>", lambda e: self.show_replace())
        self.bind_all("<Control-g>", lambda e: self.goto_line_dialog())
        self.bind_all("<Control-G>", lambda e: self.goto_line_dialog())
        self.bind_all("<Control-w>", lambda e: self.close_current_tab())
        self.bind_all("<Control-z>", lambda e: (self.undo_action(), "break")[1])
        self.bind_all("<Control-Z>", lambda e: (self.undo_action(), "break")[1])
        self.bind_all("<Control-y>", lambda e: (self.redo_action(), "break")[1])
        self.bind_all("<Control-Y>", lambda e: (self.redo_action(), "break")[1])
        self.bind_all("<Control-plus>", lambda e: self.increase_font())
        self.bind_all("<Control-equal>", lambda e: self.increase_font())
        self.bind_all("<Control-KP_Add>", lambda e: self.increase_font())
        self.bind_all("<Control-minus>", lambda e: self.decrease_font())
        self.bind_all("<Control-KP_Subtract>", lambda e: self.decrease_font())
        self.bind_all("<Control-0>", lambda e: self.reset_font())
        self.bind_all("<Control-Tab>", lambda e: (self.next_tab(), "break")[1])
        self.bind_all("<Control-Shift-Tab>", lambda e: (self.prev_tab(), "break")[1])
        self.bind_all("<F5>", lambda e: self.run_code())
        self.bind_all("<Shift-F5>", lambda e: self.stop_execution())
        self.bind_all("<F9>", lambda e: self.toggle_breakpoint_current())
        self.bind_all("<F10>", lambda e: self.debug_step_over())
        self.bind_all("<F11>", lambda e: self.debug_step_into())
        self.bind_all("<Shift-F11>", lambda e: self.debug_step_out())
        self.bind_all("<Control-grave>", lambda e: self.toggle_bottom_panel())
        self.bind_all("<Control-Shift-P>", lambda e: self.show_command_palette())
        self.bind_all("<Control-Shift-p>", lambda e: self.show_command_palette())

    def _pump_gui_calls(self):
        """Main-thread loop: drain queued GUI calls from worker threads."""
        try:
            while True:
                fn, result_q = self._gui_call_queue.get_nowait()
                try:
                    result_q.put((True, fn()))
                except Exception as exc:
                    result_q.put((False, exc))
        except queue.Empty:
            pass
        try:
            self.after(50, self._pump_gui_calls)
        except Exception:
            pass

    def _dispatch_gui_call(self, fn):
        """
        Execute ``fn`` on the Tkinter main thread and return its result.
        Called from interpreter worker threads (e.g. matplotlib.pyplot.show()).
        The worker blocks on a queue while the main event loop keeps running,
        so the IDE stays responsive.
        """
        result_q = queue.Queue()
        try:
            self._gui_call_queue.put_nowait((fn, result_q))
        except Exception:
            return fn()
        while True:
            try:
                ok, value = result_q.get(timeout=0.1)
                break
            except queue.Empty:
                if not self._accepting_gui_calls:
                    raise IndLanRuntimeError("GUI call aborted: IDE is closing")
        if not ok:
            raise value
        return value

    def on_close(self):
        unsaved = [ed for ed in self.get_all_editors() if ed.is_modified]
        if unsaved:
            choice = messagebox.askyesnocancel("Unsaved Files", f"You have {len(unsaved)} unsaved file(s). Save all before exiting?")
            if choice is None:
                return
            if choice is True:
                self.save_all_files()
        self.stop_execution()
        self._accepting_gui_calls = False
        register_gui_dispatcher(None)
        self.destroy()


def main():
    app = IndLanIDE()
    app.mainloop()


if __name__ == "__main__":
    main()
