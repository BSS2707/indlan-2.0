"""
IndLan IDE Core Components
Themes, persistent SettingsManager, ProjectManager, CodeFormatter,
DiagnosticsChecker, EditorGutter (line numbers, breakpoints, folding),
and CodeEditorTab (.ind and .py syntax highlighting, auto-indent,
auto-close brackets/quotes, large file support, code folding).
"""

import ast
import json
import keyword
import os
import re
import sys
import tkinter as tk
from tkinter import ttk, font as tkfont

from lexer import tokenize, LexError, HINDI_ALIASES, KEYWORDS
from ind_parser import parse, ParseError
from py_bridge import HINDI_METHOD_ALIASES

VERSION = "2.1.4"

# Exact palette specified for IndLan Dark Theme + complementary Light Theme
THEMES = {
    "dark": {
        "name": "dark",
        "bg": "#0D1117",
        "editor_bg": "#0B1220",
        "sidebar_bg": "#111827",
        "panel_bg": "#161B22",
        "activity_bg": "#0D1117",
        "toolbar_bg": "#161B22",
        "statusbar_bg": "#111827",
        "tab_bg": "#111827",
        "tab_active_bg": "#0B1220",
        "accent": "#FF6F20",
        "accent2": "#FF8C00",
        "text": "#F5F7FA",
        "muted": "#9FB0C7",
        "border": "#243044",
        "input_bg": "#0D1117",
        "select_bg": "#264F78",
        "current_line": "#132038",
        "gutter_bg": "#0B1220",
        "gutter_fg": "#637794",
        "cursor": "#FF8C00",
        "breakpoint": "#F44747",
        "debug_line": "#3B2E12",
        "error_line": "#3A161B",
        # Syntax colors
        "syn_kw_hi": "#FF8C00",
        "syn_kw_en": "#C586C0",
        "syn_string": "#7EE787",
        "syn_number": "#F7B977",
        "syn_comment": "#6E819B",
        "syn_operator": "#79C0FF",
        "syn_function": "#D2A8FF",
        "syn_class": "#FFA657",
        "syn_module": "#4EC9B0",
        "syn_builtin": "#56D364",
        "syn_alias": "#39C5CF",
        # Status colors
        "success": "#3FB950",
        "error": "#F85149",
        "warning": "#D29922",
        "info": "#58A6FF",
    },
    "light": {
        "name": "light",
        "bg": "#F3F4F6",
        "editor_bg": "#FFFFFF",
        "sidebar_bg": "#F8FAFC",
        "panel_bg": "#EEF2F7",
        "activity_bg": "#E5E9F0",
        "toolbar_bg": "#EEF2F7",
        "statusbar_bg": "#E5E9F0",
        "tab_bg": "#E5E9F0",
        "tab_active_bg": "#FFFFFF",
        "accent": "#FF6F20",
        "accent2": "#FF8C00",
        "text": "#111827",
        "muted": "#526075",
        "border": "#CBD5E1",
        "input_bg": "#FFFFFF",
        "select_bg": "#BFDBFE",
        "current_line": "#F1F5F9",
        "gutter_bg": "#F8FAFC",
        "gutter_fg": "#94A3B8",
        "cursor": "#FF6F20",
        "breakpoint": "#DC2626",
        "debug_line": "#FEF3C7",
        "error_line": "#FEE2E2",
        # Syntax colors
        "syn_kw_hi": "#D95B00",
        "syn_kw_en": "#7C3AED",
        "syn_string": "#15803D",
        "syn_number": "#B45309",
        "syn_comment": "#64748B",
        "syn_operator": "#0369A1",
        "syn_function": "#6D28D9",
        "syn_class": "#C2410C",
        "syn_module": "#0F766E",
        "syn_builtin": "#047857",
        "syn_alias": "#0284C7",
        # Status colors
        "success": "#16A34A",
        "error": "#DC2626",
        "warning": "#CA8A04",
        "info": "#2563EB",
    },
}

DEFAULT_SETTINGS = {
    "font_family": "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono",
    "font_size": 13,
    "theme": "dark",
    "tab_size": 4,
    "auto_save": False,
    "word_wrap": False,
    "default_project_dir": os.path.join(os.path.expanduser("~"), "IndLanProjects"),
    "terminal_font_size": 11,
    "terminal_clear_on_run": False,
    "python_path": sys.executable,
    "indlan_debug_tracebacks": True,
    "recent_projects": [],
    "last_folder": "",
}

INDLAN_KEYWORDS_HIGHLIGHT = sorted(
    set(KEYWORDS) | set(HINDI_ALIASES.keys()) | {"warna"}
)

INDLAN_BUILTINS = [
    "print", "chhap", "len", "range", "str", "int", "float", "bool", "list", "dict",
    "open", "input", "aalao", "input_int", "number_dalao", "input_float",
    "decimal_dalao", "input_bool", "haan_na", "type", "append", "pop", "keys",
    "values", "abs", "sqrt", "max", "min", "floor", "ceil", "round", "char",
    "has", "insert", "remove", "csv_padho", "csv_likho", "csv_jodo",
    "csv_badlo", "csv_chhano", "json_padho", "json_likho", "excel_padho",
    "excel_likho",
]

PYTHON_BUILTINS = [
    "print", "len", "range", "str", "int", "float", "bool", "list", "dict",
    "set", "tuple", "open", "input", "type", "isinstance", "hasattr", "getattr",
    "setattr", "enumerate", "zip", "map", "filter", "sorted", "reversed",
    "sum", "min", "max", "abs", "round", "any", "all", "super", "Exception",
]

TEMPLATES = {
    "Data Science (Hindi)": """aayat pandas ke_roop_mein pd
aayat numpy ke_roop_mein np
aayat matplotlib.pyplot ke_roop_mein plt

se sklearn.model_selection aayat train_test_split
se sklearn.ensemble aayat RandomForestClassifier
se sklearn.metrics aayat satikta_ank

chhap("=== IndLan Data Science Pipeline ===")

maano X = np.sarni([[1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [6, 7], [7, 8], [8, 9]])
maano y = np.sarni([0, 0, 0, 0, 1, 1, 1, 1])

maano X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.25,
    random_state=42
)

maano model = RandomForestClassifier(random_state=42)
model.sikhao(X_train, y_train)

maano prediction = model.bhavishyavani(X_test)
chhap("Predictions:", prediction)
chhap("Accuracy:", satikta_ank(y_test, prediction))
""",

    "English Python Pipeline": """import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score

print("=== English Data Science Pipeline ===")

X = np.array([[1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [6, 7], [7, 8], [8, 9]])
y = np.array([0, 0, 0, 0, 1, 1, 1, 1])

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, random_state=42)

model = RandomForestClassifier(random_state=42)
model.fit(X_train, y_train)

prediction = model.predict(X_test)
print("Prediction:", prediction)
print("Accuracy:", accuracy_score(y_test, prediction))
""",

    "Standard Library Showcase": """aayat random
aayat math ke_roop_mein ganit
aayat time
aayat json
aayat statistics
aayat uuid
aayat hashlib

chhap("Random int:", random.purnank(1, 100))
chhap("Sqrt(64):", ganit.vargmool(64), "| Pi:", ganit.pi)
chhap("Today:", time.aaj(), "| Year:", time.varsh())
chhap("Mean:", statistics.mean([10, 20, 30, 40]))
chhap("UUID4:", uuid.uuid4())
chhap("SHA256:", hashlib.sha256("IndLan").hexdigest())
""",

    "Native CSV & JSON": """maano students = [
    {"name": "Aarav", "score": 95},
    {"name": "Diya", "score": 98},
    {"name": "Kabir", "score": 88}
]

csv_likho("students_sample.csv", students)
maano loaded_csv = csv_padho("students_sample.csv")
chhap("CSV Loaded:", loaded_csv)

maano config = {"version": "2.1.4", "language": "IndLan", "active": true}
json_likho("config_sample.json", config)
maano loaded_json = json_padho("config_sample.json")
chhap("JSON Loaded:", loaded_json)
""",

    "Classes & Functions": """varg Student {
    kaam init(naam, roll) {
        yeh.naam = naam
        yeh.roll = roll
    }

    kaam parichay() {
        chhap("Namaste, mera naam", yeh.naam, "hai aur Roll No:", yeh.roll)
    }
}

maano s1 = naya Student("Rohan", 101)
s1.parichay()
""",

    "F-Strings & String Methods": """maano naam = "Bhavya"
maano umar = 17

chhap(f"Namaste {naam}!")
chhap(f"Agli baar aap {umar + 1} ke honge.")

maano text = "  hello world  "
chhap("Title:", text.strip().title())
chhap("Upper:", text.upper())
chhap("Replace:", text.replace("world", "IndLan"))
chhap("Count 'l':", text.count("l"))
""",
}

PROJECT_TEMPLATES = {
    "Empty Project": '// IndLan Project - CODE IN YOUR LANGUAGE.\nchhap("Namaste IndLan!")\n',
    "Data Science (Hindi)": TEMPLATES["Data Science (Hindi)"],
    "Data Science (English)": TEMPLATES["English Python Pipeline"],
    "Console Application": """// Interactive IndLan Console App
maano naam = aalao("Apna naam likhein: ")
maano umar = number_dalao("Apni umar likhein: ")

agar umar >= 18 {
    chhap(f"Namaste {naam}, aap adult hain!")
} warna {
    chhap(f"Namaste {naam}, swagat hai!")
}
""",
    "Standard Library Demo": TEMPLATES["Standard Library Showcase"],
}


class SettingsManager:
    """Persistent IDE settings stored in JSON."""

    def __init__(self, settings_path=None):
        if settings_path is None:
            config_dir = os.path.join(os.path.expanduser("~"), ".indlan")
            self.settings_path = os.path.join(config_dir, "settings.json")
        else:
            self.settings_path = os.path.abspath(settings_path)
        self.data = dict(DEFAULT_SETTINGS)
        self.load()

    def load(self):
        if os.path.isfile(self.settings_path):
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        if k in DEFAULT_SETTINGS:
                            self.data[k] = v
            except Exception:
                pass
        if self.data.get("theme") not in THEMES:
            self.data["theme"] = "dark"
        return self.data

    def save(self):
        parent = os.path.dirname(self.settings_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)

    def get(self, key, default=None):
        return self.data.get(key, DEFAULT_SETTINGS.get(key, default))

    def set(self, key, value):
        self.data[key] = value

    def add_recent_project(self, folder_path):
        norm = os.path.normpath(os.path.abspath(folder_path))
        recent = [p for p in self.data.get("recent_projects", []) if os.path.normcase(p) != os.path.normcase(norm)]
        recent.insert(0, norm)
        self.data["recent_projects"] = recent[:10]
        self.save()


class ProjectManager:
    """Creates, loads, saves, and imports IndLan project folders."""
    PROJECT_FILE = "indlan_project.json"

    @classmethod
    def create_project(cls, parent_dir, name, template_name="Empty Project"):
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Project name cannot be empty")
        project_dir = os.path.normpath(os.path.join(os.path.abspath(parent_dir), clean_name))
        os.makedirs(project_dir, exist_ok=True)
        main_file = os.path.join(project_dir, "main.ind")
        if not os.path.exists(main_file):
            content = PROJECT_TEMPLATES.get(template_name, PROJECT_TEMPLATES["Empty Project"])
            with open(main_file, "w", encoding="utf-8") as f:
                f.write(content)
        meta = {
            "name": clean_name,
            "version": VERSION,
            "entry": "main.ind",
            "template": template_name,
            "tab_size": 4,
            "open_files": ["main.ind"],
            "active_file": "main.ind",
        }
        cls.save_project(project_dir, meta)
        return project_dir, meta

    @classmethod
    def load_project(cls, project_dir):
        project_dir = os.path.normpath(os.path.abspath(project_dir))
        meta_path = os.path.join(project_dir, cls.PROJECT_FILE)
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                if isinstance(meta, dict):
                    return meta
            except Exception:
                pass
        return {
            "name": os.path.basename(project_dir) or project_dir,
            "version": VERSION,
            "entry": "main.ind",
            "tab_size": 4,
            "open_files": [],
            "active_file": "",
        }

    @classmethod
    def save_project(cls, project_dir, meta):
        project_dir = os.path.normpath(os.path.abspath(project_dir))
        meta_path = os.path.join(project_dir, cls.PROJECT_FILE)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

    @classmethod
    def import_project(cls, folder_dir):
        folder_dir = os.path.normpath(os.path.abspath(folder_dir))
        if not os.path.isdir(folder_dir):
            raise ValueError(f"Directory does not exist: {folder_dir}")
        meta = cls.load_project(folder_dir)
        # Auto-detect entry file if main.ind doesn't exist
        if not os.path.isfile(os.path.join(folder_dir, meta.get("entry", "main.ind"))):
            for fname in sorted(os.listdir(folder_dir)):
                if fname.endswith(".ind"):
                    meta["entry"] = fname
                    break
        cls.save_project(folder_dir, meta)
        return folder_dir, meta


class CodeFormatter:
    """Offline code formatter for .ind, .py, and .json files."""

    @staticmethod
    def format_code(source, file_path=None, tab_size=4):
        ext = os.path.splitext(file_path)[1].lower() if file_path else ".ind"
        if ext == ".json":
            try:
                parsed = json.loads(source)
                return json.dumps(parsed, indent=tab_size) + "\n"
            except Exception:
                return source
        if ext == ".py":
            lines = source.replace("\t", " " * tab_size).splitlines()
            cleaned = [line.rstrip() for line in lines]
            return ("\n".join(cleaned).rstrip("\n") + "\n") if cleaned else ""
        return CodeFormatter.format_ind_code(source, tab_size=tab_size)

    @staticmethod
    def format_ind_code(source, tab_size=4):
        lines = source.splitlines()
        formatted = []
        indent = 0
        in_block_comment = False
        unit = " " * tab_size

        for raw in lines:
            stripped = raw.strip()
            if not stripped:
                formatted.append("")
                continue

            if in_block_comment:
                formatted.append((unit * indent) + stripped)
                if "*/" in stripped:
                    in_block_comment = False
                continue

            if stripped.startswith("/*") and "*/" not in stripped:
                formatted.append((unit * indent) + stripped)
                in_block_comment = True
                continue

            # Count braces outside strings/comments
            leading_closes = 0
            for ch in stripped:
                if ch == "}":
                    leading_closes += 1
                else:
                    break
            indent = max(0, indent - leading_closes)

            formatted.append((unit * indent) + stripped)

            # Calculate net braces on the rest of line (ignoring strings & // comments)
            delta = 0
            in_str = None
            i = 0
            while i < len(stripped):
                c = stripped[i]
                if in_str:
                    if c == "\\" and i + 1 < len(stripped):
                        i += 2
                        continue
                    if c == in_str:
                        in_str = None
                else:
                    if c in ('"', "'"):
                        in_str = c
                    elif c == "/" and i + 1 < len(stripped) and stripped[i + 1] == "/":
                        break
                    elif c == "{":
                        delta += 1
                    elif c == "}":
                        delta -= 1
                i += 1
            # Add back leading_closes since we already subtracted them before writing
            indent = max(0, indent + delta + leading_closes)

        res = "\n".join(formatted).rstrip("\n")
        return (res + "\n") if res else ""


class DiagnosticsChecker:
    """Checks .ind, .py, and .json source code for syntax/parse errors."""

    @staticmethod
    def check(source, file_path=None):
        label = os.path.basename(file_path) if file_path else "untitled.ind"
        ext = os.path.splitext(file_path)[1].lower() if file_path else ".ind"
        issues = []

        if ext == ".ind":
            try:
                tokens = tokenize(source)
                parse(tokens)
            except (LexError, ParseError) as e:
                line = getattr(e, "line", 1) or 1
                issues.append(("Error", label, line, str(e)))
            except Exception as e:
                issues.append(("Error", label, 1, str(e)))
        elif ext == ".py":
            try:
                ast.parse(source)
            except SyntaxError as e:
                issues.append(("Error", label, e.lineno or 1, f"SyntaxError: {e.msg}"))
        elif ext == ".json":
            if source.strip():
                try:
                    json.loads(source)
                except json.JSONDecodeError as e:
                    issues.append(("Error", label, e.lineno or 1, f"JSON Error: {e.msg}"))
        return issues


class EditorGutter(tk.Canvas):
    """Gutter displaying breakpoints, line numbers, debug arrow, and code fold markers."""

    def __init__(self, parent, editor_tab, theme, **kwargs):
        super().__init__(parent, bg=theme["gutter_bg"], highlightthickness=0, width=62, **kwargs)
        self.editor_tab = editor_tab
        self.text_widget = editor_tab.text
        self.theme = theme
        self.width = 62
        self._line_y_map = []  # list of (y_top, y_bottom, line_int)
        self.bind("<Button-1>", self._on_click)

    def apply_theme(self, theme):
        self.theme = theme
        self.configure(bg=theme["gutter_bg"])
        self.redraw()

    def _on_click(self, event):
        y = event.y
        target_line = None
        for y_top, y_bot, lnum in self._line_y_map:
            if y_top <= y <= y_bot:
                target_line = lnum
                break
        if target_line is None:
            return
        # Right edge (x >= width - 16) toggles fold if foldable; otherwise toggles breakpoint
        if event.x >= self.width - 16 and target_line in self.editor_tab.foldable_lines():
            self.editor_tab.toggle_fold(target_line)
        else:
            self.editor_tab.toggle_breakpoint(target_line)

    def redraw(self, *args):
        if not self.winfo_exists():
            return
        self.delete("all")
        self._line_y_map = []

        total_lines = int(self.text_widget.index("end-1c").split(".")[0])
        digits = max(3, len(str(total_lines)))
        needed_width = 24 + digits * 8 + 18
        if needed_width != self.width:
            self.width = needed_width
            self.config(width=self.width)

        foldable = self.editor_tab.foldable_lines()
        folded = self.editor_tab.folded_blocks
        breakpoints = self.editor_tab.breakpoints
        debug_line = self.editor_tab.debug_current_line

        i = self.text_widget.index("@0,0")
        font_obj = self.text_widget.cget("font")

        seen_lines = set()
        while True:
            dline = self.text_widget.dlineinfo(i)
            if dline is None:
                break
            lnum = int(str(i).split(".")[0])
            if lnum in seen_lines:
                next_i = self.text_widget.index(f"{i}+1line")
                if next_i == i:
                    break
                i = next_i
                continue
            seen_lines.add(lnum)

            y = dline[1]
            h = dline[3]
            self._line_y_map.append((y, y + h, lnum))

            # Breakpoint dot
            if lnum in breakpoints:
                cy = y + h // 2
                self.create_oval(5, cy - 5, 15, cy + 5, fill=self.theme["breakpoint"], outline="")

            # Debug current-line arrow
            if debug_line == lnum:
                cy = y + h // 2
                self.create_polygon(
                    4, cy - 5, 14, cy, 4, cy + 5,
                    fill=self.theme["accent2"], outline=""
                )

            # Line number
            num_color = self.theme["accent2"] if lnum == debug_line else self.theme["gutter_fg"]
            self.create_text(
                self.width - 18,
                y,
                anchor="ne",
                text=str(lnum),
                fill=num_color,
                font=font_obj,
            )

            # Fold toggle indicator
            if lnum in foldable:
                marker = "▸" if lnum in folded else "▾"
                self.create_text(
                    self.width - 7,
                    y,
                    anchor="n",
                    text=marker,
                    fill=self.theme["muted"],
                    font=("Segoe UI", 9),
                )

            next_i = self.text_widget.index(f"{i}+1line")
            if next_i == i:
                break
            i = next_i


class CodeEditorTab(ttk.Frame):
    """
    Professional code editor tab supporting .ind and .py syntax highlighting,
    line numbers, breakpoints, code folding, auto-indent, auto-closing brackets
    and quotes, current line highlighting, zoom, word wrap, and large files.
    """

    LARGE_FILE_CHAR_THRESHOLD = 80000
    LARGE_FILE_LINE_THRESHOLD = 2000

    def __init__(self, parent, theme=None, settings=None, file_path=None,
                 on_modified_change=None, on_cursor_move=None,
                 on_breakpoint_change=None, on_run_request=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.theme = theme or THEMES["dark"]
        self.settings = settings
        self.file_path = os.path.normpath(os.path.abspath(file_path)) if file_path else None
        self.is_modified = False
        self._loading = False
        self._highlight_after_id = None
        self._fold_cache = {}
        self.folded_blocks = {}  # start_line -> (end_line, tag_name)
        self.breakpoints = set()
        self.debug_current_line = None

        self.on_modified_change = on_modified_change
        self.on_cursor_move = on_cursor_move
        self.on_breakpoint_change = on_breakpoint_change
        self.on_run_request = on_run_request

        self.font_family = settings.get("font_family", "Consolas") if settings else ("Consolas" if sys.platform == "win32" else "Courier")
        self.font_size = int(settings.get("font_size", 13)) if settings else 13
        self.tab_size = int(settings.get("tab_size", 4)) if settings else 4
        self.word_wrap = bool(settings.get("word_wrap", False)) if settings else False

        self.code_font = tkfont.Font(family=self.font_family, size=self.font_size)
        self.italic_font = tkfont.Font(family=self.font_family, size=self.font_size, slant="italic")
        self.bold_font = tkfont.Font(family=self.font_family, size=self.font_size, weight="bold")

        editor_frame = tk.Frame(self, bg=self.theme["editor_bg"])
        editor_frame.pack(fill="both", expand=True)
        self._editor_frame = editor_frame

        self.text = tk.Text(
            editor_frame,
            wrap="word" if self.word_wrap else "none",
            bg=self.theme["editor_bg"],
            fg=self.theme["text"],
            insertbackground=self.theme["cursor"],
            selectbackground=self.theme["select_bg"],
            selectforeground=self.theme["text"],
            font=self.code_font,
            undo=True,
            maxundo=-1,
            autoseparators=True,
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=6,
        )

        self.gutter = EditorGutter(editor_frame, self, self.theme)
        self.gutter.pack(side="left", fill="y")

        self.v_scroll = ttk.Scrollbar(editor_frame, orient="vertical", command=self._on_vscroll)
        self.h_scroll = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(xscrollcommand=self.h_scroll.set, yscrollcommand=self._on_text_scroll(self.v_scroll))

        self.v_scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.h_scroll.pack(side="bottom", fill="x")

        self._setup_tags()
        self._build_context_menu()
        self._bind_events()

        if self.file_path and os.path.isfile(self.file_path):
            self.load_file(self.file_path)
        else:
            self.set_content("", mark_clean=True)

    @property
    def language_mode(self):
        if not self.file_path:
            return "IndLan"
        ext = os.path.splitext(self.file_path)[1].lower()
        return {
            ".ind": "IndLan",
            ".py": "Python",
            ".json": "JSON",
            ".csv": "CSV",
            ".txt": "Plain Text",
        }.get(ext, "Plain Text")

    def _setup_tags(self):
        t = self.theme
        self.text.tag_configure("current_line", background=t["current_line"])
        self.text.tag_configure("debug_line", background=t["debug_line"])
        self.text.tag_configure("error_line", background=t["error_line"])
        self.text.tag_configure("keyword_hi", foreground=t["syn_kw_hi"], font=self.bold_font)
        self.text.tag_configure("keyword_en", foreground=t["syn_kw_en"], font=self.bold_font)
        self.text.tag_configure("method_alias", foreground=t["syn_alias"])
        self.text.tag_configure("builtin", foreground=t["syn_builtin"])
        self.text.tag_configure("function_name", foreground=t["syn_function"])
        self.text.tag_configure("class_name", foreground=t["syn_class"], font=self.bold_font)
        self.text.tag_configure("module_name", foreground=t["syn_module"])
        self.text.tag_configure("operator", foreground=t["syn_operator"])
        self.text.tag_configure("number", foreground=t["syn_number"])
        self.text.tag_configure("string", foreground=t["syn_string"])
        self.text.tag_configure("comment", foreground=t["syn_comment"], font=self.italic_font)

        # Ensure highlight layers sit above current_line and selection sits on top
        self.text.tag_lower("current_line")
        self.text.tag_raise("debug_line", "current_line")
        self.text.tag_raise("error_line", "current_line")
        for syn in ("operator", "number", "function_name", "class_name", "module_name",
                    "method_alias", "builtin", "keyword_en", "keyword_hi", "string", "comment"):
            self.text.tag_raise(syn)
        self.text.tag_raise("sel")

    def _build_context_menu(self):
        t = self.theme
        self.context_menu = tk.Menu(
            self, tearoff=0, bg=t["sidebar_bg"], fg=t["text"],
            activebackground=t["accent"], activeforeground="#FFFFFF"
        )
        self.context_menu.add_command(label="Cut", command=lambda: self.text.event_generate("<<Cut>>"))
        self.context_menu.add_command(label="Copy", command=lambda: self.text.event_generate("<<Copy>>"))
        self.context_menu.add_command(label="Paste", command=lambda: self.text.event_generate("<<Paste>>"))
        self.context_menu.add_command(label="Select All", command=self.select_all)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="Toggle Breakpoint (F9)", command=self.toggle_breakpoint_at_cursor)
        self.context_menu.add_command(label="Toggle Fold at Line", command=self.toggle_fold_at_cursor)
        self.context_menu.add_command(label="Format Document", command=self.format_document)
        if self.on_run_request:
            self.context_menu.add_separator()
            self.context_menu.add_command(label="Run File (F5)", command=self.on_run_request)

    def _bind_events(self):
        self.text.bind("<KeyPress>", self._on_key_press)
        self.text.bind("<KeyRelease>", self._on_key_release)
        self.text.bind("<Return>", self._on_return)
        self.text.bind("<BackSpace>", self._on_backspace)
        self.text.bind("<Tab>", self._on_tab)
        self.text.bind("<Shift-Tab>", self._on_shift_tab)
        self.text.bind("<MouseWheel>", lambda e: self.after(5, self._on_scroll_redraw))
        self.text.bind("<Button-1>", lambda e: self.after(5, self._on_cursor_activity))
        self.text.bind("<Button-3>", self._show_context_menu)
        self.text.bind("<Configure>", lambda e: self.gutter.redraw())
        self.text.bind("<<Modified>>", self._on_modified_event)

    def _show_context_menu(self, event):
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()

    def _on_vscroll(self, *args):
        self.text.yview(*args)
        self._on_scroll_redraw()

    def _on_text_scroll(self, scrollbar):
        def handler(*args):
            scrollbar.set(*args)
            self._on_scroll_redraw()
        return handler

    def _on_scroll_redraw(self):
        self.gutter.redraw()
        if self._is_large_file():
            self.schedule_highlight(delay_ms=60)

    def _on_modified_event(self, event=None):
        if self._loading:
            self.text.edit_modified(False)
            return
        modified = bool(self.text.edit_modified())
        if modified != self.is_modified:
            self.is_modified = modified
            if self.on_modified_change:
                self.on_modified_change(self)

    def mark_saved(self):
        self._loading = True
        self.is_modified = False
        self.text.edit_modified(False)
        self._loading = False
        if self.on_modified_change:
            self.on_modified_change(self)

    def _on_tab(self, event):
        try:
            sel_start = self.text.index("sel.first")
            sel_end = self.text.index("sel.last")
            start_line = int(sel_start.split(".")[0])
            end_line = int(sel_end.split(".")[0])
            if end_line > start_line:
                spaces = " " * self.tab_size
                for ln in range(start_line, end_line + 1):
                    self.text.insert(f"{ln}.0", spaces)
                return "break"
        except tk.TclError:
            pass
        self.text.insert("insert", " " * self.tab_size)
        return "break"

    def _on_shift_tab(self, event):
        cur_line = int(self.text.index("insert").split(".")[0])
        line_text = self.text.get(f"{cur_line}.0", f"{cur_line}.end")
        remove_count = 0
        for ch in line_text[:self.tab_size]:
            if ch == " ":
                remove_count += 1
            else:
                break
        if remove_count > 0:
            self.text.delete(f"{cur_line}.0", f"{cur_line}.{remove_count}")
        return "break"

    def _on_return(self, event):
        line_idx = self.text.index("insert linestart")
        cursor_idx = self.text.index("insert")
        line_before = self.text.get(line_idx, cursor_idx)
        after_cursor = self.text.get(cursor_idx, "insert lineend")
        indent_match = re.match(r"^(\s*)", line_before)
        base_indent = indent_match.group(1) if indent_match else ""
        stripped_before = line_before.rstrip()
        extra = " " * self.tab_size if stripped_before.endswith(("{", ":")) else ""

        if stripped_before.endswith("{") and after_cursor.lstrip().startswith("}"):
            self.text.insert("insert", "\n" + base_indent + extra + "\n" + base_indent)
            new_line = int(cursor_idx.split(".")[0]) + 1
            self.text.mark_set("insert", f"{new_line}.{len(base_indent + extra)}")
        else:
            self.text.insert("insert", "\n" + base_indent + extra)

        self.text.see("insert")
        self.after(10, self._on_cursor_activity)
        return "break"

    def _on_backspace(self, event):
        try:
            if self.text.tag_ranges("sel"):
                return None
        except tk.TclError:
            pass
        prev_ch = self.text.get("insert-1c", "insert")
        next_ch = self.text.get("insert", "insert+1c")
        pairs = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
        if prev_ch in pairs and pairs[prev_ch] == next_ch:
            self.text.delete("insert-1c", "insert+1c")
            return "break"
        return None

    def _on_key_press(self, event):
        ch = event.char
        if not ch:
            return None

        pairs = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
        closers = {")", "]", "}", '"', "'"}

        # Skip over closing delimiter if already right in front of cursor
        if ch in closers:
            next_ch = self.text.get("insert", "insert+1c")
            if next_ch == ch and (ch not in ('"', "'") or self.text.get("insert-1c", "insert") != "\\"):
                self.text.mark_set("insert", "insert+1c")
                return "break"

        if ch in pairs:
            try:
                if self.text.tag_ranges("sel"):
                    sel_text = self.text.get("sel.first", "sel.last")
                    self.text.delete("sel.first", "sel.last")
                    self.text.insert("insert", ch + sel_text + pairs[ch])
                    return "break"
            except tk.TclError:
                pass
            if ch in ('"', "'"):
                # Don't auto-pair quote if immediately preceded by alphanumeric (e.g., it's)
                prev_ch = self.text.get("insert-1c", "insert")
                if prev_ch.isalnum() and ch == "'":
                    return None
            self.text.insert("insert", ch + pairs[ch])
            self.text.mark_set("insert", "insert-1c")
            return "break"
        return None

    def _on_key_release(self, event=None):
        self._highlight_current_line()
        self.gutter.redraw()
        self.schedule_highlight(delay_ms=120 if self._is_large_file() else 30)
        if self.on_cursor_move:
            self.on_cursor_move(self)

    def _on_cursor_activity(self):
        self._highlight_current_line()
        self.gutter.redraw()
        if self.on_cursor_move:
            self.on_cursor_move(self)

    def _highlight_current_line(self):
        self.text.tag_remove("current_line", "1.0", "end")
        self.text.tag_add("current_line", "insert linestart", "insert lineend+1c")

    def get_cursor_position(self):
        pos = self.text.index("insert")
        line, col = pos.split(".")
        return int(line), int(col) + 1

    def select_all(self):
        self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def goto_line(self, line_num):
        total = int(self.text.index("end-1c").split(".")[0])
        line_num = max(1, min(int(line_num), total))
        # Expand if target is inside a folded block
        for start_ln, (end_ln, _) in list(self.folded_blocks.items()):
            if start_ln < line_num <= end_ln:
                self.toggle_fold(start_ln)
        self.text.mark_set("insert", f"{line_num}.0")
        self.text.see(f"{line_num}.0")
        self.text.focus_set()
        self._on_cursor_activity()

    def set_error_line(self, line_num=None):
        self.text.tag_remove("error_line", "1.0", "end")
        if line_num and line_num > 0:
            self.text.tag_add("error_line", f"{line_num}.0", f"{line_num}.0 lineend+1c")

    def set_debug_line(self, line_num=None):
        self.debug_current_line = line_num
        self.text.tag_remove("debug_line", "1.0", "end")
        if line_num and line_num > 0:
            self.text.tag_add("debug_line", f"{line_num}.0", f"{line_num}.0 lineend+1c")
            self.text.see(f"{line_num}.0")
        self.gutter.redraw()

    def toggle_breakpoint(self, line_num):
        if line_num in self.breakpoints:
            self.breakpoints.remove(line_num)
        else:
            self.breakpoints.add(line_num)
        self.gutter.redraw()
        if self.on_breakpoint_change:
            self.on_breakpoint_change(self)

    def toggle_breakpoint_at_cursor(self):
        line_num, _ = self.get_cursor_position()
        self.toggle_breakpoint(line_num)

    def foldable_lines(self):
        """Return dict mapping foldable start_line -> end_line."""
        content = self.get_content()
        key = hash(content)
        if self._fold_cache.get("hash") == key:
            return self._fold_cache["blocks"]

        blocks = {}
        lines = content.splitlines()
        if self.language_mode == "Python":
            stack = []
            for idx, line in enumerate(lines, start=1):
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                indent = len(line) - len(line.lstrip())
                while stack and indent <= stack[-1][1]:
                    s_line, _ = stack.pop()
                    if idx - 1 > s_line:
                        blocks[s_line] = idx - 1
                if re.match(r"^(def|class|async\s+def)\b.*:\s*$", stripped):
                    stack.append((idx, indent))
            while stack:
                s_line, _ = stack.pop()
                if len(lines) > s_line:
                    blocks[s_line] = len(lines)
        else:
            brace_stack = []
            for idx, line in enumerate(lines, start=1):
                stripped = line.strip()
                if stripped.startswith("//"):
                    continue
                in_str = None
                i = 0
                while i < len(line):
                    c = line[i]
                    if in_str:
                        if c == "\\" and i + 1 < len(line):
                            i += 2
                            continue
                        if c == in_str:
                            in_str = None
                    else:
                        if c in ('"', "'"):
                            in_str = c
                        elif c == "/" and i + 1 < len(line) and line[i + 1] == "/":
                            break
                        elif c == "{":
                            brace_stack.append(idx)
                        elif c == "}" and brace_stack:
                            start_ln = brace_stack.pop()
                            if idx > start_ln:
                                blocks[start_ln] = idx
                    i += 1

        self._fold_cache = {"hash": key, "blocks": blocks}
        return blocks

    def toggle_fold_at_cursor(self):
        line_num, _ = self.get_cursor_position()
        blocks = self.foldable_lines()
        if line_num in blocks:
            self.toggle_fold(line_num)

    def toggle_fold(self, start_line):
        if start_line in self.folded_blocks:
            _, tag_name = self.folded_blocks.pop(start_line)
            self.text.tag_delete(tag_name)
        else:
            blocks = self.foldable_lines()
            end_line = blocks.get(start_line)
            if end_line and end_line > start_line:
                tag_name = f"fold_{start_line}"
                self.text.tag_configure(tag_name, elide=True)
                self.text.tag_add(tag_name, f"{start_line + 1}.0", f"{end_line + 1}.0")
                self.folded_blocks[start_line] = (end_line, tag_name)
        self.gutter.redraw()

    def unfold_all(self):
        for _, (_, tag_name) in list(self.folded_blocks.items()):
            self.text.tag_delete(tag_name)
        self.folded_blocks.clear()
        self.gutter.redraw()

    def format_document(self):
        formatted = CodeFormatter.format_code(self.get_content(), self.file_path, self.tab_size)
        cursor = self.text.index("insert")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", formatted)
        try:
            self.text.mark_set("insert", cursor)
            self.text.see("insert")
        except tk.TclError:
            pass
        self.highlight_syntax()
        self.gutter.redraw()

    def _is_large_file(self):
        line_count = int(self.text.index("end-1c").split(".")[0])
        if line_count > self.LARGE_FILE_LINE_THRESHOLD:
            return True
        if line_count * 60 > self.LARGE_FILE_CHAR_THRESHOLD:
            return len(self.text.get("1.0", "end-1c")) > self.LARGE_FILE_CHAR_THRESHOLD
        return False

    def schedule_highlight(self, delay_ms=40):
        if self._highlight_after_id is not None:
            try:
                self.after_cancel(self._highlight_after_id)
            except Exception:
                pass
        self._highlight_after_id = self.after(delay_ms, self.highlight_syntax)

    def highlight_syntax(self):
        self._highlight_after_id = None
        if not self.winfo_exists():
            return

        syn_tags = (
            "keyword_hi", "keyword_en", "method_alias", "builtin",
            "function_name", "class_name", "module_name", "operator",
            "number", "string", "comment"
        )

        if self._is_large_file():
            top_idx = self.text.index("@0,0")
            bot_idx = self.text.index(f"@0,{max(self.text.winfo_height(), 400)}")
            start_ln = max(1, int(top_idx.split(".")[0]) - 100)
            end_ln = int(bot_idx.split(".")[0]) + 100
            range_start = f"{start_ln}.0"
            range_end = f"{end_ln}.end"
            content = self.text.get(range_start, range_end)
            offset_base = range_start
        else:
            range_start = "1.0"
            range_end = "end"
            content = self.text.get("1.0", "end-1c")
            offset_base = "1.0"

        for tag in syn_tags:
            self.text.tag_remove(tag, range_start, range_end)

        if not content:
            return

        if self.language_mode == "Python":
            self._highlight_python(content, offset_base)
        elif self.language_mode == "JSON":
            self._highlight_json(content, offset_base)
        elif self.language_mode == "IndLan":
            self._highlight_indlan(content, offset_base)

    def _add_matches(self, tag, pattern, content, base_idx, flags=0):
        for m in re.finditer(pattern, content, flags):
            self.text.tag_add(tag, f"{base_idx} + {m.start()} chars", f"{base_idx} + {m.end()} chars")

    def _add_group_matches(self, tag, pattern, group, content, base_idx, flags=0):
        for m in re.finditer(pattern, content, flags):
            if m.group(group):
                self.text.tag_add(tag, f"{base_idx} + {m.start(group)} chars", f"{base_idx} + {m.end(group)} chars")

    def _highlight_indlan(self, content, base_idx):
        # Operators & numbers
        self._add_matches("operator", r"\*\*=?|==|!=|<=|>=|\+=|-=|\*=|/=|->|[+\-*/%=<>]", content, base_idx)
        self._add_matches("number", r"\b\d+(?:\.\d+)?\b", content, base_idx)

        # Function calls and declarations, class declarations, imported modules
        self._add_group_matches("function_name", r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?=\()", 1, content, base_idx)
        self._add_group_matches("function_name", r"\b(?:kaam|fun)\s+([A-Za-z_][A-Za-z0-9_]*)", 1, content, base_idx)
        self._add_group_matches("class_name", r"\b(?:varg|class)\s+([A-Za-z_][A-Za-z0-9_]*)", 1, content, base_idx)
        self._add_group_matches("module_name", r"\b(?:aayat|import|se|from)\s+([A-Za-z_][A-Za-z0-9_.]*)", 1, content, base_idx)
        self._add_group_matches("module_name", r"\b(?:ke_roop_mein|as)\s+([A-Za-z_][A-Za-z0-9_]*)", 1, content, base_idx)

        # Method aliases & builtins
        alias_pat = r"\b(?:" + "|".join(re.escape(k) for k in HINDI_METHOD_ALIASES.keys()) + r")\b"
        self._add_matches("method_alias", alias_pat, content, base_idx)

        bi_pat = r"\b(?:" + "|".join(re.escape(k) for k in INDLAN_BUILTINS) + r")\b"
        self._add_matches("builtin", bi_pat, content, base_idx)

        # English & Hindi keywords (IndLan keywords get distinct highlight)
        en_pat = r"\b(?:" + "|".join(re.escape(k) for k in KEYWORDS) + r")\b"
        self._add_matches("keyword_en", en_pat, content, base_idx)

        hi_keys = sorted(set(HINDI_ALIASES.keys()) | {"warna", "chhap"})
        hi_pat = r"\b(?:" + "|".join(re.escape(k) for k in hi_keys) + r")\b"
        self._add_matches("keyword_hi", hi_pat, content, base_idx)

        # Strings & Comments last so they override keywords inside quotes/comments
        self._add_matches("string", r'[fF]?(?:"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\')', content, base_idx)
        self._add_matches("comment", r"//.*$", content, base_idx, re.MULTILINE)
        self._add_matches("comment", r"/\*[\s\S]*?\*/", content, base_idx)

    def _highlight_python(self, content, base_idx):
        self._add_matches("operator", r"\*\*=?|//=?|==|!=|<=|>=|\+=|-=|\*=|/=|->|[+\-*/%=<>@&|^~]", content, base_idx)
        self._add_matches("number", r"\b\d+(?:\.\d+)?\b", content, base_idx)
        self._add_group_matches("function_name", r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?=\()", 1, content, base_idx)
        self._add_group_matches("function_name", r"\bdef\s+([A-Za-z_][A-Za-z0-9_]*)", 1, content, base_idx)
        self._add_group_matches("class_name", r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", 1, content, base_idx)
        self._add_group_matches("module_name", r"\b(?:import|from)\s+([A-Za-z_][A-Za-z0-9_.]*)", 1, content, base_idx)
        self._add_group_matches("module_name", r"\bas\s+([A-Za-z_][A-Za-z0-9_]*)", 1, content, base_idx)

        bi_pat = r"\b(?:" + "|".join(re.escape(k) for k in PYTHON_BUILTINS) + r")\b"
        self._add_matches("builtin", bi_pat, content, base_idx)

        py_kw_pat = r"\b(?:" + "|".join(re.escape(k) for k in keyword.kwlist) + r")\b"
        self._add_matches("keyword_en", py_kw_pat, content, base_idx)

        self._add_matches("string", r'(?:[fFrRbBuU]{0,2})(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\')', content, base_idx)
        self._add_matches("comment", r"#.*$", content, base_idx, re.MULTILINE)

    def _highlight_json(self, content, base_idx):
        self._add_matches("number", r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b", content, base_idx)
        self._add_matches("keyword_en", r"\b(?:true|false|null)\b", content, base_idx)
        self._add_matches("string", r'"[^"\\]*(?:\\.[^"\\]*)*"', content, base_idx)
        self._add_group_matches("module_name", r'("[^"\\]*(?:\\.[^"\\]*)*")\s*:', 1, content, base_idx)

    def apply_theme(self, theme):
        self.theme = theme
        self._editor_frame.configure(bg=theme["editor_bg"])
        self.text.configure(
            bg=theme["editor_bg"],
            fg=theme["text"],
            insertbackground=theme["cursor"],
            selectbackground=theme["select_bg"],
            selectforeground=theme["text"],
        )
        self.gutter.apply_theme(theme)
        self._setup_tags()
        self.context_menu.configure(
            bg=theme["sidebar_bg"], fg=theme["text"],
            activebackground=theme["accent"], activeforeground="#FFFFFF"
        )
        self.highlight_syntax()
        self._highlight_current_line()

    def set_font(self, family=None, size=None):
        if family:
            self.font_family = family
        if size:
            self.font_size = max(8, min(36, int(size)))
        self.code_font.configure(family=self.font_family, size=self.font_size)
        self.italic_font.configure(family=self.font_family, size=self.font_size)
        self.bold_font.configure(family=self.font_family, size=self.font_size)
        self.gutter.redraw()

    def set_word_wrap(self, enabled):
        self.word_wrap = bool(enabled)
        self.text.configure(wrap="word" if self.word_wrap else "none")

    def set_tab_size(self, size):
        self.tab_size = max(2, min(8, int(size)))

    def get_content(self):
        return self.text.get("1.0", "end-1c")

    def set_content(self, content, mark_clean=False):
        self._loading = True
        self.unfold_all()
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.edit_reset()
        if mark_clean:
            self.is_modified = False
            self.text.edit_modified(False)
        else:
            self.is_modified = True
            self.text.edit_modified(True)
        self._loading = False
        self.highlight_syntax()
        self._highlight_current_line()
        self.gutter.redraw()
        if self.on_modified_change:
            self.on_modified_change(self)

    def load_file(self, file_path):
        self.file_path = os.path.normpath(os.path.abspath(file_path))
        with open(self.file_path, "r", encoding="utf-8", errors="replace") as f:
            self.set_content(f.read(), mark_clean=True)
