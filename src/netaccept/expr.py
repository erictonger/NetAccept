"""极简安全表达式求值器。

只允许「画像字段 + 字面量 + 比较/布尔运算」，不允许任何函数调用或属性访问，
因此可以安全地求值规则里的 ``when`` 条件，而不必使用 ``eval``。

支持的语法示例::

    has_firewall == true and firewall_ha == true
    wan_count >= 1
    csw_redundancy != 'none'
    spoke_count >= 2 and spoke_interconnect_required == true
"""
from __future__ import annotations

import ast
from typing import Any, Mapping


class ExpressionError(ValueError):
    """规则表达式非法或引用了不存在的变量。"""


_ALLOWED_OPERATORS = (
    ast.And, ast.Or, ast.Not,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)


def _literal(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        # 兼容 none / None / true / false 裸写
        mapping = {"none": None, "None": None, "null": None,
                   "true": True, "false": False,
                   "True": True, "False": False}
        if node.id in mapping:
            return mapping[node.id]
        raise ExpressionError(f"未定义的变量: {node.id}")
    raise ExpressionError(f"不支持的表达式节点: {ast.dump(node)}")


def evaluate(expr: str, context: Mapping[str, Any]) -> bool:
    """求值一个布尔表达式。"""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"表达式语法错误: {expr!r} ({exc})") from exc

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.BoolOp):
            values = [ev(v) for v in node.values]
            if isinstance(node.op, ast.And):
                result = True
                for v in values:
                    result = result and v
                return result
            result = False
            for v in values:
                result = result or v
            return result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not ev(node.operand)
        if isinstance(node, ast.Compare):
            left = ev(node.left)
            result = True
            for op, comparator in zip(node.ops, node.comparators):
                right = ev(comparator)
                if not isinstance(op, _ALLOWED_OPERATORS[3:]):
                    raise ExpressionError(f"不支持的比较运算: {type(op).__name__}")
                if isinstance(op, ast.Eq):
                    ok = left == right
                elif isinstance(op, ast.NotEq):
                    ok = left != right
                elif isinstance(op, ast.Lt):
                    ok = left < right
                elif isinstance(op, ast.LtE):
                    ok = left <= right
                elif isinstance(op, ast.Gt):
                    ok = left > right
                elif isinstance(op, ast.GtE):
                    ok = left >= right
                else:  # pragma: no cover - 类型白名单已拦截
                    raise ExpressionError(f"不支持的比较运算: {type(op).__name__}")
                result = result and ok
                left = right
            return result
        if isinstance(node, ast.Name):
            if node.id in context:
                return context[node.id]
            # 允许 none/true/false 字面量
            return _literal(node)
        if isinstance(node, ast.Constant):
            return node.value
        raise ExpressionError(f"不允许的表达式结构: {type(node).__name__}")

    value = ev(tree)
    return bool(value)
