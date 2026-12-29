"""按界面语言选择主数据展示名。

主数据是业务事实，不参与界面字典翻译：英文界面优先显示用户维护的英文名，
未维护时回退中文原名（原样输出，由模板的 data-i18n-skip 保护不被翻译）。
同时把本页出现的主数据名称登记到请求级集合，注入前端供翻译器跳过，
避免「主数据名恰好等于字典词」时被整词精确翻译破坏。
"""
from collections.abc import Mapping

from flask import g


def master_name_value(name, name_en="", language="zh-CN"):
    english = str(name_en or "").strip()
    if language != "zh-CN" and english:
        return english
    return name


def _pick(row, key, default=""):
    if isinstance(row, Mapping):
        value = row.get(key, default)
    elif hasattr(row, "keys"):
        value = row[key] if key in row.keys() else default
    else:
        value = getattr(row, key, default)
    return default if value is None else value


def _register_name(value):
    """登记主数据名称，供页面注入前端跳过翻译。"""
    text = str(value or "").strip()
    if not text:
        return
    names = getattr(g, "master_data_names", None)
    if names is None:
        names = set()
        g.master_data_names = names
    names.add(text)


def page_master_data_names():
    """返回当前请求登记的主数据名称列表（供 base.html 注入）。"""
    return sorted(getattr(g, "master_data_names", set()))


def build_master_name(current_language):
    """返回供 Jinja 使用的 (row, field) -> 展示名 函数。

    英文字段同时兼容基础数据的 name_en 与用户的 english_name。
    """
    def master_name(row, field="name"):
        if row is None:
            return ""
        value = _pick(row, field)
        english = _pick(row, "name_en") or _pick(row, "english_name")
        # 中文原名与英文名都登记：原名防止被字典翻译，英文名本就不是中文、登记无害。
        _register_name(value)
        _register_name(english)
        return master_name_value(value, english, current_language())
    return master_name
