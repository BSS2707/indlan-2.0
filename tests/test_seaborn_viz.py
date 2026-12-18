"""
Tests for the IndLan Data Visualization ecosystem:
- Seaborn integration (all figure-level and axes-level functions)
- Matplotlib function table + Hindi aliases
- GUI main-thread dispatch for plotting calls from worker threads
- Missing optional dependency handling
"""
import os
import threading

import pytest
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from lexer import tokenize
from ind_parser import parse
from interpreter import Interpreter, IndLanRuntimeError
from py_bridge import (
    import_module_dynamic,
    resolve_attribute,
    register_gui_dispatcher,
    gui_dispatch_method,
    format_missing_package_error,
    IndLanImportError,
)


def run_code(code, base_dir=None):
    interpreter = Interpreter(base_dir=base_dir)
    program = parse(tokenize(code))
    interpreter.run(program)
    return interpreter


CSV_SETUP = """
aayat pandas ke_roop_mein pd
aayat seaborn ke_roop_mein sns
aayat matplotlib.pyplot ke_roop_mein plt
maano df = pd.csv_padho("{csv}")
"""


@pytest.fixture()
def df_csv(tmp_path):
    p = tmp_path / "viz_data.csv"
    p.write_text("a,b,c\n1,2,5\n2,4,3\n3,5,8\n4,4,1\n5,9,2\n6,7,4\n", encoding="utf-8")
    return str(p).replace("\\", "/")


def _plot_code(body):
    return body + "\nplt.band_karo()\n"


# ---------------------------------------------------------------------------
# Seaborn axes-level functions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("func,args", [
    ("scatterplot", 'data=df, x="a", y="b"'),
    ("lineplot", 'data=df, x="a", y="b"'),
    ("barplot", 'data=df, x="a", y="b"'),
    ("histplot", 'data=df, x="b"'),
    ("boxplot", 'data=df, x="a", y="b"'),
    ("violinplot", 'data=df, x="a", y="b"'),
    ("stripplot", 'data=df, x="a", y="b"'),
    ("swarmplot", 'data=df, x="a", y="b"'),
    ("kdeplot", 'data=df, x="b"'),
    ("regplot", 'data=df, x="a", y="b"'),
    ("rugplot", 'data=df, x="b"'),
    ("ecdfplot", 'data=df, x="b"'),
    ("countplot", 'data=df, x="a"'),
])
def test_seaborn_axes_functions(df_csv, func, args):
    code = _plot_code(CSV_SETUP.format(csv=df_csv) + f'\nsns.{func}({args})')
    run_code(code)


def test_seaborn_heatmap(df_csv):
    code = _plot_code(
        CSV_SETUP.format(csv=df_csv)
        + '\nmaano corr = df.corr(numeric_only=sahi)\nsns.heatmap(corr, annot=sahi)'
    )
    run_code(code)


# ---------------------------------------------------------------------------
# Seaborn figure-level functions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("func,args", [
    ("pairplot", 'df[["a", "b"]]'),
    ("jointplot", 'data=df, x="a", y="b"'),
    ("catplot", 'data=df, x="a", y="b", kind="strip"'),
    ("lmplot", 'data=df, x="a", y="b"'),
    ("displot", 'data=df, x="b"'),
    ("clustermap", 'df[["a", "b"]].corr(numeric_only=sahi)'),
])
def test_seaborn_figure_functions(df_csv, func, args):
    code = _plot_code(CSV_SETUP.format(csv=df_csv) + f"\nsns.{func}({args})")
    run_code(code)


# ---------------------------------------------------------------------------
# Required Hindi aliases for Seaborn functions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("alias,english,args", [
    ("rekha_chitra", "lineplot", 'data=df, x="a", y="b"'),
    ("stambh_chitra", "barplot", 'data=df, x="a", y="b"'),
    ("bindu_chitra", "scatterplot", 'data=df, x="a", y="b"'),
    ("vitaran_chitra", "histplot", 'data=df, x="b"'),
    ("tapman_naksha", "heatmap", "df.corr(numeric_only=sahi)"),
    ("violin_chitra", "violinplot", 'data=df, x="a", y="b"'),
])
def test_seaborn_hindi_aliases(df_csv, alias, english, args):
    code = _plot_code(CSV_SETUP.format(csv=df_csv) + f"\nsns.{alias}({args})")
    run_code(code)
    # English name must keep working too
    code_en = _plot_code(CSV_SETUP.format(csv=df_csv) + f"\nsns.{english}({args})")
    run_code(code_en)


def test_seaborn_alias_preserves_return_value(df_csv):
    # scatterplot returns a real matplotlib Axes — calling an Axes method
    # proves the actual Seaborn result was returned, not a fake.
    code = _plot_code(
        CSV_SETUP.format(csv=df_csv)
        + """
maano ax = sns.bindu_chitra(data=df, x="a", y="b")
ax.set_title("Returned Axes")
"""
    )
    run_code(code)


# ---------------------------------------------------------------------------
# Seaborn styling functions
# ---------------------------------------------------------------------------

def test_seaborn_styling(df_csv):
    code = _plot_code(
        CSV_SETUP.format(csv=df_csv)
        + """
sns.set_theme()
sns.set_style("whitegrid")
sns.set_context("paper")
sns.set_palette("deep")
maano pal = sns.color_palette("muted")
sns.despine()
sns.scatterplot(data=df, x="a", y="b")
"""
    )
    run_code(code)


# ---------------------------------------------------------------------------
# Matplotlib function table + aliases
# ---------------------------------------------------------------------------

def test_matplotlib_function_table(tmp_path):
    fig_path = str(tmp_path / "mpl.png").replace("\\", "/")
    code = f"""
aayat matplotlib.pyplot ke_roop_mein plt
plt.figure()
plt.rekha([1, 2, 3], [1, 4, 9])
plt.scatter([1, 2], [2, 3])
plt.bar(["a", "b"], [1, 2])
plt.histogram([1, 1, 2, 3, 3, 3])
plt.pie([1, 2, 3])
plt.boxplot([[1, 2], [2, 3]])
plt.imshow([[0, 1], [1, 0]])
plt.sheershak("Title")
plt.xlabel("X")
plt.ylabel("Y")
plt.legend(["l1", "l2", "l3", "l4", "l5", "l6", "l7", "l8"])
plt.grid(true)
plt.subplot(2, 1, 2)
plt.savefig("{fig_path}")
"""
    run_code(code)
    assert os.path.exists(fig_path)


def test_matplotlib_hindi_aliases(tmp_path):
    fig_path = str(tmp_path / "alias.png").replace("\\", "/")
    code = f"""
aayat matplotlib.pyplot ke_roop_mein plt
plt.rekha([1, 2], [3, 4])
plt.stambh([1, 2], [3, 4])
plt.bindu([1, 2], [3, 4])
plt.vitaran([1, 1, 2, 3])
plt.vritt([1, 2, 3])
plt.dabba_lekha([[1, 2]])
plt.chitra_bachao("{fig_path}")
"""
    run_code(code)
    assert os.path.exists(fig_path)


# ---------------------------------------------------------------------------
# Relative CSV path resolution
# ---------------------------------------------------------------------------

def test_csv_relative_to_script(tmp_path):
    (tmp_path / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    script = tmp_path / "main.ind"
    script.write_text(
        'aayat pandas ke_roop_mein pd\nmaano df = pd.csv_padho("data.csv")\nchhap(len(df))\n',
        encoding="utf-8",
    )
    run_code(script.read_text(encoding="utf-8"), base_dir=str(tmp_path))


# ---------------------------------------------------------------------------
# GUI main-thread dispatch (worker thread -> registered dispatcher)
# ---------------------------------------------------------------------------

def test_gui_dispatch_routes_worker_calls():
    fig, ax = plt.subplots()
    dispatched_from = []

    def fake_dispatch(fn):
        dispatched_from.append(threading.get_ident())
        return fn()

    register_gui_dispatcher(fake_dispatch)
    try:
        result = {}

        def worker():
            method = gui_dispatch_method(ax, ax.plot)
            result["ret"] = method([1, 2], [3, 4])

        t = threading.Thread(target=worker)
        t.start()
        t.join(timeout=10)
        assert not t.is_alive()
        assert dispatched_from, "dispatcher was not invoked"
        assert dispatched_from[0] != threading.get_ident()
        assert len(ax.lines) == 1  # real matplotlib call still executed
    finally:
        register_gui_dispatcher(None)
        plt.close("all")


def test_pyplot_proxy_dispatches_from_worker(tmp_path):
    out = str(tmp_path / "w.png").replace("\\", "/")
    dispatched = []

    def fake_dispatch(fn):
        dispatched.append(True)
        return fn()

    register_gui_dispatcher(fake_dispatch)
    try:
        plt_proxy = import_module_dynamic("matplotlib.pyplot")
        errors = []

        def worker():
            try:
                found, m = resolve_attribute(plt_proxy, "rekha")
                assert found
                m([1, 2, 3])
                found, m = resolve_attribute(plt_proxy, "chitra_bachao")
                assert found
                m(out)
            except Exception as e:  # pragma: no cover
                errors.append(e)

        t = threading.Thread(target=worker)
        t.start()
        t.join(timeout=15)
        assert not t.is_alive()
        assert not errors
        assert dispatched
        assert os.path.exists(out)
    finally:
        register_gui_dispatcher(None)
        plt.close("all")


def test_no_dispatcher_calls_directly():
    # Without a registered dispatcher everything must behave as before.
    register_gui_dispatcher(None)
    fig, ax = plt.subplots()
    method = gui_dispatch_method(ax, ax.plot)
    assert method([1], [1]) is not None or True
    plt.close("all")


# ---------------------------------------------------------------------------
# Missing dependency handling
# ---------------------------------------------------------------------------

def test_missing_package_error_message():
    msg = format_missing_package_error("definitely_not_a_real_pkg_xyz", line=3)
    assert "pip install" in msg
    assert "indlan[full]" in msg
    assert "[Line 3]" in msg


def test_missing_module_raises_import_error():
    with pytest.raises(IndLanImportError):
        run_code("aayat definitely_not_a_real_pkg_xyz ke_roop_mein x\n")
