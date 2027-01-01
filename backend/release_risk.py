"""Inspect committed changes without importing or executing candidate code.

These checks supplement the signing lead's review. They cannot infer owner
consent or prove Python/JavaScript safe. Unknown capabilities require review.
"""
import ast
import re
from collections import Counter
from pathlib import PurePosixPath

from backend.release_policy import eligible

# No expansion into APIs, shared startup, host helpers, data stores or packages.
_SERVICE = re.compile(r"backend/services/([a-z][a-z0-9_]{0,78})\.py")
_PROTECTED = re.compile(
    r"auth|credential|secret|token|session|permission|security|privac|identity|guard|access|"
    r"admin|migrat|schema|database|storage|persist|backup|upload|download|deploy|release|"
    r"agent|system|server|gateway|proxy|tunnel|network|transport|billing|payment|"
    r"remediat|monitor|scheduler|bootstrap|automation_engine|policy|consent|capture|"
    r"config|trust|encrypt|password|subprocess|shutdown|reboot|restart|uninstall|"
    r"unlink|rmtree|chmod|chown|mkdir|write_bytes|write_text|drop_table|truncate|"
    r"(?:^|_)(?:db|sql|key|host|api|env|os|exec|eval|shell|delete|remove)(?:_|$)", re.I,
)
# High-confidence indicators on *both* sides of edits to otherwise eligible
# sources. Do not let old filename grants bypass checks for new capabilities.
_RED_FLAG = re.compile(
    r"\b(?:subprocess|sqlite3|alembic|child_process|systemctl|sudo|os\.system|"
    r"shutil\.rmtree|process\.env|os\.environ|os\.getenv|serviceWorker|"
    r"authorization|bearer|access_token|api_key|password|private_key|credentials?|"
    r"permissions?|auth_required|require_owner|require_api_key|require_owner_session|"
    r"write_text|write_bytes|rmtree|popen|__builtins__|getattr|setattr|delattr|"
    r"chmod|chown|unlink|eval|exec|__import__)\b|"
    r"\b(?:ALTER\s+TABLE|DROP\s+(?:TABLE|DATABASE)|DELETE\s+FROM|TRUNCATE\s+TABLE)\b|"
    r"/api/(?:operations|auth|session|admin|credentials)(?:/|\b)", re.I,
)
_BUILTINS = frozenset("""
abs all any bool dict enumerate float int len list max min range reversed round
sorted str sum tuple zip
""".split())


def _simple_function(node):
    if not isinstance(node, ast.FunctionDef) or node.decorator_list or node.name.startswith("__"):
        return False
    args = node.args
    if any(not isinstance(d, ast.Constant) for d in [*args.defaults, *args.kw_defaults] if d is not None):
        return False
    if getattr(node, "type_params", None):
        return False
    annotations = [node.returns] + [n.annotation for n in ast.walk(node) if isinstance(n, ast.arg)]
    if any(a is not None and (not isinstance(a, ast.Name) or a.id not in _BUILTINS)
           for a in annotations):
        return False
    local = {n.arg for n in ast.walk(node) if isinstance(n, ast.arg)}
    local.update(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
    if local & _BUILTINS or _PROTECTED.search(node.name):
        return False
    for n in ast.walk(node):
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Delete,
                          ast.With, ast.AsyncWith, ast.ClassDef, ast.Lambda, ast.AsyncFunctionDef,
                          ast.Yield, ast.YieldFrom, ast.AugAssign, ast.Try, ast.Raise)):
            return False
        if isinstance(n, ast.FunctionDef) and n is not node:
            return False
        if isinstance(n, (ast.Subscript, ast.Attribute)) and not isinstance(n.ctx, ast.Load):
            return False
        if isinstance(n, ast.Attribute):
            return False
        if isinstance(n, ast.Name) and (n.id.startswith("__") or _PROTECTED.search(n.id) or n.id not in local | _BUILTINS):
            return False
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and _PROTECTED.search(n.value):
            return False
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name) and n.func.id in _BUILTINS:
                continue
            return False
    return True


def _functions(source):
    # Compare the complete non-helper structure in order. This disallows
    # changed imports, startup statements, classes and mutable module state.
    tree = ast.parse(source)
    names = Counter(n.name for n in tree.body if isinstance(n, ast.FunctionDef))
    structure, helpers = [], {}
    for i, n in enumerate(tree.body):
        if i == 0 and isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            continue
        if isinstance(n, ast.FunctionDef) and names[n.name] == 1 and _simple_function(n):
            helpers[n.name] = ast.dump(n)
            structure.append(("helper", n.name))
        else:
            structure.append(ast.dump(n))
    return structure, helpers


def computation_change(path, before, after):
    match = _SERVICE.fullmatch(path)
    if not match or _PROTECTED.search(match[1]) or not after:
        return False
    if max(len(before), len(after)) > 128_000:
        return False
    try:
        old, prior = _functions(before)
        new, current = _functions(after)
    except (ValueError, SyntaxError, RecursionError):
        return False
    if not current:
        return False
    if not before:
        return len(new) == len(current)
    # Existing code can gain new calculation helpers. All existing definitions
    # and other statements must remain in order, including the module imports.
    added = current.keys() - prior.keys()
    if added:
        existing = {n.id for n in ast.walk(ast.parse(before)) if isinstance(n, ast.Name)}
        if existing & added or any(not name.startswith("_") for name in added):
            return False
        new = [item for item in new if not (isinstance(item, tuple) and item[1] in added)]
    return old == new and prior != current


# A second case is a fix inside a feature service that already calls devices.
# Keep module setup, callable interfaces, and the inventory of external calls
# unchanged. This cannot decide if the new logic is desirable. The reviewer
# must still confirm actual behavior, including timing, frequency and opt-outs.
_FEATURE = re.compile(r"(?:music|game_music|gameday|lighting|camera|sonos|lite)_[a-z0-9_]+")


def _feature_structure(source):
    tree = ast.parse(source)
    result = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not _PROTECTED.search(node.name):
            # Only the implementation may change. Freeze decorators, arguments,
            # defaults and all other top-level definitions.
            effects = []
            for statement in node.body:
                for n in ast.walk(statement):
                    if isinstance(n, (ast.Import, ast.ImportFrom, ast.With, ast.AsyncWith,
                                      ast.Delete, ast.Global, ast.Nonlocal, ast.ClassDef,
                                      ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                        effects.append(ast.dump(n))
                    elif isinstance(n, (ast.Subscript, ast.Attribute)) and not isinstance(n.ctx, ast.Load):
                        effects.append(ast.dump(statement))
                    elif isinstance(n, ast.Call):
                        if isinstance(n.func, ast.Name) and n.func.id in _BUILTINS:
                            continue
                        effects.append(ast.dump(n))
            node.body = []
            result.append((ast.dump(node), effects))
        else:
            result.append(ast.dump(node))
    return result


def feature_fix(path, before, after):
    match = _SERVICE.fullmatch(path)
    if not match or not before or not after or max(len(before), len(after)) > 128_000:
        return False
    if not _FEATURE.fullmatch(match[1]) or _PROTECTED.search(match[1]):
        return False
    try:
        return _feature_structure(before) == _feature_structure(after)
    except (ValueError, SyntaxError, RecursionError):
        return False


def routine(entries, read_blob, changed_lines):
    """Entries are (path, old blob id or None, new blob id or None)."""
    if not 0 < len(entries) <= 150:
        return False
    runtime = False
    for path, old, new in entries:
        if not eligible([path], allow_companion_only=True):
            if not _SERVICE.fullmatch(path) or not new:
                return False
            before, after = read_blob(old) if old else "", read_blob(new)
            if not (computation_change(path, before, after) or feature_fix(path, before, after)):
                return False
            runtime = True
        elif eligible([path]):
            runtime = True
        else:
            continue
        if PurePosixPath(path).suffix in {".py", ".js", ".ts", ".svelte", ".html", ".css", ".json"}:
            if not new:
                return False
            lines = changed_lines(path)
            if not lines or any(_RED_FLAG.search(line) for line in lines):
                return False
    return runtime
