"""Expense parsing and retained settlement-reference behavior."""
import ast
import inspect
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

import app as module

NAMES = ('expense_defaults','expense_items','expense_items_from_form','save_expense_items')


class ExpenseFormsContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = subprocess.check_output(['git','show','1ee793d:app.py'],cwd=Path(__file__).parent,text=True,encoding='utf-8')
        nodes = [n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in NAMES]
        cls.reference = dict(vars(module))
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'baseline-expense-forms.py','exec'),cls.reference)

    def test_signatures_preserved(self):
        for name in NAMES:
            self.assertEqual(inspect.signature(getattr(module,name)),inspect.signature(self.reference[name]))

    def test_parser_valid_invalid_and_fuel_choices_match_baseline(self):
        for amount in ('0','-1','bad','1','12.34'):
            for fuel in ('','personal','rental','invalid'):
                outcomes = []
                for function in (module.expense_items_from_form,self.reference['expense_items_from_form']):
                    database = Mock()
                    database.execute.return_value.fetchone.return_value = {'id':7,'name':'Fuel'}
                    with module.app.test_request_context('/',method='POST',data={'project_id':'7','item_amount':amount,'item_line_key':'retained','fuel_vehicle_type':fuel}):
                        with patch.object(module,'db',return_value=database), patch.object(module,'is_fuel_project_name',return_value=True), patch.dict(self.reference,db=lambda:database,is_fuel_project_name=lambda _:True):
                            try:
                                outcomes.append(('value',function(12)))
                            except ValueError as error:
                                outcomes.append(('error',str(error)))
                # 0.1.627 起解析结果带资金来源三字段；0.1.622 基线无新列。
                # 校验/错误行为与基线一致；成功时逐字段比基线键，另断言新键默认值。
                kinds = [outcome[0] for outcome in outcomes]
                self.assertEqual(kinds[0],kinds[1],(amount,fuel))
                if kinds[0] == 'error':
                    self.assertEqual(outcomes[0][1],outcomes[1][1],(amount,fuel))
                else:
                    current,original = outcomes[0][1],outcomes[1][1]
                    for key,value in original[0].items():
                        self.assertEqual(current[0][key],value,(amount,fuel,key))
                    self.assertEqual(current[0]['funding_source'],'employee')
                    self.assertIsNone(current[0]['corporate_card_id'])
                    self.assertEqual(current[0]['external_payee'],'')

    def test_parser_aligns_positional_funding_fields(self):
        # 每行三字段按位置对齐；缺字段/长度不一致必须报错防止错位配卡（§5.3.1）。
        database = Mock()
        database.execute.return_value.fetchone.return_value = {'id':7,'name':'Fuel'}
        data = {
            'project_id':['7','','7'],
            'item_amount':['5','6','7'],
            'item_line_key':['a','b','c'],
            'item_funding_source':['company_card','employee','company_direct'],
            'item_card_id':['3','',''],
            'item_external_payee':['','' ,'某某旅行社'],
        }
        with module.app.test_request_context('/',method='POST',data=data):
            with patch.object(module,'db',return_value=database), patch.object(module,'is_fuel_project_name',return_value=False):
                rows = module.expense_items_from_form(12)
        # 空行（project_id 空）按既有规则跳过，但其占位字段仍参与位置对齐。
        self.assertEqual([row['funding_source'] for row in rows],['company_card','company_direct'])
        self.assertEqual(rows[0]['corporate_card_id'],3)
        self.assertEqual(rows[1]['external_payee'],'某某旅行社')
        mismatched = dict(data)
        mismatched['item_card_id'] = ['3']
        with module.app.test_request_context('/',method='POST',data=mismatched):
            with patch.object(module,'db',return_value=database), patch.object(module,'is_fuel_project_name',return_value=False):
                with self.assertRaisesRegex(ValueError,'明细行数据不完整'):
                    module.expense_items_from_form(12)

    def save(self,function,items,linked=False):
        database = Mock()
        database.execute.return_value.fetchall.return_value = [{'id':81,'line_key':'keep','project':'Fuel'}]
        database.execute.return_value.fetchone.return_value = {'linked':1} if linked else None
        with patch.object(module,'db',return_value=database), patch.object(module,'get_expense_attachments',return_value=[]), patch.dict(self.reference,db=lambda:database,get_expense_attachments=lambda _:[]):
            function(12,items)
        return database

    def test_retained_row_updated_in_place_preserving_settlement_reference(self):
        item = dict(line_key='keep',project={'id':7,'name':'Fuel'},amount=20,description='receipt',fuel_vehicle_type='personal',sort_order=0,
                    funding_source='employee',corporate_card_id=None,external_payee='')
        current = self.save(module.save_expense_items,[item])
        original = self.save(self.reference['save_expense_items'],[item])
        # 0.1.627 起 UPDATE/INSERT 语句新增资金来源三列，SQL 与基线不再逐字一致；
        # 保留基线意图：仅就地 UPDATE，不重建行，保留结算引用。
        self.assertEqual(len(current.execute.call_args_list),len(original.execute.call_args_list))
        writes = [(call.args[0].strip().lower(),call.args[1]) for call in current.execute.call_args_list if call.args[0].strip().lower().startswith(('update','delete','insert'))]
        self.assertEqual(len(writes),1)
        self.assertTrue(writes[0][0].startswith('update expense_items'))
        self.assertIn('funding_source = ?',writes[0][0])
        self.assertIn('corporate_card_id = ?',writes[0][0])
        self.assertIn('external_payee = ?',writes[0][0])
        self.assertEqual(writes[0][1][-1],81)

    def test_linked_row_removal_rejected_before_writes(self):
        for function in (module.save_expense_items,self.reference['save_expense_items']):
            with self.assertRaisesRegex(ValueError,'已被客户结算引用'):
                self.save(function,[],linked=True)
