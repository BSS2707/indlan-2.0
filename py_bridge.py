"""
IndLan Python Bridge
Provides generic dynamic Python module importing, Hindi-English alias resolution,
transparent object wrappers, standard library expansions, and missing package detection.
"""

import sys
import os
import functools
import threading
import time as _py_time
import datetime as _py_datetime
import string as _py_string
import hashlib as _py_hashlib
import importlib
import types


class IndLanImportError(Exception):
    """Raised when an imported package or symbol cannot be resolved."""
    def __init__(self, message, line=None):
        loc = f"[Line {line}] " if line is not None else ""
        super().__init__(f"{loc}{message}")
        self.line = line


# Map common packages to their recommended extras and category
PACKAGE_EXTRAS_MAP = {
    "pandas": ("Data Science", "indlan[data]"),
    "numpy": ("Data Science", "indlan[data]"),
    "matplotlib": ("Data Science", "indlan[data]"),
    "seaborn": ("Data Science", "indlan[data]"),
    "openpyxl": ("Data Science", "indlan[data]"),
    "xlsxwriter": ("Data Science", "indlan[data]"),
    "joblib": ("Data Science", "indlan[data]"),
    "scipy": ("Machine Learning", "indlan[ml]"),
    "sklearn": ("Machine Learning", "indlan[ml]"),
    "scikit-learn": ("Machine Learning", "indlan[ml]"),
    "statsmodels": ("Machine Learning", "indlan[ml]"),
    "tensorflow": ("AI", "indlan[ai]"),
    "keras": ("AI", "indlan[ai]"),
    "torch": ("AI", "indlan[ai]"),
    "torchvision": ("AI", "indlan[ai]"),
    "pillow": ("AI", "indlan[ai]"),
    "PIL": ("AI", "indlan[ai]"),
    "plotly": ("Visualization", "indlan[full]"),
    "cv2": ("Computer Vision", "indlan[full]"),
    "opencv-python": ("Computer Vision", "indlan[full]"),
    "nltk": ("NLP", "indlan[full]"),
    "spacy": ("NLP", "indlan[full]"),
    "transformers": ("AI", "indlan[full]"),
}

# Module name aliases (e.g. ganit -> math)
MODULE_ALIASES = {
    "ganit": "math",
    "samay": "time",
    "tarikh": "datetime",
    "sankhyiki": "statistics",
    "panchang": "calendar",
}

# Module-specific alias dictionaries (checked before global HINDI_METHOD_ALIASES to avoid collisions)
MODULE_SPECIFIC_ALIASES = {
    "random": {
        "ank": "random",
        "purnank": "randint",
        "kram_ank": "randrange",
        "chuno": "choice",
        "kai_chuno": "choices",
        "milao": "shuffle",
        "namuna": "sample",
        "dashamlav": "uniform",
        "beej": "seed",
    },
    "numpy.random": {
        "ank": "random",
        "purnank": "randint",
        "chuno": "choice",
        "milao": "shuffle",
        "beej": "seed",
        "dashamlav": "uniform",
    },
    "math": {
        "vargmool": "sqrt",
        "ghat": "pow",
        "factorial": "factorial",
        "upar": "ceil",
        "upar_purnank": "ceil",
        "neeche": "floor",
        "neeche_purnank": "floor",
        "nirapeksh": "fabs",
        "gcd": "gcd",
        "sin": "sin",
        "cos": "cos",
        "tan": "tan",
        "jya": "sin",
        "kojya": "cos",
        "sparshrekha": "tan",
        "log": "log",
        "exp": "exp",
        "ghatank": "exp",
        "degrees": "degrees",
        "radians": "radians",
        "pai": "pi",
        "aadhar": "e",
    },
    "os": {
        "vartaman_folder": "getcwd",
        "suchi": "listdir",
        "folder_banao": "mkdir",
        "folders_banao": "makedirs",
        "mitao": "remove",
        "naam_badlo": "rename",
        "maujood_hai": "exists",
        "file_hai": "isfile",
        "folder_hai": "isdir",
        "size": "getsize",
        "paryavaran": "getenv",
        "badlav_samay": "getmtime",
        "file_naam": "basename",
        "folder_path": "dirname",
        "path_jodo": "join",
    },
    "os.path": {
        "maujood_hai": "exists",
        "file_hai": "isfile",
        "folder_hai": "isdir",
        "size": "getsize",
        "badlav_samay": "getmtime",
        "file_naam": "basename",
        "folder_path": "dirname",
        "path_jodo": "join",
    },
    "time": {
        "samay": "time",
        "rukna": "sleep",
        "abhi": "now",
        "aaj": "today",
        "tarikh": "date",
        "varsh": "year",
        "mahina": "month",
        "din": "day",
        "ghanta": "hour",
        "samay_chinh": "timestamp",
        "samay_format": "strftime",
        "samay_padho": "strptime",
        "saptah_din": "weekday",
    },
    "datetime": {
        "samay": "time",
        "rukna": "sleep",
        "abhi": "now",
        "aaj": "today",
        "tarikh": "date",
        "varsh": "year",
        "mahina": "month",
        "din": "day",
        "ghanta": "hour",
        "samay_chinh": "timestamp",
        "samay_format": "strftime",
        "samay_padho": "strptime",
        "saptah_din": "weekday",
    },
    "statistics": {
        "ausat": "mean",
        "madhya": "mean",
        "madhyika": "median",
        "bahulak": "mode",
        "prasar": "variance",
        "manak_vichalan": "stdev",
    },
    "calendar": {
        "mahina": "month",
        "varsh_patra": "calendar",
        "adhivarsh": "isleap",
        "saptah_din": "weekday",
    },
    "pandas": {
        "csv_padho": "read_csv",
        "excel_padho": "read_excel",
        "json_padho": "read_json",
        "html_padho": "read_html",
        "dataframe": "DataFrame",
        "shrankhla": "Series",
        "milao": "merge",
    },
    "numpy": {
        "sarni": "array",
        "kram": "arange",
        "shunya": "zeros",
        "ek": "ones",
        "samantar_kram": "linspace",
        "aakar_badlo": "reshape",
        "madhya": "mean",
        "ausat": "mean",
        "madhyika": "median",
        "yog": "sum",
        "adhiktam": "max",
        "nyuntam": "min",
        "nyunatam": "min",
        "manak_vichalan": "std",
        "vargmool": "sqrt",
    },
}

# Comprehensive Hindi to English method, function, and property aliases
HINDI_METHOD_ALIASES = {
    # Universal Machine Learning & Data Processing
    "sikhao": "fit",
    "bhavishyavani": "predict",
    "badlo": "transform",
    "sikhao_aur_badlo": "fit_transform",
    "sikhao_aur_bhavishyavani": "fit_predict",
    "sankalit_karo": "compile",
    "mulyankan_karo": "evaluate",
    "prashikshan_karo": "train",
    "parikshan_karo": "test",
    "bachao": "save",
    "bharit_karo": "load",
    "padho": "read",
    "likho": "write",
    "jodo": "append",
    "hatao": "drop",
    "chhano": "filter",
    "kramit_karo": "sort",
    "samuha_banao": "groupby",
    "milao": "merge",
    "aakar_badlo": "reshape",

    # Pandas module & DataFrame / Series methods & properties
    "csv_padho": "read_csv",
    "csv_likho": "to_csv",
    "excel_padho": "read_excel",
    "excel_likho": "to_excel",
    "json_padho": "read_json",
    "json_likho": "to_json",
    "html_padho": "read_html",
    "dataframe": "DataFrame",
    "shrankhla": "Series",
    "shuru": "head",
    "shuru_ke": "head",
    "aakhir": "tail",
    "ant_ke": "tail",
    "vivaran": "describe",
    "jaankari": "info",
    "naam_badlo": "rename",
    "kram_mein_lagao": "sort_values",
    "maan_kramit_karo": "sort_values",
    "khali_bharo": "fillna",
    "khali_jancho": "isnull",
    "ginti": "count",

    # NumPy
    "sarni": "array",
    "shunya": "zeros",
    "ek": "ones",
    "kram": "arange",
    "samantar_kram": "linspace",
    "madhya": "mean",
    "ausat": "mean",
    "madhyika": "median",
    "yog": "sum",
    "nyuntam": "min",
    "nyunatam": "min",
    "adhiktam": "max",
    "manak_vichalan": "std",

    # Matplotlib (plt)
    "histogram": "hist",
    "rekha": "plot",
    "bindu": "scatter",
    "stambh": "bar",
    "kshaitij_stambh": "barh",
    "vitaran": "hist",
    "vritt": "pie",
    "dabba_lekha": "boxplot",
    "sheershak": "title",
    "x_namankit": "xlabel",
    "y_namankit": "ylabel",
    "sanket": "legend",
    "jaal": "grid",
    "likhai": "text",
    "tippani": "annotate",
    "chitra": "figure",
    "upchitra": "subplot",
    "upchitra_banao": "subplots",
    "x_seema": "xlim",
    "y_seema": "ylim",
    "dikhao": "show",
    "chitra_bachao": "savefig",
    "band_karo": "close",
    "chitra_saaf": "clf",
    "aksh_saaf": "cla",

    # Seaborn (sns)
    "rekha_chitra": "lineplot",
    "stambh_chitra": "barplot",
    "bindu_chitra": "scatterplot",
    "vitaran_chitra": "histplot",
    "tapman_naksha": "heatmap",
    "violin_chitra": "violinplot",

    # Math (math / ganit)
    "vargmool": "sqrt",
    "ghat": "pow",
    "nirapeksh": "fabs",
    "neeche": "floor",
    "neeche_purnank": "floor",
    "upar": "ceil",
    "upar_purnank": "ceil",
    "factorial": "factorial",
    "jya": "sin",
    "kojya": "cos",
    "sparshrekha": "tan",
    "ghatank": "exp",
    "pai": "pi",
    "aadhar": "e",

    # Date / Time instance helpers
    "varsh": "year",
    "mahina": "month",
    "din": "day",
    "ghanta": "hour",
    "tarikh": "date",
    "samay_chinh": "timestamp",
    "samay_format": "strftime",
    "saptah_din": "weekday",

    # Scikit-learn metrics
    "satikta_ank": "accuracy_score",
    "madhya_varg_truti": "mean_squared_error",
    "vargikaran_vivaran": "classification_report",
    "bhram_matrix": "confusion_matrix",
    "precision_ank": "precision_score",
    "recall_ank": "recall_score",
    "f1_ank": "f1_score",
    "r2_ank": "r2_score",

    # PyTorch
    "mulyankan_sthiti": "eval",
    "pichhe_ganana": "backward",
    "kadam": "step",
    "grad_shunya": "zero_grad",

    # Pillow (PIL) & OpenCV (cv2)
    "chhavi_kholo": "open",
    "chhavi_padho": "imread",
    "chhavi_likho": "imwrite",
    "rang_badlo": "cvtColor",
}

# Fallback method resolution candidate chains
METHOD_FALLBACK_CANDIDATES = {
    "bachao": ["save", "dump", "to_csv", "savefig"],
    "bharit_karo": ["load", "load_model", "loads"],
    "padho": ["read", "read_csv", "load"],
    "likho": ["write", "to_csv", "dump"],
    "jodo": ["append", "join", "add"],
    "hatao": ["drop", "remove", "pop"],
    "kramit_karo": ["sort", "sort_values"],
    "nirapeksh": ["fabs", "abs"],
}


class IndLanModuleProxy:
    """
    Lightweight proxy around a real Python standard library module so that
    all real Python attributes remain intact while IndLan-specific helpers
    (e.g. time/date conveniences, os.path shortcuts, string helpers, hashlib
    string auto-encoding) work naturally.
    """
    def __init__(self, module, extras=None, module_name=None):
        self._module = module
        self._extras = extras or {}
        self.__name__ = module_name or getattr(module, "__name__", "")

    def __getattr__(self, name):
        if name in self._extras:
            return self._extras[name]
        return getattr(self._module, name)

    def __dir__(self):
        return sorted(set(dir(self._module)) | set(self._extras.keys()))

    def __repr__(self):
        return repr(self._module)


def _build_time_extras():
    def _resolve_dt(dt=None):
        if dt is None:
            return _py_datetime.datetime.now()
        return dt

    def ind_now():
        return _py_datetime.datetime.now()

    def ind_today():
        return _py_datetime.date.today()

    def ind_date(*args):
        if len(args) == 1 and hasattr(args[0], "date"):
            return args[0].date()
        return _py_datetime.date(*args)

    def ind_year(dt=None):
        return _resolve_dt(dt).year

    def ind_month(dt=None):
        return _resolve_dt(dt).month

    def ind_day(dt=None):
        return _resolve_dt(dt).day

    def ind_hour(dt=None):
        return _resolve_dt(dt).hour

    def ind_minute(dt=None):
        return _resolve_dt(dt).minute

    def ind_second(dt=None):
        return _resolve_dt(dt).second

    def ind_timestamp(dt=None):
        return _resolve_dt(dt).timestamp()

    def ind_strftime(fmt, t=None):
        if t is None:
            return _py_time.strftime(fmt)
        if hasattr(t, "strftime"):
            return t.strftime(fmt)
        return _py_time.strftime(fmt, t)

    def ind_strptime(date_string, fmt):
        return _py_datetime.datetime.strptime(date_string, fmt)

    def ind_weekday(dt=None):
        return _resolve_dt(dt).weekday()

    return {
        "time": _py_time.time,
        "sleep": _py_time.sleep,
        "now": ind_now,
        "today": ind_today,
        "date": ind_date,
        "year": ind_year,
        "month": ind_month,
        "day": ind_day,
        "hour": ind_hour,
        "minute": ind_minute,
        "second": ind_second,
        "timestamp": ind_timestamp,
        "strftime": ind_strftime,
        "strptime": ind_strptime,
        "weekday": ind_weekday,
    }


def _build_os_extras():
    return {
        "exists": os.path.exists,
        "isfile": os.path.isfile,
        "isdir": os.path.isdir,
        "getsize": os.path.getsize,
        "getmtime": os.path.getmtime,
        "basename": os.path.basename,
        "dirname": os.path.dirname,
        "join": os.path.join,
    }


def _build_string_extras():
    def _join(first, second=None):
        if isinstance(first, str) and second is not None:
            return first.join(str(x) for x in second)
        if isinstance(first, (list, tuple)):
            sep = " " if second is None else str(second)
            return sep.join(str(x) for x in first)
        raise TypeError("string.join() expects (sep, iterable) or (iterable, sep)")

    return {
        "upper": lambda s: str(s).upper(),
        "lower": lambda s: str(s).lower(),
        "title": lambda s: str(s).title(),
        "capitalize": lambda s: str(s).capitalize(),
        "strip": lambda s, chars=None: str(s).strip(chars),
        "replace": lambda s, old, new, *args: str(s).replace(old, new, *args),
        "split": lambda s, *args: str(s).split(*args),
        "join": _join,
        "find": lambda s, sub, *args: str(s).find(sub, *args),
        "count": lambda s, sub, *args: str(s).count(sub, *args),
        "startswith": lambda s, prefix, *args: str(s).startswith(prefix, *args),
        "endswith": lambda s, suffix, *args: str(s).endswith(suffix, *args),
    }


def _build_hashlib_extras():
    def _make_hash(fn):
        def _hash(data=b"", **kwargs):
            if isinstance(data, str):
                data = data.encode("utf-8")
            return fn(data, **kwargs)
        return _hash

    return {
        "md5": _make_hash(_py_hashlib.md5),
        "sha1": _make_hash(_py_hashlib.sha1),
        "sha256": _make_hash(_py_hashlib.sha256),
        "sha512": _make_hash(_py_hashlib.sha512),
    }


# ---------------------------------------------------------------------------
# GUI-thread dispatch
#
# IndLan may execute user code on a worker thread (e.g. the IDE runs the
# interpreter in a background thread). GUI toolkits such as Tkinter/MATLAB...
# matplotlib's TkAgg backend require all GUI calls to happen on the process
# main thread. A host application (the IDE) can register a dispatcher that
# runs a callable on its GUI main thread; pyplot calls are then routed
# through it automatically.
# ---------------------------------------------------------------------------

_GUI_DISPATCHER = None


def register_gui_dispatcher(dispatcher):
    """
    Register (or clear, with None) a callable ``dispatcher(fn)`` that executes
    ``fn`` on the host GUI main thread and returns its result. Worker threads
    calling into GUI-bound modules (matplotlib.pyplot) are routed through it.
    """
    global _GUI_DISPATCHER
    _GUI_DISPATCHER = dispatcher


def _run_on_gui_thread(fn):
    """Run ``fn`` on the GUI main thread when needed, else call it directly."""
    if _GUI_DISPATCHER is not None and threading.current_thread() is not threading.main_thread():
        return _GUI_DISPATCHER(fn)
    return fn()


class _GuiDispatchModuleProxy(IndLanModuleProxy):
    """
    Proxy for GUI-bound modules (matplotlib.pyplot, seaborn, ...) that
    dispatches every callable attribute to the registered GUI main-thread
    dispatcher when invoked from a non-main thread. On the main thread (CLI,
    REPL) or when no dispatcher is registered, calls pass through directly.
    """

    def __getattr__(self, name):
        attr = super().__getattr__(name)
        if callable(attr):
            @functools.wraps(attr)
            def _gui_call(*args, **kwargs):
                return _run_on_gui_thread(lambda: attr(*args, **kwargs))
            return _gui_call
        return attr


def _is_gui_bound_module_name(name):
    return (
        name == "matplotlib"
        or name == "matplotlib.pyplot"
        or name == "seaborn"
        or (name or "").startswith("seaborn.")
        or (name or "").startswith("matplotlib.pyplot")
    )


def is_gui_bound_object(obj):
    """True if ``obj`` is a matplotlib/seaborn module or instance whose
    method calls may touch the GUI and therefore must run on the main thread."""
    try:
        if isinstance(obj, IndLanModuleProxy):
            return _is_gui_bound_module_name(obj.__name__)
        if isinstance(obj, types.ModuleType):
            return _is_gui_bound_module_name(getattr(obj, "__name__", ""))
        return type(obj).__module__.startswith(("matplotlib", "seaborn"))
    except Exception:
        return False


def gui_dispatch_method(obj, method):
    """
    Wrap ``method`` (a bound method or callable resolved on ``obj``) so it
    executes on the GUI main thread when ``obj`` is GUI-bound and a dispatcher
    is registered. Returns ``method`` unchanged otherwise.
    """
    if _GUI_DISPATCHER is None or not callable(method) or not is_gui_bound_object(obj):
        return method

    @functools.wraps(method)
    def _gui_method(*args, **kwargs):
        return _run_on_gui_thread(lambda: method(*args, **kwargs))

    return _gui_method


def _get_pyplot_proxy():
    """Return a cached GUI-safe proxy for matplotlib.pyplot."""
    return _wrap_module(importlib.import_module("matplotlib.pyplot"), "matplotlib.pyplot")


def _is_seaborn_module(actual_path):
    return actual_path == "seaborn" or actual_path.startswith("seaborn.")


_WRAPPED_MODULES = {}


def _wrap_module(mod, actual_path):
    if actual_path in _WRAPPED_MODULES:
        return _WRAPPED_MODULES[actual_path]
    if actual_path == "time":
        wrapped = IndLanModuleProxy(mod, _build_time_extras(), "time")
    elif actual_path == "datetime":
        extras = _build_time_extras()
        # Preserve datetime.datetime and datetime.date classes if accessed directly
        extras["datetime"] = _py_datetime.datetime
        extras["date"] = _py_datetime.date
        wrapped = IndLanModuleProxy(mod, extras, "datetime")
    elif actual_path == "os":
        wrapped = IndLanModuleProxy(mod, _build_os_extras(), "os")
    elif actual_path == "string":
        wrapped = IndLanModuleProxy(mod, _build_string_extras(), "string")
    elif actual_path == "hashlib":
        wrapped = IndLanModuleProxy(mod, _build_hashlib_extras(), "hashlib")
    elif actual_path == "matplotlib.pyplot":
        wrapped = _GuiDispatchModuleProxy(mod, module_name="matplotlib.pyplot")
    elif _is_seaborn_module(actual_path):
        wrapped = _GuiDispatchModuleProxy(mod, module_name=actual_path)
    elif actual_path == "matplotlib":
        extras = {}
        try:
            extras["pyplot"] = _get_pyplot_proxy()
        except Exception:
            pass
        wrapped = IndLanModuleProxy(mod, extras, "matplotlib")
    else:
        return mod
    _WRAPPED_MODULES[actual_path] = wrapped
    return wrapped


def format_missing_package_error(pkg_name, line=None):
    """Format a missing package error message with pip install instructions."""
    base_pkg = pkg_name.split(".")[0]
    category, extra = PACKAGE_EXTRAS_MAP.get(base_pkg, ("Full", "indlan[full]"))
    loc = f"[Line {line}] " if line is not None else ""
    return (
        f"{loc}[IndLan Import Error]\n\n"
        f"Package '{base_pkg}' is not installed.\n\n"
        f"Install it using:\n\n"
        f"pip install {base_pkg}\n\n"
        f"Or install IndLan {category} support:\n\n"
        f'pip install "{extra}"'
    )


def import_module_dynamic(module_path, line=None):
    """
    Dynamically imports a Python module or submodule.
    Translates module aliases (e.g. ganit -> math) if needed.
    """
    actual_path = MODULE_ALIASES.get(module_path, module_path)
    try:
        mod = importlib.import_module(actual_path)
        return _wrap_module(mod, actual_path)
    except ModuleNotFoundError as e:
        missing_name = getattr(e, "name", actual_path) or actual_path
        msg = format_missing_package_error(missing_name, line)
        raise IndLanImportError(msg, line) from e
    except Exception as e:
        loc = f"[Line {line}] " if line is not None else ""
        raise IndLanImportError(f"{loc}[IndLan Import Error] Failed to import '{actual_path}': {e}", line) from e


def resolve_from_import(module_path, item_name, line=None):
    """
    Resolves an imported symbol from a module (e.g. from sklearn.ensemble import RandomForestClassifier).
    Supports Hindi aliases for items (e.g. satikta_ank -> accuracy_score).
    """
    actual_path = MODULE_ALIASES.get(module_path, module_path)
    mod = import_module_dynamic(actual_path, line)

    target_names = [item_name]
    mod_aliases = MODULE_SPECIFIC_ALIASES.get(actual_path, {})
    if item_name in mod_aliases:
        target_names.append(mod_aliases[item_name])
    if item_name in HINDI_METHOD_ALIASES:
        target_names.append(HINDI_METHOD_ALIASES[item_name])
    if item_name in METHOD_FALLBACK_CANDIDATES:
        target_names.extend(METHOD_FALLBACK_CANDIDATES[item_name])

    for name in target_names:
        if hasattr(mod, name):
            return getattr(mod, name)

    # Check if it's a submodule (e.g. from tensorflow import keras)
    try:
        submod_path = f"{actual_path}.{item_name}"
        return importlib.import_module(submod_path)
    except Exception:
        pass

    loc = f"[Line {line}] " if line is not None else ""
    raise IndLanImportError(
        f"{loc}[IndLan Import Error]\nCannot import '{item_name}' from module '{module_path}'.",
        line,
    )


class PyBridgeCallable:
    """
    Wraps a Python callable (function, method, class constructor) so it can
    be called from IndLan with positional and keyword arguments.
    """
    def __init__(self, target, name=None):
        self.target = target
        self.name = name or getattr(target, "__name__", str(target))

    def __call__(self, *args, **kwargs):
        return self.target(*args, **kwargs)

    def __repr__(self):
        return f"<PyBridgeCallable {self.name}>"


def _get_module_name_for_obj(obj):
    if isinstance(obj, IndLanModuleProxy):
        return obj.__name__
    if isinstance(obj, types.ModuleType):
        mod_name = getattr(obj, "__name__", "")
        if mod_name == "ntpath" or mod_name == "posixpath":
            return "os.path"
        return mod_name
    return None


def resolve_attribute(obj, name, line=None):
    """
    Resolves an attribute on any Python object/module/instance.
    Supports module-specific aliases, Hindi aliases, English names, and built-in fallbacks.
    Returns (found: bool, value: any).
    """
    # 1. Module-specific alias resolution (highest priority after direct attr or for overloaded Hindi words)
    mod_name = _get_module_name_for_obj(obj)
    if mod_name:
        mod_aliases = MODULE_SPECIFIC_ALIASES.get(mod_name)
        if mod_aliases and name in mod_aliases:
            eng = mod_aliases[name]
            if hasattr(obj, eng):
                return True, getattr(obj, eng)

    # 2. Direct attribute match
    if hasattr(obj, name):
        return True, getattr(obj, name)

    # 3. Hindi alias check
    if name in HINDI_METHOD_ALIASES:
        english_name = HINDI_METHOD_ALIASES[name]
        if hasattr(obj, english_name):
            return True, getattr(obj, english_name)

    # 4. Fallback candidates check
    if name in METHOD_FALLBACK_CANDIDATES:
        for cand in METHOD_FALLBACK_CANDIDATES[name]:
            if hasattr(obj, cand):
                return True, getattr(obj, cand)

    # Special handling for standard string methods
    if isinstance(obj, str):
        str_map = {
            "upper": obj.upper,
            "lower": obj.lower,
            "title": obj.title,
            "capitalize": obj.capitalize,
            "strip": obj.strip,
            "lstrip": obj.lstrip,
            "rstrip": obj.rstrip,
            "replace": obj.replace,
            "split": obj.split,
            "join": obj.join,
            "find": obj.find,
            "count": obj.count,
            "startswith": obj.startswith,
            "endswith": obj.endswith,
            "encode": obj.encode,
        }
        if name in str_map:
            return True, str_map[name]

    # Special handling for dict methods
    if isinstance(obj, dict):
        dict_map = {"keys": obj.keys, "values": obj.values, "items": obj.items, "get": obj.get}
        if name in dict_map:
            return True, dict_map[name]

    # Special handling for list methods
    if isinstance(obj, list):
        if name in ("append", "jodo"):
            return True, obj.append
        if name in ("pop", "hatao"):
            return True, obj.pop

    return False, None
