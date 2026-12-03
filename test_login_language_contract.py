"""登录后界面语言跟随用户选择的主要语言（preferred_communication_language）。

不 import app（模块级会执行启动迁移）：用 AST 读取登录路由源码，断言
session['language'] 的赋值表达式优先取 preferred_communication_language，
并回退到 default_language；同时校验用户编辑自己的资料处也同步该语言。
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _source(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def _walk_source(source, root):
    return "\n".join(ast.get_source_segment(source, n) or "" for n in ast.walk(root))


class LoginLanguageContract(unittest.TestCase):
    def test_login_uses_preferred_communication_language(self):
        source = _source("invoice_tool/authentication/routes.py")
        tree = ast.parse(source)
        login = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "login")
        body = _walk_source(source, login)
        self.assertIn("preferred_communication_language", body, "登录逻辑未读取用户主要语言")
        self.assertIn("preferred_language or default_language", body, "未优先使用主要语言、回退默认语言")
        self.assertIn('_cb_resolve_session()["language"]', body, "未写入会话语言")

    def test_edit_own_profile_syncs_preferred_language(self):
        source = _source("invoice_tool/employees/user_routes.py")
        tree = ast.parse(source)
        edit = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and "user_id" in [a.arg for a in n.args.args]
        )
        body = _walk_source(source, edit)
        self.assertIn(
            'session["language"] = preferred_language or default_language',
            body,
            "编辑自己资料时未用主要语言同步会话语言",
        )

    def test_supported_languages_cover_communication_codes(self):
        source = _source("invoice_tool/user_preferences/language_catalog.py")
        tree = ast.parse(source)
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
        body = ast.get_source_segment(source, fn)
        for code in ("zh-CN", "en", "es"):
            self.assertIn(f"'{code}'", body, f"支持语言缺少 {code}")


if __name__ == "__main__":
    unittest.main()
