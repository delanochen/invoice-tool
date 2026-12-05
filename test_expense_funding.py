"""Expense funding-source end-to-end tests (§8.2–8.5 of the funding spec).

覆盖：混合报销 T1、全公司卡 T2、全员工回归 T3、行校验 T17、
代提交持卡人 D6、个人车油费 D8、旧表单兼容 T19、软提示 T29、uncancel 守卫 T12。
只连 invoice_test；每个测试前由 conftest 恢复快照。
"""
import secrets

import test_expense_on_behalf as fixtures


class ExpenseFundingTest(fixtures.ExpenseOnBehalfTest):
    def setUp(self):
        super().setUp()
        with self.app.app.app_context():
            db = self.app.db()
            self.card = db.execute(
                """insert into corporate_cards
                   (nickname, issuer, last4, holder_user_id, is_active, notes, created_by, created_at, updated_at)
                   values ('Team Card', 'Chase', '1234', ?, true, '', ?, ?, ?)""",
                (self.people['Beneficiary'], self.people['Submitter'], self.app.now(), self.app.now()),
            ).lastrowid
            self.foreign_card = db.execute(
                """insert into corporate_cards
                   (nickname, issuer, last4, holder_user_id, is_active, notes, created_by, created_at, updated_at)
                   values ('Other Card', 'Amex', '5678', ?, true, '', ?, ?, ?)""",
                (self.people['Unrelated'], self.people['Submitter'], self.app.now(), self.app.now()),
            ).lastrowid
            self.inactive_card = db.execute(
                """insert into corporate_cards
                   (nickname, issuer, last4, holder_user_id, is_active, notes, created_by, created_at, updated_at)
                   values ('Retired Card', 'Citi', '9012', ?, false, '', ?, ?, ?)""",
                (self.people['Beneficiary'], self.people['Submitter'], self.app.now(), self.app.now()),
            ).lastrowid
            self.parking_project = db.execute(
                "insert into projects (name,project_type,is_active,created_at) values ('Parking','expense',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.meal_project = db.execute(
                "insert into projects (name,project_type,is_active,created_at) values ('Meals','expense',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.fuel_project = db.execute(
                "insert into projects (name,project_type,is_active,created_at) values ('Fuel','expense',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.financer = db.execute(
                "insert into users (name,email,password_hash,role,is_active,created_at) values ('Financer','financer@test.invalid','unused','finance',1,?)",
                (self.app.now(),),
            ).lastrowid
            self.people['Financer'] = self.financer
            db.commit()

    def funding_form(self, rows, **overrides):
        """rows: [{project, amount, description, funding, card, payee, fuel}]"""
        data = {
            'save_token': secrets.token_urlsafe(24),
            'action': overrides.pop('action', 'submit'),
            'expense_date': '2026-09-01',
            'business_purpose': 'Funding-source test expense',
            'beneficiary_id': str(self.people['Beneficiary']),
            'default_funding_source': 'employee',
        }
        data['project_id'] = [str(row['project']) for row in rows]
        data['item_amount'] = [row['amount'] for row in rows]
        data['item_description'] = [row.get('description', 'item') for row in rows]
        data['item_line_key'] = [f'line-{index}' for index in range(len(rows))]
        data['item_funding_source'] = [row.get('funding', 'employee') for row in rows]
        data['item_card_id'] = [row.get('card', '') for row in rows]
        data['item_external_payee'] = [row.get('payee', '') for row in rows]
        for row in rows:
            if row.get('fuel'):
                data.setdefault('fuel_vehicle_type', []).append(row['fuel'])
            elif 'fuel_vehicle_type' not in data:
                data['fuel_vehicle_type'] = []
            else:
                data['fuel_vehicle_type'].append('')
        data.update(overrides)
        return data

    def create_funding_expense(self, rows, **overrides):
        response = self.http.post(
            f'/service-orders/{self.order}/expenses/new', data=self.funding_form(rows, **overrides)
        )
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:500])
        with self.app.app.app_context():
            row = self.app.db().execute('select * from expenses order by id desc').fetchone()
            self.assertIsNotNone(row, '报销应保存成功')
            return dict(row)

    def create_funding_expense_expect_error(self, rows, message_pattern, **overrides):
        """提交应被行级校验拒绝：跟随重定向并断言 flash 文案，且库里无新增报销。"""
        with self.app.app.app_context():
            before = self.app.db().execute('select count(*) from expenses').fetchone()[0]
        response = self.http.post(
            f'/service-orders/{self.order}/expenses/new',
            data=self.funding_form(rows, **overrides), follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.get_data(as_text=True), message_pattern)
        with self.app.app.app_context():
            after = self.app.db().execute('select count(*) from expenses').fetchone()[0]
        self.assertEqual(before, after, '被拒绝的提交不应产生报销单')

    def approve(self, expense_id, who='Manager'):
        self.login(who)
        return self.http.post(f'/expenses/{expense_id}/approve')

    def live_components(self, payment_id):
        with self.app.app.app_context():
            rows = self.app.db().execute(
                "select amount, source_id from employee_payment_components"
                " where payment_order_id = ? and superseded_at is null",
                (payment_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def payment_row(self, expense_id):
        with self.app.app.app_context():
            row = self.app.db().execute(
                "select * from employee_payment_orders where source_key = ?",
                (f"expense:{expense_id}",),
            ).fetchone()
            return dict(row) if row else None

    # ---- T1：混合 $1000 ------------------------------------------------------
    def test_mixed_expense_creates_single_employee_payment(self):
        expense = self.create_funding_expense([
            {'project': self.meal_project, 'amount': '500', 'description': 'Flights',
             'funding': 'company_card', 'card': str(self.card)},
            {'project': self.project, 'amount': '400', 'description': 'Hotel',
             'funding': 'company_direct', 'payee': 'Some Travel Agency'},
            {'project': self.parking_project, 'amount': '30', 'funding': 'employee'},
            {'project': self.meal_project, 'amount': '70', 'funding': 'employee'},
        ])
        self.assertEqual(expense['status'], 'submitted')
        self.approve(expense['id'])
        with self.app.app.app_context():
            row = dict(self.app.db().execute('select * from expenses where id = ?', (expense['id'],)).fetchone())
            self.assertEqual(round(row['amount'], 2), 1000.00)
            self.assertEqual(round(row['employee_amount'], 2), 100.00)
            self.assertEqual(round(row['company_amount'], 2), 900.00)
            self.assertEqual(row['payout_status'], 'pending')
        payment = self.payment_row(expense['id'])
        self.assertIsNotNone(payment)
        self.assertEqual(round(float(payment['gross_amount']), 2), 100.00)
        self.assertEqual(round(float(payment['net_amount']), 2), 100.00)
        self.assertEqual(round(float(payment['advance_offset']), 2), 0.00)
        with self.app.app.app_context():
            source = self.app.db().execute(
                "select amount from payment_order_sources where payment_order_id = ? and source_type = 'expense'",
                (payment['id'],),
            ).fetchone()
            self.assertEqual(round(float(source['amount']), 2), 100.00)
        components = self.live_components(payment['id'])
        self.assertEqual(len(components), 2)
        self.assertEqual(sum(float(row['amount']) for row in components), 100.00)
        component_sources = {row['source_id'] for row in components}
        with self.app.app.app_context():
            parking_item = self.app.db().execute(
                "select id from expense_items where expense_id = ? and amount = 30",
                (expense['id'],),
            ).fetchone()
            self.assertIn(parking_item['id'], component_sources)

    # ---- T2：全公司卡 --------------------------------------------------------
    def test_all_company_card_creates_no_payment(self):
        expense = self.create_funding_expense([
            {'project': self.meal_project, 'amount': '300', 'funding': 'company_card', 'card': str(self.card)},
            {'project': self.parking_project, 'amount': '60', 'funding': 'company_direct', 'payee': 'Vendor Co'},
        ])
        self.approve(expense['id'])
        with self.app.app.app_context():
            row = dict(self.app.db().execute('select * from expenses where id = ?', (expense['id'],)).fetchone())
            self.assertEqual(row['status'], 'approved')
            self.assertEqual(row['payout_status'], 'not_required')
            self.assertEqual(round(row['employee_amount'], 2), 0.00)
            self.assertEqual(round(row['company_amount'], 2), 360.00)
        self.assertIsNone(self.payment_row(expense['id']))

    # ---- T3：全员工回归 ------------------------------------------------------
    def test_all_employee_expense_matches_legacy_behavior(self):
        expense = self.create_funding_expense([
            {'project': self.project, 'amount': '50', 'funding': 'employee'},
        ])
        response = self.approve(expense['id'])
        self.assertEqual(response.status_code, 302)
        payment = self.payment_row(expense['id'])
        self.assertIsNotNone(payment)
        self.assertEqual(round(float(payment['gross_amount']), 2), 50.00)
        components = self.live_components(payment['id'])
        self.assertEqual(len(components), 1)
        self.assertEqual(sum(float(row['amount']) for row in components), 50.00)

    # ---- T19：旧表单（无新字段）---------------------------------------------
    def test_legacy_form_without_funding_fields_defaults_to_employee(self):
        data = {
            'save_token': secrets.token_urlsafe(24), 'action': 'submit',
            'project_id': str(self.project), 'item_amount': '50',
            'item_description': 'legacy', 'item_line_key': 'line-legacy',
            'expense_date': '2026-09-01', 'business_purpose': 'Legacy form submission',
            'beneficiary_id': str(self.people['Beneficiary']),
        }
        self.login('Submitter')
        response = self.http.post(f'/service-orders/{self.order}/expenses/new', data=data)
        self.assertEqual(response.status_code, 302)
        with self.app.app.app_context():
            expense = dict(self.app.db().execute('select * from expenses order by id desc').fetchone())
            item = dict(self.app.db().execute(
                'select * from expense_items where expense_id = ?', (expense['id'],)
            ).fetchone())
        self.assertEqual(item['funding_source'], 'employee')
        self.assertIsNone(item['corporate_card_id'])

    # ---- T17：行级校验 -------------------------------------------------------
    def test_company_card_line_requires_card(self):
        self.create_funding_expense_expect_error(
            [{'project': self.meal_project, 'amount': '10', 'funding': 'company_card'}],
            '必须选择一张公司卡',
        )

    def test_employee_line_rejects_card_and_payee(self):
        self.create_funding_expense_expect_error(
            [{'project': self.meal_project, 'amount': '10', 'funding': 'employee',
              'card': str(self.card)}],
            '不能关联公司卡',
        )

    def test_company_direct_requires_payee(self):
        self.create_funding_expense_expect_error(
            [{'project': self.meal_project, 'amount': '10', 'funding': 'company_direct'}],
            '必须填写付款对象',
        )

    def test_inactive_card_rejected(self):
        self.create_funding_expense_expect_error(
            [{'project': self.meal_project, 'amount': '10',
              'funding': 'company_card', 'card': str(self.inactive_card)}],
            '已停用',
        )

    # ---- D6：持有人规则 ------------------------------------------------------
    def test_employee_cannot_use_foreign_card_but_manager_and_finance_can(self):
        self.create_funding_expense_expect_error(
            [{'project': self.meal_project, 'amount': '10',
              'funding': 'company_card', 'card': str(self.foreign_card)}],
            '持有人',
        )
        for delegate in ('Manager', 'Financer'):
            with self.subTest(delegate=delegate):
                self.login(delegate)
                with self.app.app.app_context():
                    before = self.app.db().execute('select count(*) from expenses').fetchone()[0]
                rows = [{'project': self.meal_project, 'amount': '10',
                         'description': f'D6 delegate {delegate}',
                         'funding': 'company_card', 'card': str(self.foreign_card)}]
                expense = self.create_funding_expense(rows)
                with self.app.app.app_context():
                    after = self.app.db().execute('select count(*) from expenses').fetchone()[0]
                self.assertEqual(after, before + 1, f'{delegate} 的提交应真实新增报销单')
                self.assertEqual(expense['status'], 'submitted')
                self.assertEqual(expense['beneficiary_id'], self.people['Beneficiary'])
                with self.app.app.app_context():
                    item = self.app.db().execute(
                        'select description from expense_items where expense_id = ?',
                        (expense['id'],),
                    ).fetchone()
                self.assertEqual(item['description'], f'D6 delegate {delegate}')

    # ---- D8：个人车油费 ------------------------------------------------------
    def test_personal_fuel_rejects_company_card(self):
        self.create_funding_expense_expect_error(
            [{'project': self.fuel_project, 'amount': '10', 'fuel': 'personal',
              'funding': 'company_card', 'card': str(self.card)}],
            '个人车油费',
        )
        expense = self.create_funding_expense([
            {'project': self.fuel_project, 'amount': '10', 'fuel': 'rental',
             'funding': 'company_card', 'card': str(self.card)},
        ])
        self.assertEqual(expense['status'], 'submitted')

    # ---- T12：uncancel 守卫 --------------------------------------------------
    def test_uncancel_blocked_after_source_cancelled(self):
        expense = self.create_funding_expense([
            {'project': self.project, 'amount': '50', 'funding': 'employee'},
        ])
        self.approve(expense['id'])
        payment = self.payment_row(expense['id'])
        self.login('Manager')
        # 作废报销（会连带取消未发放 ER）
        self.http.post(f'/expenses/{expense["id"]}/cancel', data={'cancel_reason': 'funding test'})
        with self.app.app.app_context():
            status = self.app.db().execute(
                "select status from employee_payment_orders where id = ?", (payment['id'],)
            ).fetchone()[0]
        self.assertEqual(status, 'cancelled')
        response = self.http.post(
            f'/employee-payments/{payment["id"]}/transition', data={'action': 'uncancel'}
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app.app_context():
            status = self.app.db().execute(
                "select status from employee_payment_orders where id = ?", (payment['id'],)
            ).fetchone()[0]
        self.assertEqual(status, 'cancelled')

    # ---- T29：软提示 --------------------------------------------------------
    def test_same_order_amount_category_soft_hint_on_detail(self):
        expense = self.create_funding_expense([
            {'project': self.project, 'amount': '50', 'funding': 'employee'},
        ])
        self.approve(expense['id'])
        second = self.create_funding_expense([
            {'project': self.project, 'amount': '50', 'funding': 'employee'},
        ])
        self.login('Manager')
        page = self.http.get(f'/expenses/{second["id"]}')
        self.assertIn('疑似重复提示', page.get_data(as_text=True))
