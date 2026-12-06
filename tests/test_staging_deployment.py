from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_test_environment_has_visual_and_email_guards():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    transport = (ROOT / "invoice_tool" / "email_delivery" / "transport.py").read_text(encoding="utf-8")
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert 'app.config["DEPLOYMENT_ENV"]' in app
    assert '测试系统禁止发送真实邮件' in transport
    assert 'app.config.get("DEPLOYMENT_ENV") == "test"' in transport
    assert "deployment_env == 'test'" in base
    assert "测试系统 · 数据和操作不得用于正式业务" in base
