"""Which Python modules Ranyar's APK leaves out, and proof that no code on the phone can need one.

    python scripts/android_python.py

lists what android/python-left-out.txt leaves out, and what else the phone cannot reach. The build reads
the same file (android/app/build.gradle.kts), and tests/test_android_python.py fails when the phone can
reach a module the file names (ADR 0707).

A module nobody can import would be easy to find, but most imports here sit inside functions, and nearly
every module can be reached through one of those. So this follows functions: from everything in
android/app/src/main/python to the functions, classes and variables they name, and on from those. Where it
cannot tell, it says "reachable": a class counts whole, so does a module handed on as a value, and a
function with a decorator that may register it counts as soon as its module loads. It does not see a module
imported by a computed name, or started as a program; the phone has no Python program to start.
"""
import ast
import marshal
import sys
import zlib
from collections import defaultdict
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEFT_OUT = Path('android/python-left-out.txt')
APP = Path('android/app/src/main/python')
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFINITIONS = (*FUNCTIONS, ast.ClassDef)
# Decorators that change a function without handing it to anyone.
PLAIN = {'dataclass', 'contextmanager', 'property', 'staticmethod', 'classmethod', 'lru_cache', 'cache', 'cached_property', 'wraps'}


def modules(root: Path = ROOT) -> dict[str, Path]:
    """Every module of the package and of the app, by name; the dashboard's folder holds no Python."""
    found = {path.stem: path for path in (root / APP).glob('*.py')}
    for path in (root / 'imprint').rglob('*.py'):
        parts = path.relative_to(root).with_suffix('').parts
        if parts[1] != 'ui' and '__pycache__' not in parts:
            found['.'.join(parts[:-1] if parts[-1] == '__init__' else parts)] = path
    return found


def left_out(root: Path = ROOT) -> dict[str, str]:
    """{pattern: reason} of the file, where a comment is the reason of the lines under it."""
    patterns, reason = {}, ''
    for line in (root / LEFT_OUT).read_text(encoding='utf-8').splitlines():
        if line.startswith('#'):
            reason = line.lstrip('# ').strip()
        elif line.strip():
            patterns[line.strip()] = reason
    return patterns


def is_type_checking(node) -> bool:
    return isinstance(node, ast.If) and 'TYPE_CHECKING' in ast.unparse(node.test)


class Module:
    def __init__(self, name: str, path: Path, known):
        self.name, self.known = name, known
        self.package = name if path.name == '__init__.py' else name.rpartition('.')[0]
        self.named = defaultdict(list)  # what a use of the name runs or reads
        self.at_import = []             # what importing the module runs
        self.registered = []            # functions a decorator may hand to someone
        tree = ast.parse(path.read_text(encoding='utf-8'))
        self.imports, self.imported = self.bindings(tree)
        self._split(tree.body)

    def _split(self, body):
        for node in body:
            if isinstance(node, DEFINITIONS):
                self.named[node.name].append(node)
                self.at_import += self._run_by_defining(node)
                names = {ast.unparse(d.func if isinstance(d, ast.Call) else d).rpartition('.')[2] for d in node.decorator_list}
                if names - PLAIN:
                    self.registered.append(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [t.id for target in targets for t in ast.walk(target) if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)]
                for name in names:
                    self.named[name].append(node)
                if not names or any(isinstance(part, ast.Call) for part in ast.walk(node)):
                    self.at_import.append(node)
            elif is_type_checking(node) or (isinstance(node, ast.If) and '__main__' in ast.unparse(node.test)):
                continue
            elif not isinstance(node, (ast.Import, ast.ImportFrom)):
                self.at_import.append(node)
                for part in ('body', 'orelse', 'finalbody', 'handlers'):
                    inner = getattr(node, part, [])
                    self._split([s for h in inner for s in h.body] if part == 'handlers' else inner)

    def _run_by_defining(self, node):
        """Decorators, default values, base classes and a class's own statements run as it is defined."""
        found = list(node.decorator_list)
        if isinstance(node, FUNCTIONS):
            return found + [value for value in [*node.args.defaults, *node.args.kw_defaults] if value]
        found += [*node.bases, *node.keywords]
        for inner in node.body:
            found += self._run_by_defining(inner) if isinstance(inner, DEFINITIONS) else [inner]
        return found

    def bindings(self, node):
        """The package's modules and names that the imports in ``node`` bind, outside functions defined in it."""
        bound, imported = {}, []
        waiting = list(ast.iter_child_nodes(node))
        while waiting:
            child = waiting.pop()
            if is_type_checking(child):
                continue
            if isinstance(child, ast.Import):
                for alias in child.names:
                    if alias.name in self.known:
                        imported.append(alias.name)
                        whole = alias.name if alias.asname else alias.name.partition('.')[0]
                        bound[alias.asname or whole] = (whole, None)
            elif isinstance(child, ast.ImportFrom):
                base = child.module or ''
                if child.level:
                    above = self.package.split('.')
                    base = '.'.join([*above[:len(above) - child.level + 1], *([base] if base else [])])
                if base in self.known:
                    imported.append(base)
                    for alias in child.names:
                        inner = f'{base}.{alias.name}'
                        bound[alias.asname or alias.name] = (inner, None) if inner in self.known else (base, alias.name)
                        imported += [inner] if inner in self.known else []
            if not isinstance(child, DEFINITIONS):
                waiting += ast.iter_child_nodes(child)
        return bound, imported


class Trace:
    """``reached`` maps (module, name) to what names it, and (module, '') to what imports the module."""

    def __init__(self, root: Path = ROOT):
        paths = modules(root)
        self.modules = {name: Module(name, path, paths) for name, path in paths.items()}
        self.reached, self._waiting = {}, []
        for name, path in paths.items():
            if path.parent == root / APP:
                self._whole(name, None)
        while self._waiting:
            module, name = self._waiting.pop()
            found = self.modules[module]
            if name:
                for node in found.named[name]:
                    self._follow(found, node, (module, name))
                continue
            for other in found.imported:
                self._load(other, (module, ''))
            for node in found.at_import:
                self._follow(found, node, (module, ''))
            for registered in found.registered:
                self._add((module, registered), (module, ''))

    def _add(self, key, source):
        if key not in self.reached:
            self.reached[key] = source
            self._waiting.append(key)

    def _load(self, module, source):
        self._add((module, ''), source)
        while '.' in module:  # importing a module imports the packages around it
            module = module.rpartition('.')[0]
            self._add((module, ''), source)

    def _whole(self, module, source):
        self._load(module, source)
        for name in list(self.modules[module].named):
            self._add((module, name), source)

    def _use(self, module, name, source):
        self._load(module, source)
        found = self.modules[module]
        if name in found.named:
            self._add((module, name), source)
        elif f'{module}.{name}' in self.modules:
            self._load(f'{module}.{name}', source)
        elif name in found.imports:
            other, inner = found.imports[name]
            self._use(other, inner, source) if inner else self._load(other, source)

    def _follow(self, module, node, source):
        inside, imported = module.bindings(node) if not isinstance(node, DEFINITIONS) else ({}, [])
        for part in ast.walk(node):
            if isinstance(part, DEFINITIONS):
                bound, more = module.bindings(part)
                inside.update(bound)
                imported += more
        for other in imported:
            self._load(other, source)
        bound = {**{name: at for name, at in module.imports.items() if name not in module.named}, **inside}
        spelled_out = set()
        for part in ast.walk(node):
            if isinstance(part, ast.Attribute):
                names, value = [part.attr], part.value
                while isinstance(value, ast.Attribute):
                    names.insert(0, value.attr)
                    value = value.value
                if isinstance(value, ast.Name) and value.id in bound and not bound[value.id][1]:
                    spelled_out.add(id(value))
                    at = bound[value.id][0]
                    while names and f'{at}.{names[0]}' in self.modules and names[0] not in self.modules[at].named:
                        at = f'{at}.{names.pop(0)}'
                    self._use(at, names[0], source) if names else self._whole(at, source)
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Load) and id(part) not in spelled_out:
                if part.id in bound:
                    at, name = bound[part.id]
                    self._use(at, name, source) if name else self._whole(at, source)
                if part.id in module.named:
                    self._add((module.name, part.id), source)

    def path(self, module: str) -> str:
        """How the phone gets to ``module``, from the app's code on."""
        steps, key = [], (module, '')
        while key:
            steps.append(f'{key[0]}.{key[1]}' if key[1] else key[0])
            key = self.reached[key]
        return ' -> '.join(reversed(steps))


def matching(names, patterns) -> dict[str, str]:
    """{module: pattern} of the modules that the file's patterns, paths below imprint/, name."""
    paths = {name: '/'.join(name.split('.')[1:]) + '.py' for name in names if name.startswith('imprint.')}
    return {name: pattern for name, path in paths.items() for pattern in patterns if fnmatch(path, pattern)}


def size(path: Path) -> int:
    """About what the module takes in the APK, where its bytecode is compressed."""
    return len(zlib.compress(marshal.dumps(compile(path.read_bytes(), path.name, 'exec', dont_inherit=True)), 9))


def main() -> int:
    paths, patterns, trace = modules(), left_out(), Trace()
    out = matching(paths, patterns)
    for pattern, reason in patterns.items():
        names = [name for name, by in out.items() if by == pattern]
        print(f'{sum(size(paths[name]) for name in names) / 1000:7.0f} KB  {pattern}: {reason}')
    print(f'{sum(size(paths[name]) for name in out) / 1000:7.0f} KB  left out, {len(out)} of {len(paths)} modules')
    more = [name for name in paths if name not in out and (name, '') not in trace.reached and '__init__' not in paths[name].name]
    print('Not reachable either:', ', '.join(f'{name} ({size(paths[name]) / 1000:.0f})' for name in sorted(more, key=lambda n: -size(paths[n]))) or 'nothing')
    wrong = [name for name in out if (name, '') in trace.reached]
    for name in wrong:
        print(f'::error::{name} is left out, but the phone can reach it: {trace.path(name)}')
    return bool(wrong)


if __name__ == '__main__':
    sys.exit(main())
