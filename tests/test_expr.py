"""安全表达式求值器测试：正常布尔逻辑 + 拒绝任意代码执行。"""
import pytest

from netaccept.expr import ExpressionError, evaluate


def test_comparison_and_boolean():
    ctx = {"wan_count": 3, "has_sdwan": True, "spoke_count": 3,
           "spoke_interconnect_required": True, "csw_redundancy": "mlag"}
    assert evaluate("wan_count >= 2", ctx) is True
    assert evaluate("has_sdwan == true and wan_count >= 2", ctx) is True
    assert evaluate(
        "has_sdwan == true and spoke_count >= 2 and spoke_interconnect_required == true",
        ctx) is True
    assert evaluate("csw_redundancy != 'none'", ctx) is True
    assert evaluate("csw_redundancy == 'none'", ctx) is False


def test_or_and_not():
    ctx = {"a": False, "b": True}
    assert evaluate("a or b", ctx) is True
    assert evaluate("a and b", ctx) is False
    assert evaluate("not a", ctx) is True


def test_missing_boolean_defaults_to_false_like_context():
    # 规则上下文会用 setdefault 补 false；这里验证裸 true/false 字面量可用
    assert evaluate("missing == true", {"missing": False}) is False


@pytest.mark.parametrize("bad", [
    "__import__('os').system('echo pwn')",
    "open('/etc/passwd').read()",
    "().__class__.__bases__",
    "eval('1+1')",
    "a.b.c",
])
def test_rejects_code_injection(bad):
    with pytest.raises(ExpressionError):
        evaluate(bad, {})
