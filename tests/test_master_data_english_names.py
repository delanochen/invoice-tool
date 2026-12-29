"""主数据英文名：维护字段、按语言展示、禁止字典翻译的契约测试。"""
import ast
import subprocess
from pathlib import Path

from flask import Flask

from database import Row
from invoice_tool.catalog.name_display import (
    build_master_name,
    master_name_value,
    page_master_data_names,
)


ROOT = Path(__file__).resolve().parents[1]


def test_master_name_value_prefers_english_only_for_non_chinese():
    assert master_name_value("宁德时代", "CATL", "en") == "CATL"
    assert master_name_value("宁德时代", "CATL", "nl") == "CATL"
    assert master_name_value("宁德时代", "CATL", "zh-CN") == "宁德时代"
    # 未维护英文名时回退中文原名，绝不做字典翻译。
    assert master_name_value("宁德时代", "", "en") == "宁德时代"
    assert master_name_value("高阳", "  ", "en") == "高阳"


def test_master_name_supports_both_english_field_names():
    app = Flask(__name__)
    with app.app_context():
        en_name = build_master_name(lambda: "en")
        zh_name = build_master_name(lambda: "zh-CN")
        assert en_name({"name": "高阳", "name_en": "Gao Yang"}) == "Gao Yang"
        assert en_name({"name": "廖鸿", "english_name": "Liao Hong"}) == "Liao Hong"
        assert en_name({"name": "宁德时代", "name_en": ""}) == "宁德时代"
        assert zh_name({"name": "宁德时代", "name_en": "CATL"}) == "宁德时代"
        # 本页名称被登记，供前端跳过翻译。
        assert "宁德时代" in page_master_data_names()
        assert "CATL" in page_master_data_names()


def test_master_name_reads_database_rows_and_missing_english_columns():
    app = Flask(__name__)
    with app.app_context():
        row = Row(["name", "name_en"], ["示例客户", "Example Customer"])
        legacy_row = Row(["name"], ["示例业主"])
        en_name = build_master_name(lambda: "en")
        zh_name = build_master_name(lambda: "zh-CN")
        assert zh_name(row) == "示例客户"
        assert en_name(row) == "Example Customer"
        assert en_name(legacy_row) == "示例业主"


def test_five_master_data_tables_have_english_column_in_migration():
    sql = (ROOT / "migrations/postgresql/0331-master-data-english-names.sql").read_text(encoding="utf-8")
    for table in ("clients", "owners", "manufacturers", "buyers", "work_order_types"):
        assert f"ALTER TABLE public.{table}" in sql
    assert sql.count("ADD COLUMN IF NOT EXISTS name_en") == 5


def test_master_data_routes_persist_english_name():
    routes = (ROOT / "invoice_tool/customers/routes.py").read_text(encoding="utf-8")
    catalog = (ROOT / "invoice_tool/catalog/routes.py").read_text(encoding="utf-8")
    # 客户创建/编辑
    assert "insert into clients (" in routes and "name, name_en, short_name" in routes
    assert "update clients" in routes and "name = ?, name_en = ?" in routes
    assert "name_en = ?, short_name = ?" in routes
    # 业主、厂家、站点
    assert "insert into owners (owner_number, name, name_en" in routes
    assert "update owners set owner_number = ?, name = ?, name_en = ?" in routes
    assert "insert into manufacturers (manufacturer_number, name, name_en" in routes
    assert "update manufacturers set manufacturer_number = ?, name = ?, name_en = ?" in routes
    assert "name, name_en, owner_id" in routes
    # 工单类型
    assert "insert into work_order_types (code, name, name_en" in catalog
    assert "set code = ?, name = ?, name_en = ?" in catalog


def test_templates_offer_english_name_inputs_and_protect_display():
    inputs = {
        "clients.html": 'name="name_en"',
        "owners.html": 'name="name_en"',
        "manufacturers.html": 'name="name_en"',
        "buyers.html": 'name="name_en"',
        "work_order_types.html": 'name="name_en"',
        "client_form.html": 'name="name_en"',
        "buyer_form.html": 'name="name_en"',
        "work_order_type_form.html": 'name="name_en"',
    }
    for filename, needle in inputs.items():
        source = (ROOT / "templates" / filename).read_text(encoding="utf-8")
        assert needle in source, filename
    # 展示位有数据边界标记，避免字典翻译。
    for filename in ("clients.html", "owners.html", "manufacturers.html", "buyers.html", "work_order_types.html"):
        source = (ROOT / "templates" / filename).read_text(encoding="utf-8")
        assert "data-i18n-skip translate=\"no\"" in source, filename


def test_frontend_translator_skips_registered_master_data_names():
    script = (
        "global.window={masterDataNames:['宁德时代','高阳']};"
        "const m=require('./static/ui-i18n.js');"
        "const out=[];"
        "for(const s of ['宁德时代','高阳']) out.push(m.translate(s,false)===null);"
        "process.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run(
        ["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True
    )
    assert result.stdout == "[true,true]"


def test_deploy_manifest_registers_migration():
    deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
    assert "upgrade_postgresql_0331.py" in deploy
