import json
from decimal import Decimal
from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone

from .models import (
    Category,
    PaymentMethod,
    Expense,
    MonthlyBudget,
    RecurringTemplate,
    Account,
    AccountTransfer,
    UserProfile
)
from .services import (
    format_inr,
    format_inr_compact,
    get_dashboard_analytics,
    generate_recurring_expenses,
    copy_budgets_from_previous_month,
    export_transactions_csv,
    parse_and_categorize_statement,
    suggest_category_for_merchant,
    calculate_account_balance,
    get_credit_card_cycle_summary,
    get_all_account_balances,
    get_net_liquidity_summary,
    reset_month_data,
    reset_account_data,
    generate_backup_data,
    get_month_date_range,
    get_active_cycle_for_date,
    get_user_notifications,
    get_account_passbook,
    get_comprehensive_analytics,
)
from django.contrib.auth.models import User


class IndianCurrencyFormattingTests(TestCase):
    """Verifies Indian Numbering System formatting (lakhs, crores, negatives, decimals)."""

    def test_inr_formatting_standard_cases(self):
        # Hundreds and thousands
        self.assertEqual(format_inr(500), "₹500.00")
        self.assertEqual(format_inr(1000), "₹1,000.00")
        self.assertEqual(format_inr(9999), "₹9,999.00")

        # Lakhs (₹1,25,450.00)
        self.assertEqual(format_inr(Decimal('125450.00')), "₹1,25,450.00")
        self.assertEqual(format_inr(500000), "₹5,00,000.00")

        # Ten Lakhs and Crores
        self.assertEqual(format_inr(Decimal('1234567.89')), "₹12,34,567.89")
        self.assertEqual(format_inr(Decimal('10000000.00')), "₹1,00,00,000.00")
        self.assertEqual(format_inr(Decimal('123456789.50')), "₹12,34,56,789.50")

    def test_inr_formatting_zero_and_negatives(self):
        self.assertEqual(format_inr(0), "₹0.00")
        self.assertEqual(format_inr(Decimal('0.00')), "₹0.00")
        self.assertEqual(format_inr(-45000), "-₹45,000.00")
        self.assertEqual(format_inr(Decimal('-125000.50')), "-₹1,25,000.50")

    def test_inr_raw_and_compact(self):
        self.assertEqual(format_inr(125450, include_symbol=False), "1,25,450.00")
        self.assertEqual(format_inr_compact(150000), "₹1.50 L")
        self.assertEqual(format_inr_compact(10000000), "₹1.00 Cr")
        self.assertEqual(format_inr_compact(8500), "₹8.5 K")


class AnalyticsAndBudgetMathTests(TestCase):
    """Verifies consumption vs savings separation, safe-to-spend math, and budget alerts."""

    def setUp(self):
        self.cat_food = Category.objects.create(
            name="Food & Dining", type=Category.TYPE_EXPENSE, color="#F59E0B"
        )
        self.cat_housing = Category.objects.create(
            name="Housing & Utilities", type=Category.TYPE_EXPENSE, color="#3B82F6"
        )
        self.cat_savings = Category.objects.create(
            name="Savings & Investments", type=Category.TYPE_SAVINGS, color="#10B981"
        )
        self.pm_upi = PaymentMethod.objects.create(name="UPI", icon="smartphone")

    def test_dashboard_analytics_consumption_vs_savings(self):
        target_date = date(2026, 11, 15)

        # 2 Consumption expenses (Total = ₹35,000)
        Expense.objects.create(
            title="Rent", amount=Decimal('30000.00'), category=self.cat_housing,
            payment_method=self.pm_upi, date=target_date
        )
        Expense.objects.create(
            title="Groceries", amount=Decimal('5000.00'), category=self.cat_food,
            payment_method=self.pm_upi, date=target_date
        )

        # 1 Savings expense (Total = ₹20,000) - Should NOT count against consumption budget
        Expense.objects.create(
            title="Mutual Fund SIP", amount=Decimal('20000.00'), category=self.cat_savings,
            payment_method=self.pm_upi, date=target_date
        )

        # Set Monthly Budget: ₹50,000 overall limit
        MonthlyBudget.objects.create(
            year=2026, month=11, category=None, limit_amount=Decimal('50000.00')
        )

        analytics = get_dashboard_analytics(2026, 11)

        self.assertEqual(analytics['consumption_spend'], Decimal('35000.00'))
        self.assertEqual(analytics['savings_total'], Decimal('20000.00'))
        self.assertEqual(analytics['total_outflow'], Decimal('55000.00'))
        self.assertEqual(analytics['budget_limit'], Decimal('50000.00'))
        self.assertEqual(analytics['remaining_budget'], Decimal('15000.00'))
        self.assertEqual(analytics['budget_utilization_pct'], 70.0)
        self.assertEqual(analytics['top_spending_category']['name'], "Housing & Utilities")


class RecurringBillsEngineTests(TestCase):
    """Verifies that recurring expenses are created idempotently without duplicate entries."""

    def setUp(self):
        self.cat = Category.objects.create(name="Subscriptions", type=Category.TYPE_EXPENSE)
        self.pm = PaymentMethod.objects.create(name="Credit Card", icon="credit-card")
        self.tpl1 = RecurringTemplate.objects.create(
            title="Netflix Premium", amount=Decimal('649.00'), category=self.cat,
            payment_method=self.pm, day_of_month=10, is_active=True
        )
        self.tpl2 = RecurringTemplate.objects.create(
            title="Spotify Family", amount=Decimal('199.00'), category=self.cat,
            payment_method=self.pm, day_of_month=15, is_active=True
        )

    def test_idempotent_generation(self):
        # First run creates 2 expenses
        count1 = generate_recurring_expenses(2026, 11)
        self.assertEqual(count1, 2)
        self.assertEqual(Expense.objects.filter(is_recurring=True).count(), 2)

        # Refresh templates
        self.tpl1.refresh_from_db()
        self.assertEqual(self.tpl1.last_generated_month, "2026-11")

        # Second run for same month should be a no-op (0 created)
        count2 = generate_recurring_expenses(2026, 11)
        self.assertEqual(count2, 0)
        self.assertEqual(Expense.objects.filter(is_recurring=True).count(), 2)

        # Different month generates again
        count3 = generate_recurring_expenses(2026, 12)
        self.assertEqual(count3, 2)
        self.assertEqual(Expense.objects.filter(is_recurring=True).count(), 4)


class BudgetCloningTests(TestCase):
    """Verifies 1-click clone of previous month's budgets."""

    def test_copy_budgets_from_previous_month(self):
        cat = Category.objects.create(name="Dining", type=Category.TYPE_EXPENSE)
        
        # Create budgets in October 2026
        MonthlyBudget.objects.create(year=2026, month=10, category=None, limit_amount=Decimal('80000.00'))
        MonthlyBudget.objects.create(year=2026, month=10, category=cat, limit_amount=Decimal('15000.00'))

        # Copy to November 2026
        copied = copy_budgets_from_previous_month(2026, 11)
        self.assertEqual(copied, 2)

        nov_overall = MonthlyBudget.objects.get(year=2026, month=11, category=None)
        self.assertEqual(nov_overall.limit_amount, Decimal('80000.00'))

        nov_cat = MonthlyBudget.objects.get(year=2026, month=11, category=cat)
        self.assertEqual(nov_cat.limit_amount, Decimal('15000.00'))


class CSVStatementParserAndExportTests(TestCase):
    """Tests CSV export formatting and statement statement auto-categorization."""

    def setUp(self):
        self.cat_food = Category.objects.create(name="Food & Dining", type=Category.TYPE_EXPENSE)
        self.cat_travel = Category.objects.create(name="Transport & Commute", type=Category.TYPE_EXPENSE)
        self.cat_savings = Category.objects.create(name="Savings & Investments", type=Category.TYPE_SAVINGS)
        self.pm_upi = PaymentMethod.objects.create(name="UPI", icon="smartphone")

    def test_auto_suggest_categories(self):
        # Swiggy / Zomato -> Food & Dining
        cat_swiggy = suggest_category_for_merchant("SWIGGY BANGALORE IN")
        self.assertEqual(cat_swiggy, self.cat_food)

        # Uber / Shell -> Transport
        cat_uber = suggest_category_for_merchant("UBER INDIA RIDES MUMBAI")
        self.assertEqual(cat_uber, self.cat_travel)

        # Zerodha / Groww -> Savings
        cat_zerodha = suggest_category_for_merchant("ACH DR/ ZERODHA BROKING")
        self.assertEqual(cat_zerodha, self.cat_savings)

    def test_csv_statement_parsing(self):
        statement_csv = """Date,Narration,Amount\n2026-11-01,Swiggy Order 123,450.00\n2026-11-02,Shell Petrol BTM,2500.00\n2026-11-05,Zerodha MF SIP,10000.00\n"""
        parsed = parse_and_categorize_statement(statement_csv)

        self.assertEqual(len(parsed), 3)
        self.assertEqual(parsed[0]['title'], "Swiggy Order 123")
        self.assertEqual(parsed[0]['amount'], Decimal('450.00'))
        self.assertEqual(parsed[0]['suggested_category'], self.cat_food)

        self.assertEqual(parsed[1]['title'], "Shell Petrol BTM")
        self.assertEqual(parsed[1]['amount'], Decimal('2500.00'))
        self.assertEqual(parsed[1]['suggested_category'], self.cat_travel)

    def test_csv_export(self):
        Expense.objects.create(
            title="Lunch at Cafe", amount=Decimal('350.00'), category=self.cat_food,
            payment_method=self.pm_upi, date=date(2026, 11, 10), tags="#lunch"
        )
        csv_str = export_transactions_csv(Expense.objects.all())
        self.assertTrue(csv_str.startswith('\ufeff'))  # UTF-8 BOM
        self.assertIn("Lunch at Cafe", csv_str)
        self.assertIn("350.00", csv_str)
        self.assertIn("Food & Dining", csv_str)


class ViewEndpointsIntegrationTests(TestCase):
    """Verifies that all views render with status code 200 and proper data for authenticated users."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='viewtester', password='TestPassword123!')
        self.client.force_login(self.user)
        self.cat = Category.objects.create(user=self.user, name="Food", type=Category.TYPE_EXPENSE)
        self.pm = PaymentMethod.objects.create(user=self.user, name="UPI")
        self.exp = Expense.objects.create(
            user=self.user,
            title="Test Expense", amount=Decimal('100.00'),
            category=self.cat, payment_method=self.pm, date=timezone.localdate()
        )

    def test_dashboard_view_200(self):
        response = self.client.get(reverse('tracker:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PaisaFlow")
        self.assertContains(response, "Monthly Financial Overview")

    def test_transactions_view_200(self):
        response = self.client.get(reverse('tracker:transactions'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Transactions Ledger")
        self.assertContains(response, "Test Expense")

    def test_budgets_view_200(self):
        response = self.client.get(reverse('tracker:budgets'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Monthly Budget Planner")

    def test_recurring_view_200(self):
        response = self.client.get(reverse('tracker:recurring'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recurring Bills & Subscriptions")

    def test_categories_view_200(self):
        response = self.client.get(reverse('tracker:categories'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Categories & Payment Methods")

    def test_import_export_view_200(self):
        response = self.client.get(reverse('tracker:import_export'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Data Portability")

    def test_csv_export_endpoint(self):
        response = self.client.get(reverse('tracker:csv_export'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn("attachment; filename=", response['Content-Disposition'])

    def test_expense_create_via_post(self):
        post_data = {
            'title': 'New Dinner',
            'amount': '850.00',
            'category': self.cat.id,
            'payment_method': self.pm.id,
            'date': timezone.localdate().strftime('%Y-%m-%d'),
            'tags': '#dinner'
        }
        response = self.client.post(reverse('tracker:expense_create'), data=post_data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Expense.objects.filter(title='New Dinner').exists())

    def test_recurring_create_edit_toggle_delete(self):
        # 1. Create recurring template via POST
        create_data = {
            'title': 'Broadband Fiber',
            'amount': '1299.00',
            'category': self.cat.id,
            'payment_method': self.pm.id,
            'day_of_month': 12,
            'is_active': True
        }
        res_create = self.client.post(reverse('tracker:recurring') + '?year=2026&month=12', data=create_data)
        self.assertEqual(res_create.status_code, 302)
        tpl = RecurringTemplate.objects.get(title='Broadband Fiber')
        self.assertEqual(tpl.amount, Decimal('1299.00'))

        # 2. Get template JSON via edit endpoint
        res_get_json = self.client.get(reverse('tracker:recurring_edit', args=[tpl.id]))
        self.assertEqual(res_get_json.status_code, 200)
        json_data = res_get_json.json()
        self.assertEqual(json_data['title'], 'Broadband Fiber')

        # 3. Edit template via POST
        edit_data = {
            'title': 'Broadband Fiber 500Mbps',
            'amount': '1499.00',
            'category': self.cat.id,
            'payment_method': self.pm.id,
            'day_of_month': 15,
            'is_active': True
        }
        res_edit = self.client.post(reverse('tracker:recurring_edit', args=[tpl.id]) + '?year=2026&month=12', data=edit_data)
        self.assertEqual(res_edit.status_code, 302)
        tpl.refresh_from_db()
        self.assertEqual(tpl.title, 'Broadband Fiber 500Mbps')
        self.assertEqual(tpl.amount, Decimal('1499.00'))
        self.assertEqual(tpl.day_of_month, 15)

        # 4. Toggle active status
        res_toggle = self.client.post(reverse('tracker:recurring_toggle', args=[tpl.id]) + '?year=2026&month=12')
        self.assertEqual(res_toggle.status_code, 302)
        tpl.refresh_from_db()
        self.assertFalse(tpl.is_active)

        # 5. Delete template
        res_del = self.client.post(reverse('tracker:recurring_delete', args=[tpl.id]) + '?year=2026&month=12')
        self.assertEqual(res_del.status_code, 302)
        self.assertFalse(RecurringTemplate.objects.filter(pk=tpl.id).exists())

    def test_category_and_payment_method_crud(self):
        # 1. Create Category
        res_cat = self.client.post(reverse('tracker:category_create'), data={
            'name': 'Vacations & Trips',
            'type': Category.TYPE_EXPENSE,
            'icon': 'plane',
            'color': '#0EA5E9',
            'description': 'Flight tickets and hotels',
            'order': 20
        })
        self.assertEqual(res_cat.status_code, 302)
        new_cat = Category.objects.get(name='Vacations & Trips')
        self.assertEqual(new_cat.icon, 'plane')

        # 2. Edit Category
        res_cat_edit = self.client.post(reverse('tracker:category_edit', args=[new_cat.id]), data={
            'name': 'Luxury Vacations',
            'type': Category.TYPE_EXPENSE,
            'icon': 'plane',
            'color': '#0EA5E9',
            'description': '5-star resorts and international trips',
            'order': 20
        })
        self.assertEqual(res_cat_edit.status_code, 302)
        new_cat.refresh_from_db()
        self.assertEqual(new_cat.name, 'Luxury Vacations')

        # 3. Delete Category (no expenses attached)
        res_cat_del = self.client.post(reverse('tracker:category_delete', args=[new_cat.id]))
        self.assertEqual(res_cat_del.status_code, 302)
        self.assertFalse(Category.objects.filter(name='Luxury Vacations').exists())

        # 4. Create Payment Method
        res_pm = self.client.post(reverse('tracker:payment_method_create'), data={
            'name': 'Amazon Pay Wallet',
            'icon': 'wallet',
            'badge_color': 'amber',
            'is_active': True
        })
        self.assertEqual(res_pm.status_code, 302)
        new_pm = PaymentMethod.objects.get(name='Amazon Pay Wallet')

        # 5. Edit Payment Method
        res_pm_edit = self.client.post(reverse('tracker:payment_method_edit', args=[new_pm.id]), data={
            'name': 'Amazon Pay UPI & Wallet',
            'icon': 'wallet',
            'badge_color': 'amber',
            'is_active': True
        })
        self.assertEqual(res_pm_edit.status_code, 302)
        new_pm.refresh_from_db()
        self.assertEqual(new_pm.name, 'Amazon Pay UPI & Wallet')

        # 6. Delete Payment Method
        res_pm_del = self.client.post(reverse('tracker:payment_method_delete', args=[new_pm.id]))
        self.assertEqual(res_pm_del.status_code, 302)
        self.assertFalse(PaymentMethod.objects.filter(name='Amazon Pay UPI & Wallet').exists())


class AccountsAndCashFlowIntegrationTests(TestCase):
    """
    Verifies multi-account cash flow tracking, real-time balances, credit card billing cycles,
    and non-double-counting of credit card bill settlements.
    """

    def setUp(self):
        self.user = User.objects.create_user(username='accountstester', password='TestPassword123!')
        self.client.force_login(self.user)
        self.cat_expense = Category.objects.create(
            user=self.user, name="Groceries & Essentials", type=Category.TYPE_EXPENSE, color="#10B981"
        )
        self.pm_upi = PaymentMethod.objects.create(user=self.user, name="UPI", icon="smartphone")
        self.pm_card = PaymentMethod.objects.create(user=self.user, name="Credit Card", icon="credit-card")

        self.bank_acc = Account.objects.create(
            user=self.user,
            name="HDFC Salary Account",
            account_type=Account.TYPE_BANK,
            institution="HDFC Bank",
            last_four="4109",
            opening_balance=Decimal('50000.00'),
            color_hex="#004C8F",
            icon_name="landmark"
        )
        self.cash_acc = Account.objects.create(
            user=self.user,
            name="Cash Wallet",
            account_type=Account.TYPE_CASH,
            institution="Cash",
            opening_balance=Decimal('2000.00'),
            color_hex="#10B981",
            icon_name="wallet"
        )
        self.cc_acc = Account.objects.create(
            user=self.user,
            name="ICICI Amazon Pay CC",
            account_type=Account.TYPE_CREDIT_CARD,
            institution="ICICI Bank",
            last_four="9021",
            opening_balance=Decimal('0.00'),
            credit_limit=Decimal('100000.00'),
            statement_day=15,
            due_day=5,
            color_hex="#B71C1C",
            icon_name="credit-card"
        )

    def test_bank_balance_math(self):
        """
        Verify bank balance calculation:
        opening_balance + deposits + incoming_transfers - outgoing_expenses - outgoing_transfers.
        """
        # Initial: ₹50,000
        self.assertEqual(calculate_account_balance(self.bank_acc), Decimal('50000.00'))

        # Income deposit: ₹25,000
        AccountTransfer.objects.create(
            date=date(2026, 11, 1),
            transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
            to_account=self.bank_acc,
            amount=Decimal('25000.00'),
            notes="Tech Salary Credit"
        )
        # Bank Balance = 50,000 + 25,000 = 75,000
        self.assertEqual(calculate_account_balance(self.bank_acc), Decimal('75000.00'))

        # Expense paid from bank: ₹10,000
        Expense.objects.create(
            title="Rent",
            date=date(2026, 11, 2),
            amount=Decimal('10000.00'),
            category=self.cat_expense,
            payment_method=self.pm_upi,
            account=self.bank_acc
        )
        # Bank Balance = 75,000 - 10,000 = 65,000
        self.assertEqual(calculate_account_balance(self.bank_acc), Decimal('65000.00'))

        # Self-transfer to cash wallet: ₹5,000
        AccountTransfer.objects.create(
            date=date(2026, 11, 3),
            transfer_type=AccountTransfer.TYPE_SELF_TRANSFER,
            from_account=self.bank_acc,
            to_account=self.cash_acc,
            amount=Decimal('5000.00'),
            notes="ATM cash withdrawal"
        )
        # Bank Balance = 65,000 - 5,000 = 60,000
        self.assertEqual(calculate_account_balance(self.bank_acc), Decimal('60000.00'))
        # Cash Wallet Balance = 2,000 + 5,000 = 7,000
        self.assertEqual(calculate_account_balance(self.cash_acc), Decimal('7000.00'))

    def test_credit_card_outstanding_and_utilization(self):
        """
        Verify credit card outstanding debt, available credit, and utilization percentage.
        """
        # Card swipe: ₹35,000
        Expense.objects.create(
            title="Croma Laptop",
            date=date(2026, 11, 10),
            amount=Decimal('35000.00'),
            category=self.cat_expense,
            payment_method=self.pm_card,
            account=self.cc_acc
        )

        cycle_info = get_credit_card_cycle_summary(self.cc_acc, ref_date=date(2026, 11, 25))
        self.assertEqual(cycle_info['current_outstanding'], Decimal('35000.00'))
        self.assertEqual(cycle_info['available_credit'], Decimal('65000.00'))
        self.assertEqual(cycle_info['utilization_pct'], 35.0)
        self.assertEqual(cycle_info['utilization_status'], 'amber')

    def test_credit_card_cycle_split(self):
        """
        Verify statement split (billed statement amount vs unbilled current cycle spend).
        Statement date: 15th, Due date: 5th.
        Ref date: Nov 25, 2026.
        """
        # Txn 1: Nov 10 (within statement period Oct 16 - Nov 15) -> Billed
        Expense.objects.create(
            title="Shell Petrol",
            date=date(2026, 11, 10),
            amount=Decimal('12000.00'),
            category=self.cat_expense,
            payment_method=self.pm_card,
            account=self.cc_acc
        )
        # Txn 2: Nov 20 (after statement date Nov 15) -> Unbilled
        Expense.objects.create(
            title="Swiggy Meals",
            date=date(2026, 11, 20),
            amount=Decimal('8000.00'),
            category=self.cat_expense,
            payment_method=self.pm_card,
            account=self.cc_acc
        )
        # Payment 1: Nov 18 (after statement date) -> Pays down billed balance
        AccountTransfer.objects.create(
            date=date(2026, 11, 18),
            transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
            from_account=self.bank_acc,
            to_account=self.cc_acc,
            amount=Decimal('5000.00'),
            notes="Part payment of Nov statement"
        )

        cycle = get_credit_card_cycle_summary(self.cc_acc, ref_date=date(2026, 11, 25))
        # Billed amount: 12,000 - 5,000 = 7,000
        self.assertEqual(cycle['billed_statement_amount'], Decimal('7000.00'))
        # Unbilled spend: 8,000
        self.assertEqual(cycle['unbilled_spend'], Decimal('8000.00'))
        # Current outstanding: (12,000 + 8,000) - 5,000 = 15,000
        self.assertEqual(cycle['current_outstanding'], Decimal('15000.00'))
        # Next due date: Dec 5, 2026
        self.assertEqual(cycle['next_due_date'], date(2026, 12, 5))

    def test_zero_double_counting_on_cc_bill_payment(self):
        """
        Critical Accounting Invariant:
        Paying a credit card bill via AccountTransfer(CC_BILL_PAYMENT) alters bank and CC balances,
        but must NEVER enter Expense or impact get_dashboard_analytics consumption spend.
        """
        # 1. Card Expense of ₹15,000 in November
        Expense.objects.create(
            user=self.user,
            title="Flight Tickets",
            date=date(2026, 11, 5),
            amount=Decimal('15000.00'),
            category=self.cat_expense,
            payment_method=self.pm_card,
            account=self.cc_acc
        )

        # 2. CC Bill Payment of ₹15,000 in November from Bank to Card
        AccountTransfer.objects.create(
            user=self.user,
            date=date(2026, 11, 12),
            transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
            from_account=self.bank_acc,
            to_account=self.cc_acc,
            amount=Decimal('15000.00'),
            notes="Credit card bill settlement"
        )

        # Verify Analytics: Consumption Spend MUST be exactly ₹15,000 (NOT ₹30,000)
        analytics = get_dashboard_analytics(2026, 11, user=self.user)
        self.assertEqual(analytics['consumption_spend'], Decimal('15000.00'))

        # Verify Ledgers: Bank is debited 15,000, Card outstanding is 0
        self.assertEqual(calculate_account_balance(self.bank_acc), Decimal('35000.00'))
        self.assertEqual(calculate_account_balance(self.cc_acc)['outstanding'], Decimal('0.00'))

        # Verify Net Liquidity
        net_summary = get_net_liquidity_summary(user=self.user)
        self.assertEqual(net_summary['total_liquid_cash'], Decimal('37000.00'))  # 35,000 bank + 2,000 cash
        self.assertEqual(net_summary['total_credit_debt'], Decimal('0.00'))
        self.assertEqual(net_summary['net_liquid_balance'], Decimal('37000.00'))

    def test_accounts_view_and_endpoints(self):
        """
        Verify Accounts & Cards UI endpoint, modals for Create, Deposit, Transfer, CC Bill Pay,
        and the real-time API endpoint.
        """
        # 1. GET /accounts/ returns 200
        res = self.client.get(reverse('tracker:accounts'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Accounts & Credit Cards")
        self.assertContains(res, "HDFC Salary Account")
        self.assertContains(res, "ICICI Amazon Pay CC")

        # 2. POST /accounts/create/
        res_create = self.client.post(reverse('tracker:account_create'), data={
            'name': 'Kotak Mahindra 811',
            'account_type': Account.TYPE_BANK,
            'institution': 'Kotak Mahindra Bank',
            'last_four': '1122',
            'opening_balance': '15000.00',
            'color_hex': '#ED1C24',
            'icon_name': 'landmark',
            'is_active': True
        })
        self.assertEqual(res_create.status_code, 302)
        kotak = Account.objects.get(name='Kotak Mahindra 811')
        self.assertEqual(calculate_account_balance(kotak), Decimal('15000.00'))

        # 3. POST /accounts/deposit/
        res_dep = self.client.post(reverse('tracker:account_deposit'), data={
            'to_account': kotak.id,
            'amount': '5000.00',
            'date': '2026-11-20',
            'notes': 'Freelance income bonus'
        })
        self.assertEqual(res_dep.status_code, 302)
        self.assertEqual(calculate_account_balance(kotak), Decimal('20000.00'))

        # 4. POST /accounts/transfer/
        res_trans = self.client.post(reverse('tracker:account_transfer'), data={
            'from_account': kotak.id,
            'to_account': self.cash_acc.id,
            'amount': '3000.00',
            'date': '2026-11-21',
            'notes': 'Branch withdrawal to physical cash'
        })
        self.assertEqual(res_trans.status_code, 302)
        self.assertEqual(calculate_account_balance(kotak), Decimal('17000.00'))
        self.assertEqual(calculate_account_balance(self.cash_acc), Decimal('5000.00'))

        # 5. POST /accounts/pay-card/
        res_pay = self.client.post(reverse('tracker:cc_bill_payment'), data={
            'from_account': self.bank_acc.id,
            'to_account': self.cc_acc.id,
            'amount': '2500.00',
            'date': '2026-11-22',
            'notes': 'Bill pay from test client'
        })
        self.assertEqual(res_pay.status_code, 302)
        transfer_entry = AccountTransfer.objects.filter(
            transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
            to_account=self.cc_acc
        ).first()
        self.assertIsNotNone(transfer_entry)
        self.assertEqual(transfer_entry.amount, Decimal('2500.00'))

        # 6. GET /api/accounts/<pk>/info/
        res_api_bank = self.client.get(reverse('tracker:api_account_info', args=[kotak.id]))
        self.assertEqual(res_api_bank.status_code, 200)
        data_bank = res_api_bank.json()
        self.assertEqual(data_bank['type'], 'BANK')
        self.assertEqual(data_bank['balance'], 17000.0)

        res_api_cc = self.client.get(reverse('tracker:api_account_info', args=[self.cc_acc.id]))
        self.assertEqual(res_api_cc.status_code, 200)
        data_cc = res_api_cc.json()
        self.assertEqual(data_cc['type'], 'CREDIT_CARD')
        self.assertIn('available_credit', data_cc)
        self.assertIn('utilization_pct', data_cc)


class UserProfileAndResetControlsTests(TestCase):
    """Verifies User Profile management, Password changes, Month resets, Account wipes, and JSON backup."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='shreesha_profile',
            email='shreesha@example.com',
            password='StrongPassword123!'
        )
        self.client.force_login(self.user)
        self.category = Category.objects.create(user=self.user, name='Groceries', type='EXPENSE', color='#10B981')
        self.payment_method = PaymentMethod.objects.create(user=self.user, name='UPI', badge_color='emerald')
        self.bank = Account.objects.create(
            user=self.user,
            name='HDFC Main',
            account_type=Account.TYPE_BANK,
            opening_balance=Decimal('50000.00')
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            full_name='Shreesha Gundmi',
            email='shreesha@example.com',
            monthly_income=Decimal('150000.00'),
            target_savings_pct=Decimal('20.00'),
            cycle_start_day=1
        )

    def test_user_profile_defaults_and_avatar(self):
        self.assertEqual(self.profile.avatar_initials, 'SG')
        self.profile.full_name = 'Single'
        self.assertEqual(self.profile.avatar_initials, 'SI')
        self.profile.full_name = ''
        self.assertEqual(self.profile.avatar_initials, 'PF')

        solo = UserProfile.get_solo(self.user)
        self.assertEqual(solo.id, self.profile.id)

    def test_profile_views_get_and_post(self):
        # GET profile page
        response = self.client.get(reverse('tracker:profile'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Profile & Account Controls')
        self.assertContains(response, 'Shreesha Gundmi')

        # POST update profile
        post_data = {
            'full_name': 'Shreesha G',
            'email': 'shreeshag@example.com',
            'phone': '+91 99999 88888',
            'city': 'Byndoor',
            'timezone': 'Asia/Kolkata',
            'cycle_start_day': 5,
            'monthly_income': '180000.00',
            'target_savings_pct': '25.00',
            'budget_warning_threshold': 85,
            'bill_reminder_days': 4,
            'table_density': 'compact',
            'theme_preference': 'dark',
            'privacy_mode': True,
        }
        res_post = self.client.post(reverse('tracker:profile_update'), data=post_data)
        self.assertEqual(res_post.status_code, 302)

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.full_name, 'Shreesha G')
        self.assertEqual(self.profile.monthly_income, Decimal('180000.00'))
        self.assertEqual(self.profile.cycle_start_day, 5)
        self.assertEqual(self.profile.city, 'Byndoor')
        self.assertTrue(self.profile.privacy_mode)

    def test_password_change_view(self):
        user = User.objects.create_user(username='testfintech', password='initial_password123')
        self.client.login(username='testfintech', password='initial_password123')

        res = self.client.post(reverse('tracker:password_change'), data={
            'old_password': 'initial_password123',
            'new_password1': 'UpdatedSecret456!',
            'new_password2': 'UpdatedSecret456!',
        })
        self.assertEqual(res.status_code, 302)

        # Confirm new password works
        self.client.logout()
        login_success = self.client.login(username='testfintech', password='UpdatedSecret456!')
        self.assertTrue(login_success)

    def test_reset_month_isolation(self):
        # Month 10 data (October 2026)
        exp_oct = Expense.objects.create(
            user=self.user,
            title='Oct Rent',
            amount=Decimal('25000.00'),
            date=date(2026, 10, 1),
            category=self.category,
            account=self.bank
        )
        bgt_oct = MonthlyBudget.objects.create(
            user=self.user,
            category=self.category,
            year=2026,
            month=10,
            limit_amount=Decimal('30000.00')
        )

        # Month 11 data (November 2026)
        exp_nov = Expense.objects.create(
            user=self.user,
            title='Nov Rent',
            amount=Decimal('25000.00'),
            date=date(2026, 11, 1),
            category=self.category,
            account=self.bank
        )
        bgt_nov = MonthlyBudget.objects.create(
            user=self.user,
            category=self.category,
            year=2026,
            month=11,
            limit_amount=Decimal('30000.00')
        )
        trans_nov = AccountTransfer.objects.create(
            user=self.user,
            transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
            to_account=self.bank,
            amount=Decimal('100000.00'),
            date=date(2026, 11, 2)
        )

        # Execute reset month 11 via view
        res = self.client.post(reverse('tracker:reset_month'), data={
            'month': 11,
            'year': 2026,
            'confirm_phrase': 'RESET MONTH',
            'include_budgets': 'on',
            'include_transfers': 'on',
        })
        self.assertEqual(res.status_code, 302)

        # Month 11 should be wiped
        self.assertFalse(Expense.objects.filter(id=exp_nov.id).exists())
        self.assertFalse(MonthlyBudget.objects.filter(id=bgt_nov.id).exists())
        self.assertFalse(AccountTransfer.objects.filter(id=trans_nov.id).exists())

        # Month 10 MUST be completely preserved
        self.assertTrue(Expense.objects.filter(id=exp_oct.id).exists())
        self.assertTrue(MonthlyBudget.objects.filter(id=bgt_oct.id).exists())
        self.assertEqual(Expense.objects.filter(date__year=2026, date__month=10).count(), 1)

        # Metadata records untouched
        self.assertTrue(Account.objects.filter(id=self.bank.id).exists())
        self.assertTrue(Category.objects.filter(id=self.category.id).exists())

    def test_reset_month_validation_rejection(self):
        exp = Expense.objects.create(
            title='Coffee',
            amount=Decimal('200.00'),
            date=date(2026, 11, 5),
            category=self.category,
            account=self.bank
        )
        # Invalid confirmation phrase
        res = self.client.post(reverse('tracker:reset_month'), data={
            'month': 11,
            'year': 2026,
            'confirm_phrase': 'reset',  # lower case
        })
        self.assertEqual(res.status_code, 302)
        # Expense still exists
        self.assertTrue(Expense.objects.filter(id=exp.id).exists())

    def test_reset_account_data_ledger_only(self):
        # Create expenses, transfers, budgets, recurring
        Expense.objects.create(
            user=self.user,
            title='Shopping',
            amount=Decimal('5000.00'),
            date=date(2026, 11, 10),
            category=self.category,
            account=self.bank
        )
        AccountTransfer.objects.create(
            user=self.user,
            transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
            to_account=self.bank,
            amount=Decimal('20000.00'),
            date=date(2026, 11, 1)
        )
        MonthlyBudget.objects.create(
            user=self.user,
            category=self.category,
            year=2026,
            month=11,
            limit_amount=Decimal('10000.00')
        )
        RecurringTemplate.objects.create(
            user=self.user,
            title='Wifi Bill',
            amount=Decimal('1200.00'),
            day_of_month=5,
            category=self.category,
            payment_method=self.payment_method,
            account=self.bank
        )

        # Execute ledger reset
        res = self.client.post(reverse('tracker:reset_account'), data={
            'scope': 'ledger_only',
            'password': 'StrongPassword123!',
            'confirm_phrase': 'RESET ACCOUNT',
        })
        self.assertEqual(res.status_code, 302)

        # Ledgers wiped
        self.assertEqual(Expense.objects.filter(user=self.user).count(), 0)
        self.assertEqual(AccountTransfer.objects.filter(user=self.user).count(), 0)
        self.assertEqual(MonthlyBudget.objects.filter(user=self.user).count(), 0)

        # Master templates, accounts and categories preserved
        self.assertEqual(RecurringTemplate.objects.filter(user=self.user).count(), 1)
        self.assertTrue(Account.objects.filter(id=self.bank.id).exists())
        self.assertTrue(Category.objects.filter(id=self.category.id).exists())

        # Account balance reset to exact opening balance
        self.assertEqual(calculate_account_balance(self.bank), Decimal('50000.00'))

    def test_reset_account_data_full_workspace(self):
        self.profile.monthly_income = Decimal('300000.00')
        self.profile.privacy_mode = True
        self.profile.budget_warning_threshold = 95
        self.profile.save()

        reset_account_data(scope='full_workspace', profile=self.profile, user=self.user)

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.monthly_income, Decimal('0.00'))
        self.assertFalse(self.profile.privacy_mode)
        self.assertEqual(self.profile.budget_warning_threshold, 80)

    def test_export_backup_json(self):
        Expense.objects.create(
            user=self.user,
            title='Dinner',
            amount=Decimal('1500.00'),
            date=date(2026, 11, 12),
            category=self.category,
            account=self.bank
        )

        res = self.client.get(reverse('tracker:export_backup_json'))
        self.assertEqual(res.status_code, 200)
        self.assertIn('application/json', res['Content-Type'])
        self.assertIn('attachment; filename=', res['Content-Disposition'])

        import json
        data = json.loads(res.content)
        self.assertIn('version', data)
        self.assertIn('exported_at', data)
        self.assertIn('profile', data)
        self.assertIn('accounts', data)
        self.assertIn('categories', data)
        self.assertIn('expenses', data)
        self.assertEqual(len(data['expenses']), 1)
        self.assertEqual(data['expenses'][0]['title'], 'Dinner')


class AuthenticationAndUserIsolationTests(TestCase):
    """Verifies login gate, signup provisioning, logout, and strict multi-user data isolation."""

    def setUp(self):
        self.client = Client()

    def test_unauthenticated_access_redirects_to_login(self):
        protected_urls = [
            reverse('tracker:dashboard'),
            reverse('tracker:accounts'),
            reverse('tracker:transactions'),
            reverse('tracker:budgets'),
            reverse('tracker:recurring'),
            reverse('tracker:categories'),
            reverse('tracker:import_export'),
            reverse('tracker:profile'),
            reverse('tracker:export_backup_json'),
            reverse('tracker:api_account_info', args=[1]),
        ]
        for url in protected_urls:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 302, f"{url} should redirect unauthenticated users")
            self.assertIn('/accounts/login/', res['Location'])

    def test_signup_login_logout_flow(self):
        # 1. GET login and signup pages return 200
        self.assertEqual(self.client.get(reverse('login')).status_code, 200)
        self.assertEqual(self.client.get(reverse('signup')).status_code, 200)

        # 2. Sign up creates user + workspace and logs in
        res_signup = self.client.post(reverse('signup'), data={
            'full_name': 'Priya Nair',
            'username': 'priya_nair',
            'email': 'priya@example.com',
            'password1': 'FintechSecure99!',
            'password2': 'FintechSecure99!',
        })
        self.assertEqual(res_signup.status_code, 302)
        self.assertEqual(res_signup['Location'], reverse('tracker:dashboard'))

        user = User.objects.get(username='priya_nair')
        self.assertTrue(UserProfile.objects.filter(user=user, full_name='Priya Nair').exists())
        self.assertTrue(Category.objects.filter(user=user).exists())
        self.assertTrue(PaymentMethod.objects.filter(user=user).exists())
        self.assertTrue(Account.objects.filter(user=user, account_type=Account.TYPE_CASH).exists())

        # Authenticated access works
        self.assertEqual(self.client.get(reverse('tracker:dashboard')).status_code, 200)

        # 3. Logout redirects to login
        res_logout = self.client.post(reverse('logout'))
        self.assertEqual(res_logout.status_code, 302)
        self.assertEqual(self.client.get(reverse('tracker:dashboard')).status_code, 302)

        # 4. Login with valid credentials (username and email) restores access
        res_login = self.client.post(reverse('login'), data={
            'username': 'priya_nair',
            'password': 'FintechSecure99!',
            'remember_me': 'on',
        })
        self.assertEqual(res_login.status_code, 302)
        self.assertEqual(self.client.get(reverse('tracker:dashboard')).status_code, 200)

        self.client.post(reverse('logout'))
        res_email_login = self.client.post(reverse('login'), data={
            'username': 'priya@example.com',
            'password': 'FintechSecure99!',
        })
        self.assertEqual(res_email_login.status_code, 302)
        self.assertEqual(self.client.get(reverse('tracker:dashboard')).status_code, 200)

    def test_multi_user_data_isolation(self):
        user_a = User.objects.create_user(username='alice', password='PasswordA123!')
        user_b = User.objects.create_user(username='bob', password='PasswordB123!')

        cat_a = Category.objects.create(user=user_a, name='Alice Food', type=Category.TYPE_EXPENSE)
        acc_a = Account.objects.create(
            user=user_a,
            name='Alice HDFC',
            account_type=Account.TYPE_BANK,
            opening_balance=Decimal('95000.00')
        )
        exp_a = Expense.objects.create(
            user=user_a,
            title='Alice Secret Dinner',
            amount=Decimal('2500.00'),
            category=cat_a,
            account=acc_a,
            date=timezone.localdate()
        )
        MonthlyBudget.objects.create(
            user=user_a, year=2026, month=11, category=cat_a, limit_amount=Decimal('10000.00')
        )

        # Log in as Bob
        self.client.force_login(user_b)

        # Bob cannot see Alice's data on dashboard, accounts, or transactions
        res_tx = self.client.get(reverse('tracker:transactions'))
        self.assertEqual(res_tx.status_code, 200)
        self.assertNotContains(res_tx, 'Alice Secret Dinner')

        res_acc = self.client.get(reverse('tracker:accounts'))
        self.assertEqual(res_acc.status_code, 200)
        self.assertNotContains(res_acc, 'Alice HDFC')

        # Bob gets 404 when probing Alice's resources
        self.assertEqual(self.client.get(reverse('tracker:expense_edit', args=[exp_a.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse('tracker:expense_delete', args=[exp_a.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('tracker:account_edit', args=[acc_a.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('tracker:api_account_info', args=[acc_a.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('tracker:category_edit', args=[cat_a.id])).status_code, 404)

        # Alice's data remains untouched even if Bob resets his own account
        reset_account_data(scope='full_workspace', user=user_b)
        self.assertTrue(Expense.objects.filter(id=exp_a.id).exists())
        self.assertTrue(Account.objects.filter(id=acc_a.id).exists())
        self.assertTrue(MonthlyBudget.objects.filter(user=user_a).exists())


class ProfileSettingsWiringAndAlertsTests(TestCase):
    """
    Verifies live wiring of UserProfile settings across the app:
    - Custom salary cycle date ranges (cycle_start_day)
    - Dynamic budget_warning_threshold
    - Income & target savings benchmarks
    - Live notification bell alerts (budget warnings, pending bills, card utilization)
    - Table density & Quick Add default pre-selection
    """

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='wiring_user', password='Password123!')
        self.client.force_login(self.user)

        self.cat_exp = Category.objects.create(user=self.user, name='Dining', type=Category.TYPE_EXPENSE, color='#F59E0B')
        self.cat_sav = Category.objects.create(user=self.user, name='Mutual Funds', type=Category.TYPE_SAVINGS, color='#10B981')
        self.bank = Account.objects.create(
            user=self.user, name='HDFC Bank', account_type=Account.TYPE_BANK, opening_balance=Decimal('100000.00')
        )
        self.pm = PaymentMethod.objects.create(user=self.user, name='UPI', default_account=self.bank)
        self.profile = UserProfile.objects.create(
            user=self.user,
            full_name='Test User',
            email='wiring@example.com',
            cycle_start_day=5,
            monthly_income=Decimal('100000.00'),
            target_savings_pct=25,
            budget_warning_threshold=60,
            bill_reminder_days=5,
            table_density=UserProfile.DENSITY_COMPACT,
            default_payment_method=self.pm,
            default_category=self.cat_exp,
        )

    def test_custom_salary_cycle_and_income_savings_benchmark(self):
        # Cycle for Nov 2026 with cycle_start_day=5 should span Nov 5 -> Dec 4 (30 days)
        start_d, end_d, days = get_month_date_range(2026, 11, cycle_start_day=5)
        self.assertEqual(start_d, date(2026, 11, 5))
        self.assertEqual(end_d, date(2026, 12, 4))
        self.assertEqual(days, 30)

        # Expense on Dec 2 (inside Nov salary cycle) + expense on Nov 2 (outside Nov cycle)
        Expense.objects.create(
            user=self.user, title='Inside Cycle', amount=Decimal('6500.00'),
            category=self.cat_exp, payment_method=self.pm, account=self.bank, date=date(2026, 12, 2)
        )
        Expense.objects.create(
            user=self.user, title='Previous Cycle', amount=Decimal('1200.00'),
            category=self.cat_exp, payment_method=self.pm, account=self.bank, date=date(2026, 11, 2)
        )
        Expense.objects.create(
            user=self.user, title='Monthly SIP', amount=Decimal('20000.00'),
            category=self.cat_sav, payment_method=self.pm, account=self.bank, date=date(2026, 11, 10)
        )
        MonthlyBudget.objects.create(
            user=self.user, year=2026, month=11, category=self.cat_exp, limit_amount=Decimal('10000.00')
        )

        analytics = get_dashboard_analytics(2026, 11, user=self.user)
        # Only Dec 2 consumption is included in Nov 5 - Dec 4 cycle
        self.assertEqual(analytics['consumption_spend'], Decimal('6500.00'))
        self.assertEqual(analytics['cycle_start_day'], 5)
        # 6500 / 10000 = 65% >= dynamic threshold 60% -> amber 'Near Limit'
        cat_health = [c for c in analytics['category_health_list'] if c['category'].id == self.cat_exp.id][0]
        self.assertEqual(cat_health['status_color'], 'amber')
        self.assertEqual(cat_health['status_label'], 'Near Limit')
        # Savings goal: 25% of 100,000 = 25,000; 20,000 saved = 80.0% goal progress, 20.0% savings rate
        self.assertEqual(analytics['target_savings_amount'], Decimal('25000.00'))
        self.assertEqual(analytics['savings_goal_progress_pct'], 80.0)
        self.assertEqual(analytics['savings_rate_pct'], 20.0)

    def test_notifications_and_ui_preferences_rendering(self):
        today = timezone.localdate()
        cy, cm, c_start, c_end = get_active_cycle_for_date(today, self.profile.cycle_start_day)
        self.assertTrue(c_start <= today <= c_end)

        # Trigger budget alert in the active cycle containing today (>= 60%)
        MonthlyBudget.objects.create(
            user=self.user, year=cy, month=cm, category=self.cat_exp, limit_amount=Decimal('1000.00')
        )
        Expense.objects.create(
            user=self.user, title='Team Lunch', amount=Decimal('750.00'),
            category=self.cat_exp, payment_method=self.pm, account=self.bank, date=today
        )
        # Trigger pending recurring bill reminder due today
        RecurringTemplate.objects.create(
            user=self.user, title='Fiber Internet', amount=Decimal('999.00'),
            category=self.cat_exp, payment_method=self.pm, account=self.bank, day_of_month=today.day, is_active=True
        )
        # Trigger high credit card utilization (>= 70%)
        cc = Account.objects.create(
            user=self.user, name='Test Card', account_type=Account.TYPE_CREDIT_CARD,
            opening_balance=Decimal('8000.00'), credit_limit=Decimal('10000.00'), statement_day=15, due_day=5
        )

        alerts = get_user_notifications(self.user, profile=self.profile)
        titles = [a['title'] for a in alerts]
        self.assertTrue(any('Dining at 75.0%' in t for t in titles))
        self.assertTrue(any('Bill: Fiber Internet' in t for t in titles))
        self.assertTrue(any('High utilization' in t for t in titles))

        # Check rendered header bell, compact table density, and Quick Add defaults
        res_tx = self.client.get(reverse('tracker:transactions'))
        self.assertEqual(res_tx.status_code, 200)
        self.assertContains(res_tx, 'Alerts &amp; Reminders')
        self.assertContains(res_tx, 'py-1.5')  # compact density
        self.assertContains(res_tx, f"const defaultCategory = '{self.cat_exp.id}'")
        self.assertContains(res_tx, f"const defaultPaymentMethod = '{self.pm.id}'")
        self.assertContains(res_tx, '/api/accounts/${accId}/info/')

        # Verify API endpoint referenced by Quick Add works cleanly
        res_api = self.client.get(reverse('tracker:api_account_info', args=[cc.id]))
        self.assertEqual(res_api.status_code, 200)
        self.assertEqual(res_api.json()['utilization_pct'], 80.0)


class AccountPassbookAndCommandPaletteTests(TestCase):
    """Verifies running passbook math, /accounts/<pk>/ view, isolation, and Command Palette."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='passbook_user', password='Password123!')
        self.other_user = User.objects.create_user(username='other_passbook', password='Password123!')
        self.client.force_login(self.user)

        self.cat = Category.objects.create(user=self.user, name='Utilities', type=Category.TYPE_EXPENSE)
        self.bank = Account.objects.create(
            user=self.user,
            name='Canara Salary',
            account_type=Account.TYPE_BANK,
            opening_balance=Decimal('10000.00')
        )
        self.cc = Account.objects.create(
            user=self.user,
            name='HDFC Regalia',
            account_type=Account.TYPE_CREDIT_CARD,
            opening_balance=Decimal('2000.00'),
            credit_limit=Decimal('100000.00'),
            statement_day=15,
            due_day=5
        )

    def test_bank_and_card_passbook_running_balances(self):
        # Bank: 10000 + 5000 deposit - 1500 expense - 2000 CC payment = 11500
        AccountTransfer.objects.create(
            user=self.user, transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
            to_account=self.bank, amount=Decimal('5000.00'), date=date(2026, 11, 1), notes='Bonus'
        )
        Expense.objects.create(
            user=self.user, title='Power Bill', amount=Decimal('1500.00'),
            category=self.cat, account=self.bank, date=date(2026, 11, 5)
        )
        AccountTransfer.objects.create(
            user=self.user, transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
            from_account=self.bank, to_account=self.cc, amount=Decimal('2000.00'), date=date(2026, 11, 10), notes='Card Pay'
        )
        Expense.objects.create(
            user=self.user, title='Broadband', amount=Decimal('1200.00'),
            category=self.cat, account=self.cc, date=date(2026, 11, 12)
        )

        bank_pb = get_account_passbook(self.bank)
        self.assertEqual(bank_pb['closing_balance'], Decimal('11500.00'))
        self.assertEqual(bank_pb['closing_balance'], calculate_account_balance(self.bank))
        self.assertEqual(bank_pb['total_credits'], Decimal('5000.00'))
        self.assertEqual(bank_pb['total_debits'], Decimal('3500.00'))
        # Entries are newest-first
        self.assertEqual(bank_pb['entries'][0]['running_balance'], Decimal('11500.00'))
        self.assertEqual(bank_pb['entries'][-1]['running_balance'], Decimal('15000.00'))

        # Card: 2000 opening - 2000 payment + 1200 charge = 1200 outstanding
        cc_pb = get_account_passbook(self.cc)
        self.assertEqual(cc_pb['closing_balance'], Decimal('1200.00'))
        self.assertEqual(cc_pb['closing_balance'], calculate_account_balance(self.cc)['outstanding'])

        # View rendering, filters, command palette & cross-user 404
        res = self.client.get(reverse('tracker:account_detail', args=[self.bank.id]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Canara Salary')
        self.assertContains(res, 'Power Bill')
        self.assertContains(res, 'commandPalette()')

        res_exp = self.client.get(reverse('tracker:account_detail', args=[self.bank.id]) + '?type=expenses')
        self.assertContains(res_exp, 'Power Bill')
        self.assertNotContains(res_exp, 'Bonus')

        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(reverse('tracker:account_detail', args=[self.bank.id])).status_code, 404)


class ComprehensiveAnalyticsReportTests(TestCase):
    """Tests for multi-period Spend Analytics service, view, filters & per-user isolation."""

    def setUp(self):
        self.user = User.objects.create_user(username='analytics_u1', password='Password123!')
        self.other_user = User.objects.create_user(username='analytics_u2', password='Password123!')
        self.client.force_login(self.user)

        self.cat_housing = Category.objects.create(user=self.user, name='Housing & Rent', type=Category.TYPE_EXPENSE)
        self.cat_travel = Category.objects.create(user=self.user, name='Travel', type=Category.TYPE_EXPENSE)
        self.cat_sip = Category.objects.create(user=self.user, name='Mutual Funds SIP', type=Category.TYPE_SAVINGS)
        self.pm_upi = PaymentMethod.objects.create(user=self.user, name='UPI', badge_color='indigo')
        self.pm_cc = PaymentMethod.objects.create(user=self.user, name='Credit Card', badge_color='rose')

        self.bank = Account.objects.create(
            user=self.user, name='HDFC Salary', account_type=Account.TYPE_BANK, opening_balance=Decimal('50000.00')
        )
        self.cc = Account.objects.create(
            user=self.user, name='SBI Cashback CC', account_type=Account.TYPE_CREDIT_CARD, opening_balance=Decimal('0.00')
        )

        # Other user's private records (must be completely isolated)
        self.other_cat = Category.objects.create(user=self.other_user, name='Other Spend', type=Category.TYPE_EXPENSE)
        self.other_bank = Account.objects.create(
            user=self.other_user, name='Other Bank', account_type=Account.TYPE_BANK, opening_balance=Decimal('10000.00')
        )
        Expense.objects.create(
            user=self.other_user, title='Secret Yacht Rental', amount=Decimal('99999.00'),
            category=self.other_cat, account=self.other_bank, date=date(2026, 11, 10)
        )

        # Income + Expenses for self.user
        AccountTransfer.objects.create(
            user=self.user, transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
            to_account=self.bank, amount=Decimal('80000.00'), date=date(2026, 11, 1), notes='Salary'
        )
        # Monday 2026-11-02 (weekday, fixed recurring)
        Expense.objects.create(
            user=self.user, title='House Rent', amount=Decimal('20000.00'),
            category=self.cat_housing, account=self.bank, payment_method=self.pm_upi,
            date=date(2026, 11, 2), is_recurring=True
        )
        # Saturday 2026-11-07 (weekend, discretionary with hashtags)
        Expense.objects.create(
            user=self.user, title='Beach Resort', amount=Decimal('6000.00'),
            category=self.cat_travel, account=self.cc, payment_method=self.pm_cc,
            date=date(2026, 11, 7), is_recurring=False, tags='#GoaTrip #Vacation'
        )
        # Wednesday 2026-10-14 (previous month, savings/SIP)
        Expense.objects.create(
            user=self.user, title='Nifty 50 SIP', amount=Decimal('10000.00'),
            category=self.cat_sip, account=self.bank, payment_method=self.pm_upi,
            date=date(2026, 10, 14), is_recurring=True
        )

    def test_service_multi_period_math_and_breakdowns(self):
        data = get_comprehensive_analytics(self.user, period='6m', year=2026, month=11)

        self.assertEqual(data['consumption_spend'], Decimal('26000.00'))
        self.assertEqual(data['savings_total'], Decimal('10000.00'))
        self.assertEqual(data['income_inflows'], Decimal('80000.00'))
        self.assertEqual(data['net_cash_surplus'], Decimal('44000.00'))
        self.assertEqual(data['savings_rate_pct'], 12.5)
        self.assertEqual(data['filtered_total'], Decimal('36000.00'))
        self.assertEqual(data['filtered_count'], 3)
        self.assertEqual(data['fixed_spend'], Decimal('30000.00'))
        self.assertEqual(data['discretionary_spend'], Decimal('6000.00'))
        self.assertEqual(data['weekday_spend'], Decimal('30000.00'))
        self.assertEqual(data['weekend_spend'], Decimal('6000.00'))
        self.assertEqual(data['top_merchants'][0]['title'], 'House Rent')
        self.assertEqual(data['top_tags'][0]['tag'], '#GoaTrip')
        self.assertEqual(len(data['insights']), 4)

        # Custom range scoping to November only excludes October SIP
        nov_only = get_comprehensive_analytics(
            self.user, period='custom', start_date=date(2026, 11, 1), end_date=date(2026, 11, 30)
        )
        self.assertEqual(nov_only['filtered_count'], 2)
        self.assertEqual(nov_only['savings_total'], Decimal('0.00'))

        # Account filter + FY filter
        cc_only = get_comprehensive_analytics(
            self.user, period='fy', year=2026, month=11, account_id=self.cc.id
        )
        self.assertEqual(cc_only['filtered_total'], Decimal('6000.00'))
        self.assertEqual(cc_only['filtered_count'], 1)
        self.assertEqual(cc_only['period_label'], 'FY 2026-27')

    def test_analytics_view_rendering_and_cross_user_isolation(self):
        url = reverse('tracker:analytics')
        res = self.client.get(f"{url}?period=6m&year=2026&month=11")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Spend Analytics & Reports')
        self.assertContains(res, 'analytics-trend-data')
        self.assertContains(res, 'analytics-category-data')
        self.assertContains(res, 'analytics-weekday-data')
        self.assertContains(res, 'analytics-payment-data')
        self.assertContains(res, 'House Rent')
        self.assertContains(res, '#GoaTrip')
        self.assertNotContains(res, 'Secret Yacht Rental')

        # Attempting to inject another user's account_id must not leak data
        res_foreign = self.client.get(f"{url}?period=6m&year=2026&month=11&account_id={self.other_bank.id}")
        self.assertEqual(res_foreign.status_code, 200)
        self.assertNotContains(res_foreign, 'Secret Yacht Rental')

        # Anonymous requests redirect to login
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_redesigned_transactions_ledger_filters_and_kpis(self):
        tx_url = reverse('tracker:transactions')

        # All-time ledger KPI breakdown
        res_all = self.client.get(f"{tx_url}?filter_mode=all")
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(res_all.context['consumption_total'], Decimal('26000.00'))
        self.assertEqual(res_all.context['savings_total'], Decimal('10000.00'))
        self.assertEqual(res_all.context['recurring_count'], 2)
        self.assertEqual(res_all.context['avg_amount'], Decimal('12000.00'))
        self.assertContains(res_all, 'House Rent')
        self.assertContains(res_all, 'Beach Resort')
        self.assertContains(res_all, 'Nifty 50 SIP')

        # Filter by Credit Card account
        res_cc = self.client.get(f"{tx_url}?filter_mode=all&account={self.cc.id}")
        self.assertEqual(res_cc.status_code, 200)
        self.assertEqual(res_cc.context['total_count'], 1)
        self.assertEqual(res_cc.context['total_amount'], Decimal('6000.00'))
        self.assertContains(res_cc, 'Beach Resort')
        self.assertNotContains(res_cc, 'House Rent')

        # Filter by category_type=SAVINGS
        res_sav = self.client.get(f"{tx_url}?filter_mode=all&category_type=SAVINGS")
        self.assertEqual(res_sav.status_code, 200)
        self.assertEqual(res_sav.context['total_count'], 1)
        self.assertContains(res_sav, 'Nifty 50 SIP')
        self.assertNotContains(res_sav, 'House Rent')

        # Foreign account ID cannot leak other user's transactions
        res_foreign = self.client.get(f"{tx_url}?filter_mode=all&account={self.other_bank.id}")
        self.assertEqual(res_foreign.status_code, 200)
        self.assertNotContains(res_foreign, 'Secret Yacht Rental')
        self.assertIsNone(res_foreign.context['selected_account'])

    def test_privacy_mode_api_toggle_and_css_mask(self):
        # Enable via API toggle endpoint
        res_on = self.client.post(
            reverse('tracker:api_toggle_privacy'),
            data=json.dumps({'privacy_mode': True}),
            content_type='application/json'
        )
        self.assertEqual(res_on.status_code, 200)
        self.assertTrue(res_on.json()['privacy_mode'])
        self.assertTrue(UserProfile.get_solo(self.user).privacy_mode)

        # Confirm other user's profile remains untouched (False)
        self.assertFalse(UserProfile.get_solo(self.other_user).privacy_mode)

        # Rendered pages include real CSS blur definition & active profilePrivacy=true
        res_dash = self.client.get(reverse('tracker:dashboard'))
        self.assertEqual(res_dash.status_code, 200)
        self.assertContains(res_dash, '.privacy-mask,')
        self.assertContains(res_dash, 'const profilePrivacy = true;')

        # Accounts page inherits globalApp privacyMode without local override
        res_acc = self.client.get(reverse('tracker:accounts'))
        self.assertEqual(res_acc.status_code, 200)
        self.assertNotContains(res_acc, "localStorage.getItem('tracker_privacy') === 'true'")

        # Toggle off via empty POST toggles boolean back to False
        res_off = self.client.post(reverse('tracker:api_toggle_privacy'))
        self.assertEqual(res_off.status_code, 200)
        self.assertFalse(res_off.json()['privacy_mode'])
        self.assertFalse(UserProfile.get_solo(self.user).privacy_mode)







