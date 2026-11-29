"""A small, closed expression language for invariant assertions.

Expressions are plain YAML/JSON values, so specifications stay data and are
never executed as code:

* numbers, booleans and ``null`` are literals;
* a string starting with ``$`` is a variable path (``$row.total``,
  ``$row.lines[*].amount``, ``$current``); any other string is a literal;
  ``{lit: "$x"}`` forces a literal;
* a mapping with exactly one operator key is an operation, e.g.
  ``{eq: [$row.total, {add: [$row.subtotal, $row.tax]}]}``.

Arithmetic is integer/Decimal only. Floats are rejected at evaluation time so
that a monetary assertion can never silently compare binary floating point.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any

Env = Mapping[str, Any]


class ExprError(ValueError):
    """Ill-formed expression or failed evaluation."""


_MISSING = object()
_PATH_TOKEN = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)|\[(\*|\d+)\]|\.")


def _num(x: Any, op: str) -> int | Decimal:
    if isinstance(x, bool) or x is None:
        raise ExprError(f"{op}: expected a number, got {x!r}")
    if isinstance(x, float):
        raise ExprError(f"{op}: binary floating point is not allowed ({x!r})")
    if isinstance(x, int | Decimal):
        return x
    if isinstance(x, str):
        try:
            return Decimal(x)
        except Exception as exc:
            raise ExprError(f"{op}: not numeric: {x!r}") from exc
    raise ExprError(f"{op}: expected a number, got {type(x).__name__}")


def _parse_path(path: str) -> list[str | int | None]:
    """``row.lines[*].amount`` -> ['row', 'lines', None, 'amount'] (None = map)."""
    out: list[str | int | None] = []
    pos = 0
    for m in _PATH_TOKEN.finditer(path):
        if m.start() != pos:
            raise ExprError(f"bad path {path!r}")
        pos = m.end()
        if m.group(1):
            out.append(m.group(1))
        elif m.group(2) is not None:
            out.append(None if m.group(2) == "*" else int(m.group(2)))
    if pos != len(path) or not out:
        raise ExprError(f"bad path {path!r}")
    return out


def resolve(path: str, env: Env) -> Any:
    parts = _parse_path(path)
    head = parts[0]
    if not isinstance(head, str) or head not in env:
        raise ExprError(f"unknown variable ${head}")
    return _walk(env[head], parts[1:], path)


def _walk(val: Any, parts: list[str | int | None], path: str) -> Any:
    for i, p in enumerate(parts):
        if p is None:
            if not isinstance(val, list):
                raise ExprError(f"{path}: [*] applied to non-list")
            return [_walk(v, parts[i + 1 :], path) for v in val]
        if isinstance(p, int):
            if not isinstance(val, list) or p >= len(val):
                return None
            val = val[p]
        else:
            if isinstance(val, Mapping):
                val = val.get(p)
            else:
                return None
    return val


def _args(node: Any, op: str, n: int | None = None) -> list[Any]:
    if not isinstance(node, list):
        raise ExprError(f"{op}: arguments must be a list")
    if n is not None and len(node) != n:
        raise ExprError(f"{op}: expected {n} arguments, got {len(node)}")
    return node


def _cmp(fn: Callable[[Any, Any], bool]) -> Callable[[Any, Env], bool]:
    def run(node: Any, env: Env) -> bool:
        a, b = (evaluate(x, env) for x in _args(node, "cmp", 2))
        if isinstance(a, int | Decimal | float) and not isinstance(a, bool):
            return fn(_num(a, "cmp"), _num(b, "cmp"))
        return fn(a, b)

    return run


def _eq(node: Any, env: Env) -> bool:
    a, b = (evaluate(x, env) for x in _args(node, "eq", 2))
    if isinstance(a, float) or isinstance(b, float):
        raise ExprError("eq: binary floating point is not allowed")
    return bool(a == b)


def _sum(node: Any, env: Env) -> int | Decimal:
    val = evaluate(node, env)
    if val is None:
        return 0
    if not isinstance(val, list):
        raise ExprError("sum: expected a list")
    total: int | Decimal = 0
    for v in val:
        if v is None:
            continue
        total = total + _num(v, "sum")
    return total


def _quant(kind: str) -> Callable[[Any, Env], bool]:
    def run(node: Any, env: Env) -> bool:
        if not isinstance(node, Mapping) or set(node) != {"over", "as", "test"}:
            raise ExprError(f"{kind}: needs exactly over/as/test")
        coll = evaluate(node["over"], env) or []
        if not isinstance(coll, list):
            raise ExprError(f"{kind}: 'over' must evaluate to a list")
        name = node["as"]
        results = (bool(evaluate(node["test"], {**env, name: item})) for item in coll)
        return all(results) if kind == "all" else any(results)

    return run


def _filter(node: Any, env: Env) -> list[Any]:
    if not isinstance(node, Mapping) or set(node) != {"over", "as", "test"}:
        raise ExprError("filter: needs exactly over/as/test")
    coll = evaluate(node["over"], env) or []
    name = node["as"]
    return [item for item in coll if evaluate(node["test"], {**env, name: item})]


def _map(node: Any, env: Env) -> list[Any]:
    if not isinstance(node, Mapping) or set(node) != {"over", "as", "value"}:
        raise ExprError("map: needs exactly over/as/value")
    coll = evaluate(node["over"], env) or []
    name = node["as"]
    return [evaluate(node["value"], {**env, name: item}) for item in coll]


def _if(node: Any, env: Env) -> Any:
    c, a, b = _args(node, "if", 3)
    return evaluate(a, env) if evaluate(c, env) else evaluate(b, env)


def _arith(node: Any, env: Env, op: str) -> int | Decimal:
    vals = [_num(evaluate(x, env), op) for x in _args(node, op)]
    if not vals:
        raise ExprError(f"{op}: needs arguments")
    acc = vals[0]
    for v in vals[1:]:
        if op == "add":
            acc = acc + v
        elif op == "sub":
            acc = acc - v
        elif op == "mul":
            acc = acc * v
    return acc


def _div(node: Any, env: Env) -> Decimal:
    a, b = (_num(evaluate(x, env), "div") for x in _args(node, "div", 2))
    if b == 0:
        raise ExprError("div: division by zero")
    return Decimal(a) / Decimal(b)


OPS: dict[str, Callable[[Any, Env], Any]] = {
    "eq": _eq,
    "ne": lambda n, e: not _eq(n, e),
    "lt": _cmp(lambda a, b: a < b),
    "lte": _cmp(lambda a, b: a <= b),
    "gt": _cmp(lambda a, b: a > b),
    "gte": _cmp(lambda a, b: a >= b),
    "and": lambda n, e: all(bool(evaluate(x, e)) for x in _args(n, "and")),
    "or": lambda n, e: any(bool(evaluate(x, e)) for x in _args(n, "or")),
    "not": lambda n, e: not bool(evaluate(n, e)),
    "add": lambda n, e: _arith(n, e, "add"),
    "sub": lambda n, e: _arith(n, e, "sub"),
    "mul": lambda n, e: _arith(n, e, "mul"),
    "div": _div,
    "neg": lambda n, e: -_num(evaluate(n, e), "neg"),
    "abs": lambda n, e: abs(_num(evaluate(n, e), "abs")),
    "min": lambda n, e: min(_num(evaluate(x, e), "min") for x in _args(n, "min")),
    "max": lambda n, e: max(_num(evaluate(x, e), "max") for x in _args(n, "max")),
    "sum": _sum,
    "len": lambda n, e: len(evaluate(n, e) or []),
    "in": lambda n, e: (lambda a, b: a in (b or []))(*(evaluate(x, e) for x in _args(n, "in", 2))),
    "is_null": lambda n, e: evaluate(n, e) is None,
    "coalesce": lambda n, e: next(
        (v for v in (evaluate(x, e) for x in _args(n, "coalesce")) if v is not None), None
    ),
    "if": _if,
    "all": _quant("all"),
    "any": _quant("any"),
    "filter": _filter,
    "map": _map,
    "distinct": lambda n, e: list(dict.fromkeys(evaluate(n, e) or [])),
    "lit": lambda n, e: n,
    "is_int": lambda n, e: (lambda v: isinstance(v, int) and not isinstance(v, bool))(
        evaluate(n, e)
    ),
    "values": lambda n, e: list((evaluate(n, e) or {}).values()),
}


def evaluate(node: Any, env: Env) -> Any:
    if isinstance(node, str):
        if node.startswith("$"):
            return resolve(node[1:], env)
        return node
    if isinstance(node, float):
        raise ExprError(f"binary floating point literal {node!r} is not allowed")
    if node is None or isinstance(node, bool | int | Decimal):
        return node
    if isinstance(node, list):
        return [evaluate(x, env) for x in node]
    if isinstance(node, Mapping):
        if len(node) != 1:
            raise ExprError(f"an operation must have exactly one key, got {sorted(node)}")
        ((op, arg),) = node.items()
        fn = OPS.get(op)
        if fn is None:
            raise ExprError(f"unknown operator {op!r}")
        return fn(arg, env)
    raise ExprError(f"unsupported expression node {node!r}")


def check_syntax(node: Any, variables: set[str]) -> list[str]:
    """Static check: operators exist and every variable root is declared."""
    errors: list[str] = []

    def visit(n: Any, scope: set[str]) -> None:
        if isinstance(n, str):
            if n.startswith("$"):
                try:
                    root = _parse_path(n[1:])[0]
                except ExprError as exc:
                    errors.append(str(exc))
                    return
                if root not in scope:
                    errors.append(f"undeclared variable {n}")
        elif isinstance(n, float):
            errors.append(f"float literal {n!r} not allowed")
        elif isinstance(n, list):
            for x in n:
                visit(x, scope)
        elif isinstance(n, Mapping):
            if len(n) != 1:
                errors.append(f"operation with keys {sorted(n)}")
                return
            ((op, arg),) = n.items()
            if op not in OPS:
                errors.append(f"unknown operator {op!r}")
                return
            if op == "lit":
                return
            if op in ("all", "any", "filter", "map") and isinstance(arg, Mapping):
                visit(arg.get("over"), scope)
                inner = scope | {str(arg.get("as"))}
                visit(arg.get("test", arg.get("value")), inner)
                return
            visit(arg, scope)

    visit(node, set(variables))
    return errors
