"""非工单报销（standalone expense）端到端测试。

覆盖口径：
- 创建：/expenses/new 不选工单，service_order_id 为空；
- 归属：有报销创建权限的员工只能给自己提，admin/manager/finance 可代提（创建 + 编辑）；
- 可见性：无关员工看不到别人的非工单报销；
- 成本：非工单费用不进工单成本 / 客户结算；
- 金额：混合资金来源 $80 员工垫付 + $120 公司卡 = 整单 200、员工应付 80；
- 幂等：重置流程后重提不重复生成付款单；
- 全流程：审核通过 → 生成付款单 → 待付款 → 发放。
"""
import secrets

import profitability
import test_expense_on_behalf as fixtures


class StandaloneExpenseTest(fixtures.ExpenseOnBehalfTest):
    def setUp(self):
        super().setUp()
        with self.app.app.app_context():
            db = self.app.db()
            self.card = db.execute(
                """insert into corporate_cards
                   (nickname, issuer, last4, holder_user_id, is_active, notes, created_by, created_at, updated_at)
                   values ('Team Card', 'Chase', '1234', ?, true, '', ?, ?, ?)""",
                (self.people['Submitter'], self.people['Submitter'], self.app.now(), self.app.now()),
            ).lastrowid
            self.meal_project = db.execute(
                "insert into projects (name,project_type,is_active,created_at) values ('Meals','expense',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.people['Financer'] = db.execute(
                "insert into users (name,email,password_hash,role,is_active,created_at)"
                " values ('Financer','financer@test.invalid','unused','finance',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.people['Admin'] = db.execute(
                "insert into users (name,email,password_hash,role,is_active,created_at)"
                " values ('Admin','admin@test.invalid','unused','admin',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.bank_account = db.execute(
                """insert into bank_accounts (account_name, bank_name, account_type, currency,
                   last_four, opening_balance, is_active, created_by, created_at, updated_at)
                   values ('Operating','Test Bank','checking','USD','1234',0,1,?,?,?)""",
                (self.people['Admin'], self.app.now(), self.app.now()),
            ).lastrowid
            db.commit()

    def funding_form(self, rows, **overrides):
        """rows: [{project, amount, description, funding, card}]，与资金来源测试同一结构。"""
        data = {
            'save_token': secrets.token_urlsafe(24),
            'action': overrides.pop('action', 'submit'),
            'expense_date': '2026-09-01',
            'business_purpose': 'Standalone expense test',
            'default_funding_source': 'employee',
        }
        data['project_id'] = [str(row['project']) for row in rows]
        data['item_amount'] = [row['amount'] for row in rows]
        data['item_description'] = [row.get('description', 'item') for row in rows]
        data['item_line_key'] = [f'line-{index}' for index in range(len(rows))]
        data['item_funding_source'] = [row.get('funding', 'employee') for row in rows]
        data['item_card_id'] = [row.get('card', '') for row in rows]
        data['item_external_payee'] = [row.get('payee', '') for row in rows]
        data['beneficiary_id'] = str(self.people['Submitter'])
        data.update(overrides)
        return data

    # ---- helpers ---------------------------------------------------------
    def post_standalone(self, rows, **overrides):
        overrides.setdefault('beneficiary_id', str(self.people['Submitter']))
        return self.http.post('/expenses/new', data=self.funding_form(rows, **overrides))

    def create_standalone(self, rows, **overrides):
        response = self.post_standalone(rows, **overrides)
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:500])
        with self.app.app.app_context():
            row = self.app.db().execute(
                'select * from expenses order by id desc'
            ).fetchone()
            self.assertIsNotNone(row, '非工单报销应保存成功')
            return dict(row)

    def latest_payment(self, expense_id):
        with self.app.app.app_context():
            row = self.app.db().execute(
                'select * from employee_payment_orders where source_key = ?',
                (f'expense:{expense_id}',),
            ).fetchone()
            return dict(row) if row else None

    def payment_count(self, expense_id):
        with self.app.app.app_context():
            return self.app.db().execute(
                'select count(*) from employee_payment_orders where source_key = ?',
                (f'expense:{expense_id}',),
            ).fetchone()[0]

    # ---- 1. 创建与列表 ------------------------------------------------
    def test_create_without_order_and_listed_everywhere(self):
        expense = self.create_standalone([
            {'project': self.meal_project, 'amount': '35', 'description': 'Office supplies'},
        ])
        self.assertIsNone(expense['service_order_id'])
        self.assertEqual(expense['status'], 'submitted')

        processing = self.http.get('/expense-processing')
        self.assertEqual(processing.status_code, 200)
        page = processing.get_data(as_text=True)
        self.assertIn(expense['expense_number'], page)
        self.assertIn('非工单', page)

        report = self.http.get('/reports/expenses')
        self.assertEqual(report.status_code, 200)
        self.assertIn(expense['expense_number'], report.get_data(as_text=True))

        detail = self.http.get(f'/expenses/{expense["id"]}')
        self.assertEqual(detail.status_code, 200)
        self.assertIn('非工单费用', detail.get_data(as_text=True))

        form = self.http.get('/expenses/new')
        self.assertEqual(form.status_code, 200)
        self.assertIn('非工单费用', form.get_data(as_text=True))

    def test_default_funding_report_includes_standalone(self):
        expense = self.create_standalone([
            {'project': self.meal_project, 'amount': '40', 'description': 'Subscription'},
        ])
        self.login('Manager')
        self.assertEqual(self.http.post(f'/expenses/{expense["id"]}/approve').status_code, 302)
        self.login('Financer')
        report = self.http.get('/reports/expense-funding')
        self.assertEqual(report.status_code, 200)
        self.assertIn(expense['expense_number'], report.get_data(as_text=True))

    # ---- 2. 归属与越权 ------------------------------------------------
    def test_employee_cannot_submit_for_others(self):
        with self.app.app.app_context():
            before = self.app.db().execute('select count(*) from expenses').fetchone()[0]
        response = self.http.post('/expenses/new', data=self.funding_form(
            [{'project': self.meal_project, 'amount': '20'}],
            beneficiary_id=str(self.people['Beneficiary']),
        ), follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('只有管理员、经理或财务', response.get_data(as_text=True))
        with self.app.app.app_context():
            after = self.app.db().execute('select count(*) from expenses').fetchone()[0]
        self.assertEqual(before, after, '越权代提不应产生报销单')

    def test_employee_form_only_offers_self(self):
        page = self.http.get('/expenses/new').get_data(as_text=True)
        self.assertIn(f'value="{self.people["Submitter"]}" selected', page)
        self.assertNotIn(f'value="{self.people["Beneficiary"]}"', page)

    def test_manager_can_submit_for_others(self):
        self.login('Manager')
        expense = self.create_standalone(
            [{'project': self.meal_project, 'amount': '25'}],
            beneficiary_id=str(self.people['Beneficiary']),
        )
        self.assertIsNone(expense['service_order_id'])
        self.assertEqual(expense['beneficiary_id'], self.people['Beneficiary'])
        self.assertEqual(expense['created_by'], self.people['Manager'])

    def test_employee_cannot_edit_standalone_to_other_beneficiary(self):
        expense = self.create_standalone(
            [{'project': self.meal_project, 'amount': '30'}], action='save'
        )
        response = self.http.post(f'/expenses/{expense["id"]}/edit', data=self.funding_form(
            [{'project': self.meal_project, 'amount': '30'}],
            beneficiary_id=str(self.people['Beneficiary']),
        ), follow_redirects=True)
        body = response.get_data(as_text=True)
        self.assertIn('只有管理员、经理或财务', body, body[:800])
        with self.app.app.app_context():
            row = self.app.db().execute('select beneficiary_id from expenses where id = ?', (expense['id'],)).fetchone()
        self.assertEqual(row['beneficiary_id'], self.people['Submitter'], '被拒绝的编辑不能改归属')

    def test_unrelated_employee_cannot_view_standalone(self):
        expense = self.create_standalone([{'project': self.meal_project, 'amount': '30'}])
        self.login('Unrelated')
        self.assertEqual(self.http.get(f'/expenses/{expense["id"]}').status_code, 403)
        for url in ('/reports/expenses', '/expense-processing'):
            page = self.http.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn(expense['expense_number'], page.get_data(as_text=True))

    # ---- 3. 成本与结算 ------------------------------------------------
    def test_standalone_absent_from_order_cost_and_settlement(self):
        expense = self.create_standalone([{'project': self.meal_project, 'amount': '90'}])
        self.login('Manager')
        self.assertEqual(self.http.post(f'/expenses/{expense["id"]}/approve').status_code, 302)
        with self.app.app.app_context():
            linked = self.app.db().execute(
                'select count(*) from expenses where service_order_id = ?', (self.order,)
            ).fetchone()[0]
            self.assertEqual(linked, 0, '非工单报销不该挂到任何工单')
            rows = self.app.merge_approved_expenses_into_customer_reimbursement([], self.order)
            self.assertEqual(rows, [], '非工单费用不能进客户结算')
            lines = profitability.build_profit_lines(
                vars(self.app), '2026-09-01', '2026-09-30', self.order
            )
            self.assertEqual(
                [line for line in lines if line.get('source_id') == expense['id']], [],
                '非工单费用不能进工单毛利',
            )

    # ---- 4. 混合资金来源 + 退回重提 + 发放 ----------------------------
    def test_mixed_funding_80_120_then_reset_resubmit_and_pay(self):
        expense = self.create_standalone([
            {'project': self.meal_project, 'amount': '80', 'description': 'Employee paid', 'funding': 'employee'},
            {'project': self.project, 'amount': '120', 'description': 'Card paid',
             'funding': 'company_card', 'card': str(self.card)},
        ])
        with self.app.app.app_context():
            row = dict(self.app.db().execute('select * from expenses where id = ?', (expense['id'],)).fetchone())
        self.assertEqual(round(row['amount'], 2), 200.00)
        self.assertEqual(round(row['employee_amount'], 2), 80.00)
        self.assertEqual(round(row['company_amount'], 2), 120.00)

        self.login('Manager')
        self.assertEqual(self.http.post(f'/expenses/{expense["id"]}/approve').status_code, 302)
        payment = self.latest_payment(expense['id'])
        self.assertIsNotNone(payment)
        self.assertEqual(round(float(payment['gross_amount']), 2), 80.00)
        self.assertEqual(round(float(payment['net_amount']), 2), 80.00)
        # 审核通过只是生成 ER 草稿，财务还要 submit → approve → ready 才进待付款。
        self.assertEqual(payment['status'], 'draft')
        with self.app.app.app_context():
            payout = self.app.db().execute('select payout_status from expenses where id = ?', (expense['id'],)).fetchone()[0]
        self.assertEqual(payout, 'pending')

        # 重置流程 → 报销回到待审核、付款单被取消；再审核通过只能复用同一张付款单。
        self.login('Admin')
        self.http.post('/expense-processing/action', data={'expense_id': expense['id'], 'action': 'reset_workflow'})
        self.assertEqual(self.latest_payment(expense['id'])['status'], 'cancelled')

        self.login('Submitter')
        self.http.post(f'/expenses/{expense["id"]}/edit', data=self.funding_form([
            {'project': self.meal_project, 'amount': '80', 'description': 'Employee paid', 'funding': 'employee'},
            {'project': self.project, 'amount': '120', 'description': 'Card paid',
             'funding': 'company_card', 'card': str(self.card)},
        ], beneficiary_id=str(self.people['Submitter'])))
        self.login('Manager')
        self.assertEqual(self.http.post(f'/expenses/{expense["id"]}/approve').status_code, 302)

        self.assertEqual(self.payment_count(expense['id']), 1, '重提后不能重复生成付款单')
        reopened = self.latest_payment(expense['id'])
        self.assertEqual(reopened['id'], payment['id'])
        self.assertEqual(round(float(reopened['gross_amount']), 2), 80.00)

        # 财务复核付款单：submit → approve → ready，进入待付款。
        self.login('Financer')
        for action in ('submit', 'approve', 'ready'):
            self.http.post(f'/employee-payments/{reopened["id"]}/transition', data={'action': action})
            reopened = self.latest_payment(expense['id'])
            self.assertEqual(self.payment_count(expense['id']), 1)
        self.assertEqual(reopened['status'], 'pending_payment')

        # 发放：待付款 → 已付款，报销回写已付款，员工应付仍是 80。
        self.http.post(
            f'/employee-payments/{reopened["id"]}/transition',
            data={'action': 'mark_paid', 'bank_account_id': str(self.bank_account), 'payment_method': 'ach'},
        )
        paid = self.latest_payment(expense['id'])
        self.assertEqual(paid['status'], 'paid')
        with self.app.app.app_context():
            final = dict(self.app.db().execute('select * from expenses where id = ?', (expense['id'],)).fetchone())
        self.assertEqual(final['payout_status'], 'paid')
        self.assertEqual(round(final['employee_amount'], 2), 80.00)
        self.assertEqual(round(final['company_amount'], 2), 120.00)
        self.assertEqual(self.payment_count(expense['id']), 1)

    def test_returned_standalone_resubmits_without_extra_payment(self):
        expense = self.create_standalone([{'project': self.meal_project, 'amount': '55'}])
        self.login('Manager')
        self.http.post(f'/expenses/{expense["id"]}/return', data={'return_reason': 'Need receipt'})
        with self.app.app.app_context():
            self.assertEqual(
                self.app.db().execute('select status from expenses where id = ?', (expense['id'],)).fetchone()[0],
                'returned',
            )
        self.login('Submitter')
        self.http.post(f'/expenses/{expense["id"]}/edit', data=self.funding_form(
            [{'project': self.meal_project, 'amount': '55', 'description': 'Receipt attached'}],
            beneficiary_id=str(self.people['Submitter']),
        ))
        self.login('Manager')
        self.assertEqual(self.http.post(f'/expenses/{expense["id"]}/approve').status_code, 302)
        self.assertEqual(self.payment_count(expense['id']), 1)
        self.assertEqual(round(float(self.latest_payment(expense['id'])['gross_amount']), 2), 55.00)

    def test_standalone_components_require_tax_review(self):
        """税务口径：非工单报销按 tax_review_required 进复核，不自动算 accountable。"""
        expense = self.create_standalone([{'project': self.meal_project, 'amount': '60'}])
        self.login('Manager')
        self.http.post(f'/expenses/{expense["id"]}/approve')
        payment = self.latest_payment(expense['id'])
        with self.app.app.app_context():
            row = self.app.db().execute(
                "select tax_category, substantiated from employee_payment_components"
                " where payment_order_id = ? and superseded_at is null",
                (payment['id'],),
            ).fetchone()
            self.assertEqual(row['tax_category'], 'tax_review_required')
            order = self.app.db().execute(
                'select tax_review_required_total from employee_payment_orders where id = ?', (payment['id'],)
            ).fetchone()
        self.assertEqual(round(float(order['tax_review_required_total']), 2), 60.00)