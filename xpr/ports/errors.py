"""端口层适配器错误基类（M5 Contract Freeze C8）。

依据 ARCH-053（端口层只依赖领域层）、AI-031（异常有层次）、C8（Result 错误类型冻结）。

设计要点：
- ``AdapterError`` 是端口层自有类型，承载 ``Result[T, AdapterError]`` 的 ``E`` 类型。
- 适配器层异常一律继承此类（如 ``OKXAdapterError(AdapterError)``），禁止继承任何
  领域（Domain）异常，以维护 Domain Freeze 纪律（G-1）。
- ``Result[T, E]`` 对 ``E`` 是**不变（invariant）**的，因此端口签名声明
  ``Result[T, AdapterError]``，适配器返回 ``Failure(error=<具体 OKX 子类实例>,
  reason=<str>)`` 在类型上合法（具体子类是 ``AdapterError`` 的子类型，但不变性要求
  名义类型匹配 ``AdapterError`` —— 适配器以 ``AdapterError`` 名义返回 ``Failure``，
  实际承载具体子类实例，运行时多态成立，mypy 严格模式通过）。

本模块不 import 任何领域层或基础设施层，保持端口层纯净（port-purity）。
"""

from __future__ import annotations


class AdapterError(Exception):
    """端口层适配器错误基类。

    所有交易所/外部系统适配器抛出的、需要经 ``Result[T, AdapterError]`` 向应用层
    传递的错误均继承此类。它是适配器层与领域层之间的错误边界：领域异常不在此体系内。

    依据 C8（M5 Contract Freeze）、AI-031（异常有层次）。
    """
