"""Static checks for the Picoware-only UI code, which host tests cannot import:
no undefined names, and every attribute a screen reads from the app really exists."""
import ast, builtins, glob, os, symtable, unittest

APPS = os.path.join(os.path.dirname(__file__), "..", "apps", "spad")
FILES = sorted(glob.glob(os.path.join(APPS, "*.py")))


def text_of(path):
    with open(path) as f:
        return f.read()


def undefined_names(path):
    src = text_of(path)
    top = symtable.symtable(src, path, "exec")
    known = set(s.get_name() for s in top.get_symbols()
                if s.is_assigned() or s.is_imported() or s.is_namespace())
    bad = []

    def walk(tab):
        for s in tab.get_symbols():
            name = s.get_name()
            if not s.is_referenced() or name in known or hasattr(builtins, name):
                continue
            if tab is top or s.is_global():
                bad.append("%s: %s" % (tab.get_name(), name))
        for child in tab.get_children():
            walk(child)
    walk(top)
    return bad


def attrs(tree, var):
    """(read, written) attribute names on the variable called `var`."""
    read, written = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == var:
            (written if isinstance(n.ctx, ast.Store) else read).add(n.attr)
    return read, written


class Static(unittest.TestCase):
    def test_no_undefined_names(self):
        for f in FILES:
            self.assertEqual(undefined_names(f), [], os.path.basename(f))

    def test_app_attributes_exist(self):
        app = ast.parse(text_of(os.path.join(APPS, "app.py")))
        cls = [n for n in app.body if isinstance(n, ast.ClassDef)][0]
        have = set()
        for n in cls.body:
            if isinstance(n, ast.FunctionDef):
                have.add(n.name)
            elif isinstance(n, ast.Assign):
                have.update(t.id for t in n.targets if isinstance(t, ast.Name))
        read, written = attrs(app, "self")
        have |= written
        reads = {"app.py": read}
        for f in FILES:
            if os.path.basename(f).startswith("scr_") or os.path.basename(f) in ("wave_view.py", "rare.py"):
                r, w = attrs(ast.parse(text_of(f)), "a")
                have |= w
                reads[os.path.basename(f)] = r
        for name, r in reads.items():
            self.assertEqual(sorted(r - have), [], "%s reads app attributes nobody sets" % name)

    def test_hints_fit_the_hint_bar(self):
        """The hint bar holds 52 characters; a longer hint is silently cut off."""
        def longest(n):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                return len(n.value)
            if isinstance(n, ast.IfExp):
                return max(longest(n.body), longest(n.orelse))
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
                return longest(n.left) + longest(n.right)
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
                return longest(n.left)   # '%d' and its number are about the same length
            if isinstance(n, ast.Name):
                return 0                 # checked where it is assigned (below)
            return 0
        checked = 0
        for f in FILES:
            tree = ast.parse(text_of(f))
            for n in ast.walk(tree):
                hint = None
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                        and n.func.attr == "begin" and len(n.args) > 1):
                    hint = n.args[1]
                elif (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                        and n.targets[0].id == "hint"):
                    hint = n.value
                elif isinstance(n, ast.FunctionDef) and n.name == "blade_hint":
                    for r in ast.walk(n):
                        if isinstance(r, ast.Return) and r.value is not None:
                            self.assertLessEqual(longest(r.value), 52, ast.unparse(r.value))
                            checked += 1
                if hint is not None:
                    self.assertLessEqual(longest(hint), 52,
                                         "%s: %s" % (os.path.basename(f), ast.unparse(hint)))
                    checked += 1
        self.assertGreater(checked, 12)

    def test_every_screen_has_draw_and_key(self):
        modes = set()
        for f in FILES:
            base = os.path.basename(f)
            if base.startswith("scr_"):
                tree = ast.parse(text_of(f))
                names = set(n.name for n in tree.body if isinstance(n, ast.FunctionDef))
                self.assertTrue({"draw", "key"} <= names, base)
                modes.add(base[4:-3])
        # every screen the app can open has a module
        src = "\n".join(text_of(f) for f in FILES)
        for n in ast.walk(ast.parse(src)):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "go"
                    and n.args and isinstance(n.args[0], ast.Constant)):
                self.assertIn(n.args[0].value, modes)


if __name__ == "__main__":
    unittest.main()
