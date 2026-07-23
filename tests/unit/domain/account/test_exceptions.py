"""账户异常测试 — exceptions.py。

验证 AccountError 异常层次、属性、继承关系。
"""

from __future__ import annotations

from xpr.domain.account.exceptions import (
    AccountError,
    AccountSyncError,
    InsufficientBalanceError,
    PositionNotFoundError,
)


class TestAccountError:
    """AccountError 基类测试。"""

    def test_message_and_detail(self) -> None:
        err = AccountError("测试错误", detail="详细信息")
        assert err.message == "测试错误"
        assert err.detail == "详细信息"

    def test_default_detail_empty(self) -> None:
        err = AccountError("测试")
        assert err.detail == ""

    def test_is_exception(self) -> None:
        err = AccountError("test")
        assert isinstance(err, Exception)


class TestInsufficientBalanceError:
    """InsufficientBalanceError 测试。"""

    def test_creation(self) -> None:
        err = InsufficientBalanceError("1000", "500")
        assert "余额不足" in err.message
        assert err.required == "1000"
        assert err.available == "500"

    def test_inherits_account_error(self) -> None:
        err = InsufficientBalanceError("1000", "500")
        assert isinstance(err, AccountError)


class TestPositionNotFoundError:
    """PositionNotFoundError 测试。"""

    def test_creation(self) -> None:
        err = PositionNotFoundError("XRP-USDT-SWAP")
        assert "仓位不存在" in err.message
        assert err.symbol == "XRP-USDT-SWAP"

    def test_inherits_account_error(self) -> None:
        err = PositionNotFoundError("BTC-USDT-SWAP")
        assert isinstance(err, AccountError)


class TestAccountSyncError:
    """AccountSyncError 测试。"""

    def test_creation(self) -> None:
        err = AccountSyncError("网络超时")
        assert "账户同步失败" in err.message
        assert err.reason == "网络超时"

    def test_inherits_account_error(self) -> None:
        err = AccountSyncError("test")
        assert isinstance(err, AccountError)
