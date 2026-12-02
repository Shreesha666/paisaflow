import csv
import calendar
import io
import re
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Sum, Count, Q
from django.utils import timezone
from .models import (
    Expense,
    Category,
    PaymentMethod,
    MonthlyBudget,
    RecurringTemplate,
    Account,
    AccountTransfer,
    UserProfile
)
from .templatetags.currency_tags import format_inr, format_inr_compact


# -----------------------------------------------------------------------------
# Keyword Auto-Categorization Dictionary for Indian Financial Statements
# -----------------------------------------------------------------------------
AUTO_CATEGORIZE_RULES = [
    {
        'category_names': ['Groceries & Daily Essentials', 'Food & Dining'],
        'keywords': ['zepto', 'blinkit', 'instamart', 'bigbasket', 'dmart', 'd-mart', 'nature basket', 'supermarket', 'groceries', 'vegetables', 'dairy', 'milk']
    },
    {
        'category_names': ['Food Delivery & Dining Out', 'Food & Dining'],
        'keywords': ['swiggy', 'zomato', 'starbucks', 'mcdonald', 'dominos', 'pizza', 'burger', 'kfc', 'subway', 'cafe', 'chai', 'tea', 'restaurant', 'dhaba', 'bakery', 'sweets', 'toit', 'blue tokai', 'meghana']
    },
    {
        'category_names': ['Transport & Fuel', 'Transport & Commute'],
        'keywords': ['shell', 'hpcl', 'bpcl', 'indian oil', 'petrol', 'fuel', 'fastag', 'toll', 'parking', 'service station']
    },
    {
        'category_names': ['Cabs & Public Transit', 'Transport & Commute'],
        'keywords': ['uber', 'ola', 'rapido', 'metro', 'namma metro', 'auto', 'irctc', 'railway', 'indigo', 'air india', 'makemytrip']
    },
    {
        'category_names': ['Housing & Rent', 'Housing & Utilities'],
        'keywords': ['rent', 'landlord', 'maintenance', 'society', 'property tax']
    },
    {
        'category_names': ['Utilities & Bills', 'Housing & Utilities'],
        'keywords': ['electricity', 'bescom', 'tneb', 'mseb', 'power', 'water bill', 'lpg', 'indane', 'bharat gas', 'broadband', 'airtel', 'jio fiber', 'act fibernet', 'tata play']
    },
    {
        'category_names': ['Healthcare & Pharmacy', 'Healthcare & Wellness'],
        'keywords': ['apollo', 'pharmeasy', '1mg', 'tata 1mg', 'practo', 'pharmacy', 'medplus', 'hospital', 'clinic', 'diagnostics', 'dr lal', 'health', 'manipal']
    },
    {
        'category_names': ['Fitness & Sports', 'Healthcare & Wellness'],
        'keywords': ['gym', 'cult.fit', 'fitness', 'yoga', 'cult pass', 'turf']
    },
    {
        'category_names': ['Mutual Funds & SIPs', 'Savings & Investments'],
        'keywords': ['zerodha', 'groww', 'kuvera', 'camsonline', 'kfintech', 'mutual fund', 'sip', 'uti', 'sbi mf', 'hdfc amc', 'indmoney']
    },
    {
        'category_names': ['PPF, EPF & NPS', 'Fixed Deposits & Gold (SGBs)', 'Emergency Fund', 'Savings & Investments'],
        'keywords': ['ppf', 'nps', 'fixed deposit', 'recurring deposit', 'fd', 'rd', 'gold', 'sovereign gold bond', 'liquid fund', 'ppfas']
    },
    {
        'category_names': ['Subscriptions & OTT', 'Subscriptions & Bills'],
        'keywords': ['netflix', 'spotify', 'hotstar', 'prime video', 'apple', 'google storage', 'youtube premium', 'sub-']
    },
    {
        'category_names': ['Cloud, Software & AI', 'Subscriptions & Bills'],
        'keywords': ['github', 'openai', 'chatgpt', 'aws', 'adobe', 'claude']
    },
    {
        'category_names': ['Shopping & Fashion', 'Shopping & Lifestyle'],
        'keywords': ['amazon', 'flipkart', 'myntra', 'ajio', 'zara', 'h&m', 'uniqlo', 'ikea', 'lifestyle', 'shoppers stop']
    },
    {
        'category_names': ['Electronics & Gadgets', 'Shopping & Lifestyle'],
        'keywords': ['croma', 'reliance digital', 'tata cliq', 'anker', 'apple store']
    },
    {
        'category_names': ['Entertainment & Movies', 'Shopping & Lifestyle'],
        'keywords': ['movie', 'bookmyshow', 'pvr', 'inox', 'imax', 'concert']
    },
    {
        'category_names': ['Household Staff & Upkeep', 'Household & Family'],
        'keywords': ['urban company', 'maid', 'cook', 'housekeeping', 'laundry', 'dry clean', 'cleaning']
    },
]


def calculate_account_balance(account):
    """
    Computes real-time live balance or outstanding debt for a single Account.
    - BANK / CASH / WALLET:
      opening_balance + incoming_transfers/deposits - outgoing_expenses - outgoing_transfers
    - CREDIT_CARD:
      opening_balance + card_expenses - cc_bill_payments
    """
    if account.account_type == Account.TYPE_CREDIT_CARD:
        card_expenses = Expense.objects.filter(account=account).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
        bill_payments = AccountTransfer.objects.filter(
            to_account=account,
            transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT
        ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

        current_outstanding = account.opening_balance + card_expenses - bill_payments
        credit_limit = account.credit_limit or Decimal('0.00')
        available_credit = max(Decimal('0.00'), credit_limit - current_outstanding)
        utilization_pct = round(float((current_outstanding / credit_limit) * 100), 1) if credit_limit > 0 else 0.0

        return {
            'outstanding': current_outstanding,
            'available_credit': available_credit,
            'utilization_pct': utilization_pct,
            'credit_limit': credit_limit,
        }
    else:
        expenses_total = Expense.objects.filter(account=account).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
        transfers_in = AccountTransfer.objects.filter(to_account=account).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
        transfers_out = AccountTransfer.objects.filter(from_account=account).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

        current_balance = account.opening_balance + transfers_in - transfers_out - expenses_total
        return current_balance


def get_credit_card_cycle_summary(card_account, ref_date=None):
    """
    Analyzes credit card billing cycles:
    - Last Billed Statement Amount
    - Unbilled Current Cycle Spend
    - Next Payment Due Date & Countdown Days
    - Billed vs Unbilled split & utilization status
    """
    if card_account.account_type != Account.TYPE_CREDIT_CARD:
        return None

    today = ref_date or timezone.localdate()
    statement_day = card_account.statement_day or 15
    due_day = card_account.due_day or 5

    # Determine latest statement date and previous statement date
    if today.day >= statement_day:
        latest_statement_date = date(today.year, today.month, statement_day)
        prev_y, prev_m = get_previous_month(today.year, today.month)
        prev_statement_date = date(prev_y, prev_m, min(statement_day, calendar.monthrange(prev_y, prev_m)[1]))
    else:
        prev_y, prev_m = get_previous_month(today.year, today.month)
        latest_statement_date = date(prev_y, prev_m, min(statement_day, calendar.monthrange(prev_y, prev_m)[1]))
        prev_prev_y, prev_prev_m = get_previous_month(prev_y, prev_m)
        prev_statement_date = date(prev_prev_y, prev_prev_m, min(statement_day, calendar.monthrange(prev_prev_y, prev_prev_m)[1]))

    # Determine payment due date for the latest statement
    if due_day <= statement_day:
        # Due in the month following the statement date
        if latest_statement_date.month == 12:
            due_y, due_m = latest_statement_date.year + 1, 1
        else:
            due_y, due_m = latest_statement_date.year, latest_statement_date.month + 1
    else:
        due_y, due_m = latest_statement_date.year, latest_statement_date.month

    due_day_clamped = min(due_day, calendar.monthrange(due_y, due_m)[1])
    next_due_date = date(due_y, due_m, due_day_clamped)
    days_until_due = (next_due_date - today).days

    # 1. Billed Cycle Expenses: transactions between prev_statement_date + 1 and latest_statement_date
    billed_expenses = Expense.objects.filter(
        account=card_account,
        date__gt=prev_statement_date,
        date__lte=latest_statement_date
    ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

    # Payments made strictly after the latest statement date
    payments_since_statement = AccountTransfer.objects.filter(
        to_account=card_account,
        transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
        date__gt=latest_statement_date
    ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

    billed_statement_amount = max(Decimal('0.00'), billed_expenses - payments_since_statement)

    # 2. Unbilled Current Cycle Spend: transactions after latest_statement_date
    unbilled_spend = Expense.objects.filter(
        account=card_account,
        date__gt=latest_statement_date
    ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

    # Total Outstanding & Limit Math
    balance_info = calculate_account_balance(card_account)
    current_outstanding = balance_info['outstanding']
    credit_limit = balance_info['credit_limit']
    available_credit = balance_info['available_credit']
    utilization_pct = balance_info['utilization_pct']

    if utilization_pct >= 70:
        utilization_status = 'rose'
    elif utilization_pct >= 30:
        utilization_status = 'amber'
    else:
        utilization_status = 'emerald'

    return {
        'account': card_account,
        'latest_statement_date': latest_statement_date,
        'next_due_date': next_due_date,
        'days_until_due': days_until_due,
        'is_due_soon': (0 <= days_until_due <= 5),
        'is_overdue': (days_until_due < 0 and billed_statement_amount > 0),
        'billed_statement_amount': billed_statement_amount,
        'unbilled_spend': unbilled_spend,
        'current_outstanding': current_outstanding,
        'credit_limit': credit_limit,
        'available_credit': available_credit,
        'utilization_pct': utilization_pct,
        'utilization_status': utilization_status,
    }


def get_all_account_balances(user=None):
    """
    Fetches all active accounts for the user and calculates real-time balances,
    credit card cycles, and Net Liquidity metrics.
    """
    accounts = Account.objects.filter(is_active=True, user=user).order_by('account_type', 'name')

    bank_accounts = []
    cash_accounts = []
    credit_cards = []

    total_liquid_cash = Decimal('0.00')
    total_credit_debt = Decimal('0.00')

    for acc in accounts:
        if acc.account_type == Account.TYPE_BANK:
            bal = calculate_account_balance(acc)
            bank_accounts.append({'account': acc, 'balance': bal})
            if bal > 0:
                total_liquid_cash += bal
        elif acc.account_type in (Account.TYPE_CASH, Account.TYPE_WALLET):
            bal = calculate_account_balance(acc)
            cash_accounts.append({'account': acc, 'balance': bal})
            if bal > 0:
                total_liquid_cash += bal
        elif acc.account_type == Account.TYPE_CREDIT_CARD:
            cycle_info = get_credit_card_cycle_summary(acc)
            credit_cards.append(cycle_info)
            total_credit_debt += cycle_info['current_outstanding']

    net_liquid_balance = total_liquid_cash - total_credit_debt

    return {
        'bank_accounts': bank_accounts,
        'cash_accounts': cash_accounts,
        'credit_cards': credit_cards,
        'total_liquid_cash': total_liquid_cash,
        'total_credit_debt': total_credit_debt,
        'net_liquid_balance': net_liquid_balance,
    }


def get_net_liquidity_summary(user=None):
    """Convenience shortcut for Net Liquidity KPI cards."""
    data = get_all_account_balances(user=user)
    return {
        'total_liquid_cash': data['total_liquid_cash'],
        'total_credit_debt': data['total_credit_debt'],
        'net_liquid_balance': data['net_liquid_balance'],
        'bank_count': len(data['bank_accounts']),
        'card_count': len(data['credit_cards']),
    }


def get_month_date_range(year: int, month: int, cycle_start_day: int = 1):
    """
    Returns (start_date, end_date, total_days_in_cycle).
    When cycle_start_day == 1, returns the standard calendar month.
    When cycle_start_day > 1 (e.g. 5), returns [month's 5th .. next month's 4th].
    """
    _, last_day = calendar.monthrange(year, month)
    if not cycle_start_day or cycle_start_day <= 1:
        start_date = date(year, month, 1)
        end_date = date(year, month, last_day)
        return start_date, end_date, last_day

    clamped_start = min(int(cycle_start_day), last_day)
    start_date = date(year, month, clamped_start)

    if month == 12:
        next_y, next_m = year + 1, 1
    else:
        next_y, next_m = year, month + 1
    _, next_last_day = calendar.monthrange(next_y, next_m)
    next_cycle_start = date(next_y, next_m, min(int(cycle_start_day), next_last_day))
    end_date = next_cycle_start - timedelta(days=1)
    total_days = (end_date - start_date).days + 1
    return start_date, end_date, total_days


def get_previous_month(year: int, month: int):
    """Returns (prev_year, prev_month)."""
    if month == 1:
        return year - 1, 12
    return year, month - 1


def get_user_cycle_range(year: int, month: int, user=None, profile=None):
    """Resolves (start_date, end_date, total_days, cycle_start_day) using the user's profile."""
    prof = profile or (UserProfile.get_solo(user) if user else None)
    cycle_day = prof.cycle_start_day if prof else 1
    start_date, end_date, total_days = get_month_date_range(year, month, cycle_start_day=cycle_day)
    return start_date, end_date, total_days, cycle_day


def get_active_cycle_for_date(ref_date: date, cycle_start_day: int = 1):
    """Returns (cycle_year, cycle_month, start_date, end_date) for the billing cycle containing ref_date."""
    if not cycle_start_day or cycle_start_day <= 1 or ref_date.day >= cycle_start_day:
        cy, cm = ref_date.year, ref_date.month
    else:
        cy, cm = get_previous_month(ref_date.year, ref_date.month)
    start_date, end_date, _ = get_month_date_range(cy, cm, cycle_start_day=cycle_start_day)
    return cy, cm, start_date, end_date


def get_dashboard_analytics(year: int, month: int, user=None):
    """
    Computes all executive KPIs, budget pace metrics, category health, income/savings benchmarks,
    and Chart.js datasets scoped to the given user and their profile settings.
    """
    prof = UserProfile.get_solo(user) if user else None
    cycle_day = prof.cycle_start_day if prof else 1
    warn_threshold = prof.budget_warning_threshold if prof else 80
    target_income = prof.monthly_income if prof else Decimal('0.00')
    target_savings_pct = prof.target_savings_pct if prof else 20

    start_date, end_date, days_in_month = get_month_date_range(year, month, cycle_start_day=cycle_day)
    today = timezone.localdate()

    # Base query for the current cycle
    month_expenses = Expense.objects.filter(
        user=user,
        date__range=(start_date, end_date)
    ).select_related('category', 'payment_method')

    # Aggregations for Consumption vs Savings
    aggregates = month_expenses.aggregate(
        consumption_total=Sum('amount', filter=Q(category__type=Category.TYPE_EXPENSE)),
        savings_total=Sum('amount', filter=Q(category__type=Category.TYPE_SAVINGS)),
        total_count=Count('id')
    )

    consumption_spend = aggregates['consumption_total'] or Decimal('0.00')
    savings_total = aggregates['savings_total'] or Decimal('0.00')
    total_outflow = consumption_spend + savings_total
    total_transactions_count = aggregates['total_count'] or 0

    # Actual Income Deposits inside this cycle
    actual_income_inflows = AccountTransfer.objects.filter(
        user=user,
        transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
        date__range=(start_date, end_date)
    ).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

    income_base = target_income if target_income > 0 else actual_income_inflows
    if income_base > 0:
        target_savings_amount = ((income_base * Decimal(target_savings_pct)) / Decimal('100')).quantize(Decimal('0.01'))
        savings_rate_pct = round(float(savings_total / income_base) * 100, 1)
    else:
        target_savings_amount = Decimal('0.00')
        savings_rate_pct = 0.0

    if target_savings_amount > 0:
        savings_goal_progress_pct = round(float(savings_total / target_savings_amount) * 100, 1)
    else:
        savings_goal_progress_pct = 0.0

    # Prior cycle comparison
    prev_year, prev_month = get_previous_month(year, month)
    prev_start, prev_end, prev_days = get_month_date_range(prev_year, prev_month, cycle_start_day=cycle_day)
    prev_aggregates = Expense.objects.filter(
        user=user,
        date__range=(prev_start, prev_end)
    ).aggregate(
        prev_consumption=Sum('amount', filter=Q(category__type=Category.TYPE_EXPENSE)),
        prev_savings=Sum('amount', filter=Q(category__type=Category.TYPE_SAVINGS))
    )
    prev_consumption = prev_aggregates['prev_consumption'] or Decimal('0.00')
    prev_savings = prev_aggregates['prev_savings'] or Decimal('0.00')

    if prev_consumption > 0:
        spend_change_pct = round(
            float((consumption_spend - prev_consumption) / prev_consumption) * 100, 1
        )
    else:
        spend_change_pct = 0.0

    # Budget computations (Overall and Category caps)
    overall_budget_obj = MonthlyBudget.objects.filter(
        user=user, year=year, month=month, category__isnull=True
    ).first()

    category_budgets = {
        b.category_id: b.limit_amount
        for b in MonthlyBudget.objects.filter(user=user, year=year, month=month, category__isnull=False)
    }

    if overall_budget_obj:
        budget_limit = overall_budget_obj.limit_amount
    else:
        # Sum of category caps if no overall limit is explicitly set
        budget_limit = sum(category_budgets.values(), Decimal('0.00'))

    remaining_budget = budget_limit - consumption_spend
    if budget_limit > 0:
        budget_utilization_pct = round(float(consumption_spend / budget_limit) * 100, 1)
    else:
        budget_utilization_pct = 0.0

    # Safe to Spend Daily Allowance calculation
    if start_date <= today <= end_date:
        days_remaining = max(1, (end_date - today).days + 1)
        current_day_marker = (today - start_date).days + 1
    elif end_date < today:
        days_remaining = 0
        current_day_marker = days_in_month
    else:
        days_remaining = days_in_month
        current_day_marker = 0

    if days_remaining > 0 and remaining_budget > 0:
        safe_to_spend_daily = round(remaining_budget / Decimal(days_remaining), 2)
    else:
        safe_to_spend_daily = Decimal('0.00')

    # Category breakdown (for Donut chart and Budget Health bars)
    categories = Category.objects.filter(user=user).order_by('order', 'name')
    category_spend_map = {
        row['category_id']: row['total']
        for row in month_expenses.values('category_id').annotate(total=Sum('amount'))
    }

    category_health_list = []
    donut_labels = []
    donut_values = []
    donut_colors = []
    top_spending_category = None
    max_expense_val = Decimal('0.00')

    for cat in categories:
        cat_spent = category_spend_map.get(cat.id, Decimal('0.00'))
        cat_budget = category_budgets.get(cat.id, None)

        if cat.type == Category.TYPE_EXPENSE and cat_spent > max_expense_val:
            max_expense_val = cat_spent
            top_spending_category = {
                'name': cat.name,
                'amount': cat_spent,
                'icon': cat.icon,
                'color': cat.color,
                'pct_of_spend': round(float(cat_spent / consumption_spend * 100), 1) if consumption_spend > 0 else 0
            }

        # Donut chart includes categories with non-zero spend
        if cat_spent > 0:
            donut_labels.append(cat.name)
            donut_values.append(float(cat_spent))
            donut_colors.append(cat.color)

        # Calculate utilization for category health bar using dynamic warn_threshold
        if cat_budget and cat_budget > 0:
            cat_util_pct = round(float(cat_spent / cat_budget) * 100, 1)
            if cat_util_pct >= 100:
                status_color = 'rose'
                status_label = 'Over Budget'
            elif cat_util_pct >= warn_threshold:
                status_color = 'amber'
                status_label = 'Near Limit'
            else:
                status_color = 'emerald'
                status_label = 'Healthy'
        else:
            cat_util_pct = 0.0
            status_color = 'slate'
            status_label = 'No Budget Cap'

        if cat.type == Category.TYPE_SAVINGS:
            share_pct = round(float(cat_spent / total_outflow * 100), 1) if total_outflow > 0 else 0.0
        else:
            share_pct = round(float(cat_spent / consumption_spend * 100), 1) if consumption_spend > 0 else 0.0

        category_health_list.append({
            'category': cat,
            'spent': cat_spent,
            'budget': cat_budget,
            'utilization_pct': cat_util_pct,
            'share_pct': share_pct,
            'status_color': status_color,
            'status_label': status_label,
            'is_savings': (cat.type == Category.TYPE_SAVINGS)
        })

    # Sort health list: over budget first, then by spent descending
    category_health_list.sort(key=lambda x: (x['utilization_pct'] < 100, -x['spent']))

    # -------------------------------------------------------------------------
    # Chart 2: Daily Cumulative Spend vs Budget Pace Line Chart
    # -------------------------------------------------------------------------
    daily_spend_query = month_expenses.filter(
        category__type=Category.TYPE_EXPENSE
    ).values('date').annotate(day_total=Sum('amount'))
    daily_spend_map = {row['date']: row['day_total'] for row in daily_spend_query}

    # Daily spend query for previous cycle
    prev_daily_query = Expense.objects.filter(
        user=user,
        date__range=(prev_start, prev_end),
        category__type=Category.TYPE_EXPENSE
    ).values('date').annotate(day_total=Sum('amount'))
    prev_daily_map = {row['date']: row['day_total'] for row in prev_daily_query}

    pace_chart_labels = []
    pace_chart_current_cum = []
    pace_chart_prev_cum = []
    pace_chart_budget_linear = []

    curr_running_sum = Decimal('0.00')
    prev_running_sum = Decimal('0.00')

    for idx in range(days_in_month):
        cur_dt = start_date + timedelta(days=idx)
        prev_dt = prev_start + timedelta(days=idx)
        step_num = idx + 1

        pace_chart_labels.append(
            f"Day {step_num}" if cycle_day <= 1 else cur_dt.strftime('%d %b')
        )

        # Current cycle cumulative (stop adding points for future dates)
        if cur_dt > today and start_date <= today <= end_date:
            pace_chart_current_cum.append(None)
        elif start_date > today:
            pace_chart_current_cum.append(None)
        else:
            curr_running_sum += daily_spend_map.get(cur_dt, Decimal('0.00'))
            pace_chart_current_cum.append(float(curr_running_sum))

        # Previous cycle cumulative
        if prev_dt <= prev_end:
            prev_running_sum += prev_daily_map.get(prev_dt, Decimal('0.00'))
            pace_chart_prev_cum.append(float(prev_running_sum))
        else:
            pace_chart_prev_cum.append(None)

        # Linear budget pace guideline
        if budget_limit > 0:
            linear_val = (budget_limit / Decimal(days_in_month)) * Decimal(step_num)
            pace_chart_budget_linear.append(round(float(linear_val), 2))
        else:
            pace_chart_budget_linear.append(None)

    # -------------------------------------------------------------------------
    # Chart 3: 6-Month Rolling Spend vs Savings Grouped Bar Chart
    # -------------------------------------------------------------------------
    history_months = []
    cur_y, cur_m = year, month
    for _ in range(6):
        history_months.append((cur_y, cur_m))
        cur_y, cur_m = get_previous_month(cur_y, cur_m)
    history_months.reverse()

    history_labels = []
    history_spend = []
    history_savings = []

    for y, m in history_months:
        m_start, m_end, _ = get_month_date_range(y, m, cycle_start_day=cycle_day)
        m_aggs = Expense.objects.filter(user=user, date__range=(m_start, m_end)).aggregate(
            c=Sum('amount', filter=Q(category__type=Category.TYPE_EXPENSE)),
            s=Sum('amount', filter=Q(category__type=Category.TYPE_SAVINGS))
        )
        history_labels.append(calendar.month_abbr[m] + f" '{str(y)[-2:]}")
        history_spend.append(float(m_aggs['c'] or 0))
        history_savings.append(float(m_aggs['s'] or 0))

    # Upcoming recurring bills checklist
    recurring_templates = RecurringTemplate.objects.filter(user=user, is_active=True).select_related('category', 'payment_method')
    month_tag = f"{year:04d}-{month:02d}"
    recurring_status_list = []
    for tpl in recurring_templates:
        is_generated = (tpl.last_generated_month == month_tag)
        recurring_status_list.append({
            'template': tpl,
            'is_generated': is_generated,
            'is_due_soon': (tpl.day_of_month >= current_day_marker) if current_day_marker > 0 else True
        })

    # Recent transactions for quick table
    recent_transactions = month_expenses[:8]

    # Accounts & Net Liquidity Overview for Executive Dashboard
    accounts_overview = get_all_account_balances(user=user)

    return {
        'year': year,
        'month': month,
        'month_name': calendar.month_name[month],
        'month_abbr': calendar.month_abbr[month],
        'cycle_start_day': cycle_day,
        'cycle_start_date': start_date,
        'cycle_end_date': end_date,
        'budget_warning_threshold': warn_threshold,
        'target_income': target_income,
        'actual_income_inflows': actual_income_inflows,
        'target_savings_pct': target_savings_pct,
        'target_savings_amount': target_savings_amount,
        'savings_rate_pct': savings_rate_pct,
        'savings_goal_progress_pct': savings_goal_progress_pct,
        'consumption_spend': consumption_spend,
        'savings_total': savings_total,
        'total_outflow': total_outflow,
        'total_transactions_count': total_transactions_count,
        'prev_consumption': prev_consumption,
        'prev_savings': prev_savings,
        'spend_change_pct': spend_change_pct,
        'budget_limit': budget_limit,
        'remaining_budget': remaining_budget,
        'budget_utilization_pct': budget_utilization_pct,
        'safe_to_spend_daily': safe_to_spend_daily,
        'days_remaining': days_remaining,
        'top_spending_category': top_spending_category,
        'category_health_list': category_health_list,
        'recurring_status_list': recurring_status_list,
        'recent_transactions': recent_transactions,
        'accounts_overview': accounts_overview,
        # Chart JSON data
        'donut_chart_data': {
            'labels': donut_labels,
            'values': donut_values,
            'colors': donut_colors,
            'total_formatted': format_inr(consumption_spend)
        },
        'pace_chart_data': {
            'labels': pace_chart_labels,
            'current': pace_chart_current_cum,
            'previous': pace_chart_prev_cum,
            'linear_budget': pace_chart_budget_linear
        },
        'history_chart_data': {
            'labels': history_labels,
            'spend': history_spend,
            'savings': history_savings
        }
    }


def generate_recurring_expenses(year: int, month: int, user=None):
    """
    Idempotently creates Expense entries from all active RecurringTemplate objects for the specified month.
    Guarantees no duplicate generation for the same year-month.
    """
    month_tag = f"{year:04d}-{month:02d}"
    active_templates = RecurringTemplate.objects.filter(
        user=user, is_active=True
    ).select_related('category', 'payment_method', 'account')
    
    _, last_day = calendar.monthrange(year, month)
    created_count = 0

    for template in active_templates:
        if template.last_generated_month == month_tag:
            continue  # Already generated this month

        bill_day = min(template.day_of_month, last_day)
        bill_date = date(year, month, bill_day)

        Expense.objects.create(
            user=template.user,
            title=template.title,
            amount=template.amount,
            category=template.category,
            payment_method=template.payment_method,
            account=template.account,
            date=bill_date,
            is_recurring=True,
            notes=f"Auto-generated recurring bill for {calendar.month_name[month]} {year}"
        )

        template.last_generated_month = month_tag
        template.save(update_fields=['last_generated_month'])
        created_count += 1

    return created_count


def copy_budgets_from_previous_month(target_year: int, target_month: int, user=None):
    """
    Copies all budget caps (overall + category limits) from previous month to target month.
    """
    prev_y, prev_m = get_previous_month(target_year, target_month)
    prev_budgets = MonthlyBudget.objects.filter(user=user, year=prev_y, month=prev_m)

    copied_count = 0
    for b in prev_budgets:
        MonthlyBudget.objects.update_or_create(
            user=user,
            year=target_year,
            month=target_month,
            category=b.category,
            defaults={'limit_amount': b.limit_amount}
        )
        copied_count += 1

    return copied_count


def export_transactions_csv(queryset):
    """
    Exports a queryset of Expense records into a clean UTF-8 CSV with BOM for Excel/Numbers compatibility.
    """
    output = io.StringIO()
    # Write UTF-8 BOM
    output.write('\ufeff')

    writer = csv.writer(output)
    writer.writerow([
        'Date',
        'Title / Merchant',
        'Amount (INR)',
        'Category',
        'Category Type',
        'Payment Method',
        'Tags',
        'Notes',
        'Recurring',
        'Receipt Reference'
    ])

    for exp in queryset.select_related('category', 'payment_method'):
        writer.writerow([
            exp.date.strftime('%Y-%m-%d'),
            exp.title,
            f"{exp.amount:.2f}",
            exp.category.name if exp.category else '',
            exp.category.get_type_display() if exp.category else '',
            exp.payment_method.name if exp.payment_method else '',
            exp.tags,
            exp.notes,
            'Yes' if exp.is_recurring else 'No',
            exp.receipt_ref
        ])

    output.seek(0)
    return output.getvalue()


def suggest_category_for_merchant(description: str, categories_cache=None, user=None):
    """
    Matches description against keyword rules to suggest the best matching Category.
    """
    if not description:
        return None

    desc_lower = description.lower()

    if categories_cache is None:
        categories_cache = {c.name.lower(): c for c in Category.objects.filter(user=user)}

    for rule in AUTO_CATEGORIZE_RULES:
        for kw in rule['keywords']:
            if kw in desc_lower:
                candidate_names = rule.get('category_names') or [rule.get('category_name')]
                for name in candidate_names:
                    if name and name.lower() in categories_cache:
                        return categories_cache[name.lower()]

    # Fallback to Miscellaneous if available
    for key, cat in categories_cache.items():
        if 'miscellaneous' in key:
            return cat

    return None


def parse_and_categorize_statement(csv_file_text: str, user=None):
    """
    Parses bank/UPI CSV statement (handles various formats like HDFC, ICICI, SBI, UPI export).
    Returns a list of parsed row dicts with suggested categories and clean amounts.
    """
    reader = csv.reader(io.StringIO(csv_file_text))
    rows = list(reader)

    if not rows:
        return []

    # Detect header row
    header_idx = -1
    date_col = -1
    desc_col = -1
    amount_col = -1
    debit_col = -1

    for idx, row in enumerate(rows[:10]):
        row_lower = [str(c).strip().lower() for c in row]
        for col_i, col in enumerate(row_lower):
            if any(term in col for term in ['date', 'txn date', 'transaction date']):
                date_col = col_i
            if any(term in col for term in ['narration', 'description', 'remarks', 'merchant', 'details', 'particulars']):
                desc_col = col_i
            if any(term in col for term in ['amount', 'txn amount', 'transaction amount']):
                amount_col = col_i
            if any(term in col for term in ['debit', 'withdrawal', 'dr']):
                debit_col = col_i

        if (date_col != -1 and desc_col != -1 and (amount_col != -1 or debit_col != -1)):
            header_idx = idx
            break

    # If header not automatically identified, use default columns (0: date, 1: desc, 2: amount)
    if header_idx == -1:
        header_idx = 0
        date_col = 0
        desc_col = 1
        amount_col = 2

    categories_cache = {c.name.lower(): c for c in Category.objects.filter(user=user)}
    parsed_items = []

    for row in rows[header_idx + 1:]:
        if not row or len(row) <= max(date_col, desc_col):
            continue

        raw_date = row[date_col].strip()
        raw_desc = row[desc_col].strip()

        # Parse amount
        amt_str = ""
        if debit_col != -1 and len(row) > debit_col and row[debit_col].strip():
            amt_str = row[debit_col].strip()
        elif amount_col != -1 and len(row) > amount_col:
            amt_str = row[amount_col].strip()

        # Clean currency characters and commas
        clean_amt_str = re.sub(r'[^\d.]', '', amt_str)
        try:
            amount = Decimal(clean_amt_str)
            if amount <= 0:
                continue
        except (InvalidOperation, ValueError):
            continue

        # Parse date with common formats
        parsed_date = None
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d/%m/%y', '%d-%b-%Y', '%d-%b-%y'):
            try:
                parsed_date = datetime.strptime(raw_date, fmt).date()
                break
            except ValueError:
                continue

        if not parsed_date:
            parsed_date = timezone.localdate()

        suggested_category = suggest_category_for_merchant(raw_desc, categories_cache)

        parsed_items.append({
            'date': parsed_date,
            'title': raw_desc[:180],
            'amount': amount,
            'suggested_category': suggested_category,
            'raw_row': row
        })

    return parsed_items


# -----------------------------------------------------------------------------
# User Profile, Backup & Granular Reset Engine
# -----------------------------------------------------------------------------

def reset_month_data(month: int, year: int, include_budgets: bool = True, include_transfers: bool = True, profile=None, user=None) -> dict:
    """
    Resets transactional data for a specific billing cycle/month for the given user without
    touching master data, other months, categories, accounts, or templates.
    """
    owner = user if user is not None else (profile.user if profile and profile.user_id else None)
    prof = profile or UserProfile.get_solo(owner)
    cycle_day = prof.cycle_start_day if prof else 1
    start_date, end_date, _ = get_month_date_range(year, month, cycle_start_day=cycle_day)
    
    expenses_qs = Expense.objects.filter(user=owner, date__range=(start_date, end_date))
    expenses_count = expenses_qs.count()
    expenses_qs.delete()

    transfers_count = 0
    if include_transfers:
        transfers_qs = AccountTransfer.objects.filter(user=owner, date__range=(start_date, end_date))
        transfers_count = transfers_qs.count()
        transfers_qs.delete()

    budgets_count = 0
    if include_budgets:
        budgets_qs = MonthlyBudget.objects.filter(user=owner, year=year, month=month)
        budgets_count = budgets_qs.count()
        budgets_qs.delete()

    # Update audit timestamp on profile
    prof = profile or UserProfile.get_solo(owner)
    prof.last_reset_at = timezone.now()
    prof.save(update_fields=['last_reset_at'])

    return {
        'month': month,
        'year': year,
        'expenses_deleted': expenses_count,
        'transfers_deleted': transfers_count,
        'budgets_deleted': budgets_count,
        'timestamp': prof.last_reset_at,
    }


def reset_account_data(scope: str = "ledger_only", keep_categories: bool = True, keep_accounts: bool = True, profile=None, user=None) -> dict:
    """
    Granular account reset scoped strictly to the given user:
    - scope="ledger_only" (default): Wipes all transactions, transfers, and monthly budgets.
      Live account balances revert back to their opening_balance. Master definitions
      (UserProfile, Account, Category, PaymentMethod, RecurringTemplate) are kept intact.
    - scope="full_workspace": Also deletes recurring templates and resets UserProfile preferences
      to system defaults while keeping the user account.
    """
    owner = user if user is not None else (profile.user if profile and profile.user_id else None)

    expenses_qs = Expense.objects.filter(user=owner)
    expenses_count = expenses_qs.count()
    expenses_qs.delete()

    transfers_qs = AccountTransfer.objects.filter(user=owner)
    transfers_count = transfers_qs.count()
    transfers_qs.delete()

    budgets_qs = MonthlyBudget.objects.filter(user=owner)
    budgets_count = budgets_qs.count()
    budgets_qs.delete()

    templates_count = 0
    if scope == "full_workspace":
        templates_qs = RecurringTemplate.objects.filter(user=owner)
        templates_count = templates_qs.count()
        templates_qs.delete()

        prof = profile or UserProfile.get_solo(owner)
        prof.cycle_start_day = 1
        prof.monthly_income = Decimal('0.00')
        prof.target_savings_pct = 20
        prof.privacy_mode = False
        prof.table_density = UserProfile.DENSITY_COMFORTABLE
        prof.theme_preference = UserProfile.THEME_SYSTEM
        prof.budget_warning_threshold = 80
        prof.bill_reminder_days = 3
        prof.last_reset_at = timezone.now()
        prof.save()
    else:
        prof = profile or UserProfile.get_solo(owner)
        prof.last_reset_at = timezone.now()
        prof.save(update_fields=['last_reset_at'])

    return {
        'scope': scope,
        'expenses_deleted': expenses_count,
        'transfers_deleted': transfers_count,
        'budgets_deleted': budgets_count,
        'templates_deleted': templates_count,
        'timestamp': prof.last_reset_at,
    }


def generate_backup_data(user=None) -> dict:
    """
    Exports all database models (Accounts, Categories, PaymentMethods, Expenses,
    Transfers, Budgets, Recurring Templates, and User Profile) for the given user into a clean JSON dictionary.
    """
    prof = UserProfile.get_solo(user)
    
    return {
        'version': '2.4',
        'exported_at': timezone.now().isoformat(),
        'profile': {
            'full_name': prof.full_name,
            'email': prof.email,
            'phone': prof.phone,
            'city': prof.city,
            'timezone': prof.timezone,
            'cycle_start_day': prof.cycle_start_day,
            'monthly_income': str(prof.monthly_income),
            'target_savings_pct': prof.target_savings_pct,
            'privacy_mode': prof.privacy_mode,
            'table_density': prof.table_density,
            'theme_preference': prof.theme_preference,
            'budget_warning_threshold': prof.budget_warning_threshold,
            'bill_reminder_days': prof.bill_reminder_days,
            'last_reset_at': prof.last_reset_at.isoformat() if prof.last_reset_at else None,
        },
        'accounts': [
            {
                'name': acc.name,
                'account_type': acc.account_type,
                'institution': acc.institution,
                'last_four': acc.last_four,
                'opening_balance': str(acc.opening_balance),
                'credit_limit': str(acc.credit_limit) if acc.credit_limit else None,
                'statement_day': acc.statement_day,
                'due_day': acc.due_day,
                'color_hex': acc.color_hex,
                'icon_name': acc.icon_name,
                'is_active': acc.is_active,
            }
            for acc in Account.objects.filter(user=user).order_by('id')
        ],
        'categories': [
            {
                'name': cat.name,
                'type': cat.type,
                'color': cat.color,
                'icon': cat.icon,
                'description': cat.description,
                'order': cat.order,
            }
            for cat in Category.objects.filter(user=user).order_by('order', 'id')
        ],
        'payment_methods': [
            {
                'name': pm.name,
                'icon': pm.icon,
                'badge_color': pm.badge_color,
                'default_account': pm.default_account.name if pm.default_account else None,
                'is_active': pm.is_active,
            }
            for pm in PaymentMethod.objects.filter(user=user).order_by('id')
        ],
        'recurring_templates': [
            {
                'title': r.title,
                'amount': str(r.amount),
                'category': r.category.name,
                'payment_method': r.payment_method.name if r.payment_method else None,
                'account': r.account.name if r.account else None,
                'day_of_month': r.day_of_month,
                'is_active': r.is_active,
                'last_generated_month': r.last_generated_month,
            }
            for r in RecurringTemplate.objects.filter(user=user).order_by('day_of_month')
        ],
        'budgets': [
            {
                'year': b.year,
                'month': b.month,
                'category': b.category.name if b.category else None,
                'limit_amount': str(b.limit_amount),
            }
            for b in MonthlyBudget.objects.filter(user=user).order_by('year', 'month')
        ],
        'expenses': [
            {
                'date': exp.date.isoformat(),
                'title': exp.title,
                'amount': str(exp.amount),
                'category': exp.category.name,
                'payment_method': exp.payment_method.name if exp.payment_method else None,
                'account': exp.account.name if exp.account else None,
                'tags': exp.tags,
                'notes': exp.notes,
                'receipt_ref': exp.receipt_ref,
                'is_recurring': exp.is_recurring,
            }
            for exp in Expense.objects.filter(user=user).order_by('date')
        ],
        'transfers': [
            {
                'date': t.date.isoformat(),
                'transfer_type': t.transfer_type,
                'from_account': t.from_account.name if t.from_account else None,
                'to_account': t.to_account.name if t.to_account else None,
                'amount': str(t.amount),
                'notes': t.notes,
                'reference_id': t.reference_id,
            }
            for t in AccountTransfer.objects.filter(user=user).order_by('date')
        ]
    }


def provision_default_user_workspace(user, full_name: str = '', email: str = '', claim_legacy: bool = False):
    """
    Initializes a newly registered user's isolated financial workspace:
    - Creates or links UserProfile.
    - If claim_legacy=True and orphan single-user records exist, assigns them to this first user.
    - Otherwise provisions starter Categories, Payment Methods, and a Cash Wallet so the user can begin immediately.
    """
    if claim_legacy:
        legacy_profile = UserProfile.objects.filter(user__isnull=True).first()
        if legacy_profile:
            legacy_profile.user = user
            if full_name:
                legacy_profile.full_name = full_name
            if email:
                legacy_profile.email = email
            legacy_profile.save()

            Account.objects.filter(user__isnull=True).update(user=user)
            PaymentMethod.objects.filter(user__isnull=True).update(user=user)
            Category.objects.filter(user__isnull=True).update(user=user)
            Expense.objects.filter(user__isnull=True).update(user=user)
            AccountTransfer.objects.filter(user__isnull=True).update(user=user)
            MonthlyBudget.objects.filter(user__isnull=True).update(user=user)
            RecurringTemplate.objects.filter(user__isnull=True).update(user=user)
            return legacy_profile

    profile = UserProfile.get_solo(user)
    if full_name:
        profile.full_name = full_name
    if email:
        profile.email = email
    if full_name or email:
        profile.save()

    # Starter Categories (only if user has none)
    if not Category.objects.filter(user=user).exists():
        starter_categories = [
            {'name': 'Housing & Rent', 'type': Category.TYPE_EXPENSE, 'icon': 'home', 'color': '#3B82F6', 'order': 1},
            {'name': 'Utilities & Bills', 'type': Category.TYPE_EXPENSE, 'icon': 'zap', 'color': '#0EA5E9', 'order': 2},
            {'name': 'Groceries & Daily Essentials', 'type': Category.TYPE_EXPENSE, 'icon': 'shopping-cart', 'color': '#10B981', 'order': 3},
            {'name': 'Food Delivery & Dining Out', 'type': Category.TYPE_EXPENSE, 'icon': 'utensils', 'color': '#F59E0B', 'order': 4},
            {'name': 'Transport & Fuel', 'type': Category.TYPE_EXPENSE, 'icon': 'car', 'color': '#6366F1', 'order': 5},
            {'name': 'Healthcare & Pharmacy', 'type': Category.TYPE_EXPENSE, 'icon': 'heart-pulse', 'color': '#EC4899', 'order': 6},
            {'name': 'Shopping & Lifestyle', 'type': Category.TYPE_EXPENSE, 'icon': 'shopping-bag', 'color': '#E11D48', 'order': 7},
            {'name': 'Subscriptions & OTT', 'type': Category.TYPE_EXPENSE, 'icon': 'tv', 'color': '#06B6D4', 'order': 8},
            {'name': 'Mutual Funds & SIPs', 'type': Category.TYPE_SAVINGS, 'icon': 'trending-up', 'color': '#10B981', 'order': 9},
            {'name': 'Emergency Fund', 'type': Category.TYPE_SAVINGS, 'icon': 'piggy-bank', 'color': '#059669', 'order': 10},
            {'name': 'Miscellaneous', 'type': Category.TYPE_EXPENSE, 'icon': 'tag', 'color': '#64748B', 'order': 11},
        ]
        for cat in starter_categories:
            Category.objects.create(user=user, **cat)

    # Starter Cash Wallet & Payment Methods (only if user has none)
    cash_wallet = Account.objects.filter(user=user, account_type=Account.TYPE_CASH).first()
    if not Account.objects.filter(user=user).exists():
        cash_wallet = Account.objects.create(
            user=user,
            name='Cash Wallet',
            account_type=Account.TYPE_CASH,
            institution='Cash',
            opening_balance=Decimal('0.00'),
            color_hex='#10B981',
            icon_name='wallet'
        )

    if not PaymentMethod.objects.filter(user=user).exists():
        starter_methods = [
            {'name': 'UPI (GPay / PhonePe / Paytm)', 'icon': 'smartphone', 'badge_color': 'emerald', 'default_account': None},
            {'name': 'Credit Card', 'icon': 'credit-card', 'badge_color': 'violet', 'default_account': None},
            {'name': 'Debit Card', 'icon': 'credit-card', 'badge_color': 'blue', 'default_account': None},
            {'name': 'Net Banking / Auto-Debit', 'icon': 'landmark', 'badge_color': 'indigo', 'default_account': None},
            {'name': 'Cash', 'icon': 'banknote', 'badge_color': 'amber', 'default_account': cash_wallet},
        ]
        for pm in starter_methods:
            PaymentMethod.objects.create(user=user, **pm)

    return profile


def get_user_notifications(user, profile=None) -> list:
    """
    Computes live actionable alerts for the header notification bell:
    1. Overdue or due-soon credit card statements & high card utilization (>=70%).
    2. Pending/upcoming recurring bills within profile.bill_reminder_days.
    3. Current cycle budgets at or exceeding profile.budget_warning_threshold.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return []

    prof = profile or UserProfile.get_solo(user)
    today = timezone.localdate()
    alerts = []

    # 1. Credit Card Due & Utilization Alerts
    balances_data = get_all_account_balances(user=user)
    for card in balances_data.get('credit_cards', []):
        acc = card['account']
        if card['is_overdue']:
            alerts.append({
                'severity': 'rose',
                'icon': 'alert-octagon',
                'title': f"{acc.name} bill overdue",
                'subtitle': f"{format_inr(card['billed_statement_amount'])} was due {card['next_due_date'].strftime('%d %b')}",
                'url': '/accounts/',
            })
        elif card['is_due_soon'] and (card['billed_statement_amount'] > 0 or card['current_outstanding'] > 0):
            amt_due = card['billed_statement_amount'] if card['billed_statement_amount'] > 0 else card['current_outstanding']
            due_label = "today" if card['days_until_due'] == 0 else f"in {card['days_until_due']}d"
            alerts.append({
                'severity': 'amber',
                'icon': 'credit-card',
                'title': f"{acc.name} due {due_label}",
                'subtitle': f"Outstanding {format_inr(amt_due)} • Due {card['next_due_date'].strftime('%d %b')}",
                'url': '/accounts/',
            })

        if card['utilization_pct'] >= 70:
            alerts.append({
                'severity': 'rose',
                'icon': 'flame',
                'title': f"High utilization ({card['utilization_pct']}%)",
                'subtitle': f"{acc.name} exceeded 70% credit limit",
                'url': '/accounts/',
            })

    # 2. Recurring Bills Due Soon or Pending This Month
    reminder_days = prof.bill_reminder_days if prof else 3
    month_tag = f"{today.year:04d}-{today.month:02d}"
    pending_recurring = RecurringTemplate.objects.filter(
        user=user, is_active=True
    ).exclude(last_generated_month=month_tag).order_by('day_of_month')

    for tpl in pending_recurring:
        if tpl.day_of_month <= today.day + reminder_days:
            if tpl.day_of_month < today.day:
                sub = f"Scheduled {tpl.day_of_month}th • {format_inr(tpl.amount)} pending"
                sev = 'amber'
            elif tpl.day_of_month == today.day:
                sub = f"Due today • {format_inr(tpl.amount)}"
                sev = 'amber'
            else:
                days_away = tpl.day_of_month - today.day
                sub = f"Due in {days_away}d ({tpl.day_of_month}th) • {format_inr(tpl.amount)}"
                sev = 'indigo'

            alerts.append({
                'severity': sev,
                'icon': 'calendar-sync',
                'title': f"Bill: {tpl.title}",
                'subtitle': sub,
                'url': f"/recurring/?year={today.year}&month={today.month}",
            })

    # 3. Budget Threshold Alerts (Active Cycle containing today)
    warn_threshold = prof.budget_warning_threshold if prof else 80
    cycle_day = prof.cycle_start_day if prof else 1
    cy, cm, c_start, c_end = get_active_cycle_for_date(today, cycle_start_day=cycle_day)

    month_budgets = MonthlyBudget.objects.filter(
        user=user, year=cy, month=cm
    ).select_related('category')

    if month_budgets.exists():
        cat_spend = {
            row['category_id']: row['total']
            for row in Expense.objects.filter(
                user=user,
                date__range=(c_start, c_end),
                category__type=Category.TYPE_EXPENSE
            ).values('category_id').annotate(total=Sum('amount'))
        }
        total_consumption = sum(cat_spend.values(), Decimal('0.00'))

        for b in month_budgets:
            if b.limit_amount <= 0:
                continue
            spent = cat_spend.get(b.category_id, Decimal('0.00')) if b.category_id else total_consumption
            pct = round(float(spent / b.limit_amount) * 100, 1)
            label = b.category.name if b.category else "Overall Monthly Budget"
            if pct >= 100:
                alerts.append({
                    'severity': 'rose',
                    'icon': 'shield-alert',
                    'title': f"{label} exceeded ({pct}%)",
                    'subtitle': f"{format_inr(spent)} of {format_inr(b.limit_amount)} limit",
                    'url': f"/budgets/?year={cy}&month={cm}",
                })
            elif pct >= warn_threshold:
                alerts.append({
                    'severity': 'amber',
                    'icon': 'alert-triangle',
                    'title': f"{label} at {pct}%",
                    'subtitle': f"Crossed {warn_threshold}% alert threshold ({format_inr(spent)} / {format_inr(b.limit_amount)})",
                    'url': f"/budgets/?year={cy}&month={cm}",
                })

    # Order: rose first, then amber, then indigo
    priority = {'rose': 0, 'amber': 1, 'indigo': 2}
    alerts.sort(key=lambda a: priority.get(a['severity'], 3))
    return alerts


def get_account_passbook(account, entry_filter: str = 'all', query: str = '') -> dict:
    """
    Builds a chronological passbook ledger for a specific Account (Bank, Cash, Wallet, or Credit Card)
    with running balances starting from account.opening_balance.
    """
    is_cc = (account.account_type == Account.TYPE_CREDIT_CARD)
    raw_entries = []

    expenses = Expense.objects.filter(account=account).select_related('category', 'payment_method')
    for exp in expenses:
        raw_entries.append({
            'id': f"exp-{exp.id}",
            'obj_id': exp.id,
            'kind': 'EXPENSE',
            'date': exp.date,
            'created_at': exp.created_at,
            'title': exp.title,
            'subtitle': exp.category.name if exp.category else 'Expense',
            'badge': 'Card Spend' if is_cc else 'Expense',
            'badge_color': exp.category.color if exp.category else '#64748B',
            'reference': exp.receipt_ref or (exp.payment_method.name if exp.payment_method else ''),
            'delta': exp.amount if is_cc else -exp.amount,
            'debit': exp.amount,
            'credit': Decimal('0.00'),
        })

    transfers = AccountTransfer.objects.filter(
        Q(from_account=account) | Q(to_account=account)
    ).select_related('from_account', 'to_account')

    for tr in transfers:
        if tr.to_account_id == account.id:
            if is_cc:
                badge = 'Bill Payment'
                subtitle = f"From {tr.from_account.name}" if tr.from_account else 'Card Payment'
                delta = -tr.amount
            else:
                badge = 'Deposit' if tr.transfer_type == AccountTransfer.TYPE_INCOME_DEPOSIT else 'Transfer In'
                subtitle = f"From {tr.from_account.name}" if tr.from_account else 'External Deposit'
                delta = tr.amount
            raw_entries.append({
                'id': f"tr-in-{tr.id}",
                'obj_id': tr.id,
                'kind': tr.transfer_type,
                'date': tr.date,
                'created_at': tr.created_at,
                'title': tr.notes or tr.get_transfer_type_display(),
                'subtitle': subtitle,
                'badge': badge,
                'badge_color': '#10B981',
                'reference': tr.reference_id,
                'delta': delta,
                'debit': Decimal('0.00'),
                'credit': tr.amount,
            })
        elif tr.from_account_id == account.id:
            badge = 'CC Payment' if tr.transfer_type == AccountTransfer.TYPE_CC_BILL_PAYMENT else 'Transfer Out'
            subtitle = f"To {tr.to_account.name}" if tr.to_account else 'External Outflow'
            raw_entries.append({
                'id': f"tr-out-{tr.id}",
                'obj_id': tr.id,
                'kind': tr.transfer_type,
                'date': tr.date,
                'created_at': tr.created_at,
                'title': tr.notes or tr.get_transfer_type_display(),
                'subtitle': subtitle,
                'badge': badge,
                'badge_color': '#6366F1' if tr.transfer_type == AccountTransfer.TYPE_SELF_TRANSFER else '#F59E0B',
                'reference': tr.reference_id,
                'delta': -tr.amount,
                'debit': tr.amount,
                'credit': Decimal('0.00'),
            })

    # Compute running balance oldest -> newest before applying display filters
    raw_entries.sort(key=lambda e: (e['date'], e['created_at'], e['id']))

    running = account.opening_balance
    total_debits = Decimal('0.00')
    total_credits = Decimal('0.00')

    for entry in raw_entries:
        running += entry['delta']
        entry['running_balance'] = running
        total_debits += entry['debit']
        total_credits += entry['credit']

    # Reverse for newest-first display
    display_entries = list(reversed(raw_entries))

    if entry_filter == 'expenses':
        display_entries = [e for e in display_entries if e['kind'] == 'EXPENSE']
    elif entry_filter == 'inflows':
        display_entries = [e for e in display_entries if e['credit'] > 0]
    elif entry_filter == 'transfers':
        display_entries = [e for e in display_entries if e['kind'] != 'EXPENSE']

    if query:
        q_lower = query.lower()
        display_entries = [
            e for e in display_entries
            if q_lower in (e['title'] or '').lower()
            or q_lower in (e['subtitle'] or '').lower()
            or q_lower in (e['reference'] or '').lower()
        ]

    return {
        'entries': display_entries,
        'total_count': len(raw_entries),
        'filtered_count': len(display_entries),
        'opening_balance': account.opening_balance,
        'closing_balance': running,
        'total_debits': total_debits,
        'total_credits': total_credits,
        'is_credit_card': is_cc,
    }


def get_comprehensive_analytics(
    user,
    period: str = '6m',
    year: int = None,
    month: int = None,
    start_date: date = None,
    end_date: date = None,
    category_type: str = 'all',
    account_id: int = None,
) -> dict:
    """
    Computes deep multi-period spend intelligence & reporting analytics for the user:
    - Monthly Income vs Consumption vs Savings trajectory
    - Category leaderboard with average ticket size & share %
    - Day-of-week (Mon-Sun) & Weekday vs Weekend spending pattern
    - Payment Method & Account Rail distribution
    - Fixed (Recurring) vs Discretionary split
    - Top Merchants / Payees & #Tag insights
    - Automated narrative insights
    """
    today = timezone.localdate()
    ref_y = year or today.year
    ref_m = month or today.month
    _, ref_last_day = calendar.monthrange(ref_y, ref_m)

    prof = UserProfile.get_solo(user)
    cycle_day = prof.cycle_start_day if prof else 1

    # 1. Resolve Period Range
    if period == 'this_month':
        range_start, range_end, _ = get_month_date_range(ref_y, ref_m, cycle_start_day=cycle_day)
        period_label = f"{calendar.month_name[ref_m]} {ref_y}"
    elif period == '3m':
        cy, cm = ref_y, ref_m
        for _ in range(2):
            cy, cm = get_previous_month(cy, cm)
        range_start = date(cy, cm, 1)
        range_end = date(ref_y, ref_m, ref_last_day)
        period_label = "Last 3 Months"
    elif period == '12m':
        cy, cm = ref_y, ref_m
        for _ in range(11):
            cy, cm = get_previous_month(cy, cm)
        range_start = date(cy, cm, 1)
        range_end = date(ref_y, ref_m, ref_last_day)
        period_label = "Last 12 Months"
    elif period == 'fy':
        fy_start_y = ref_y if ref_m >= 4 else ref_y - 1
        range_start = date(fy_start_y, 4, 1)
        range_end = date(fy_start_y + 1, 3, 31)
        period_label = f"FY {fy_start_y}-{str(fy_start_y + 1)[-2:]}"
    elif period == 'all':
        earliest_exp = Expense.objects.filter(user=user).order_by('date').values_list('date', flat=True).first()
        earliest_tr = AccountTransfer.objects.filter(user=user).order_by('date').values_list('date', flat=True).first()
        candidates = [d for d in (earliest_exp, earliest_tr) if d is not None]
        range_start = min(candidates) if candidates else date(ref_y, ref_m, 1)
        range_end = max(today, date(ref_y, ref_m, ref_last_day))
        period_label = "All Time"
    elif period == 'custom' and start_date and end_date:
        if start_date > end_date:
            start_date, end_date = end_date, start_date
        range_start, range_end = start_date, end_date
        period_label = f"{range_start.strftime('%d %b %Y')} – {range_end.strftime('%d %b %Y')}"
    else:
        period = '6m'
        cy, cm = ref_y, ref_m
        for _ in range(5):
            cy, cm = get_previous_month(cy, cm)
        range_start = date(cy, cm, 1)
        range_end = date(ref_y, ref_m, ref_last_day)
        period_label = "Last 6 Months"

    total_days = max(1, (range_end - range_start).days + 1)

    # 2. Base Querysets
    base_expenses = Expense.objects.filter(
        user=user,
        date__range=(range_start, range_end)
    ).select_related('category', 'payment_method', 'account')

    if account_id:
        base_expenses = base_expenses.filter(account_id=account_id)

    summary_aggs = base_expenses.aggregate(
        consumption_total=Sum('amount', filter=Q(category__type=Category.TYPE_EXPENSE)),
        savings_total=Sum('amount', filter=Q(category__type=Category.TYPE_SAVINGS)),
        total_count=Count('id')
    )
    consumption_spend = summary_aggs['consumption_total'] or Decimal('0.00')
    savings_total = summary_aggs['savings_total'] or Decimal('0.00')
    total_outflow = consumption_spend + savings_total

    # Income deposits in range
    income_qs = AccountTransfer.objects.filter(
        user=user,
        transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
        date__range=(range_start, range_end)
    )
    if account_id:
        income_qs = income_qs.filter(to_account_id=account_id)
    income_inflows = income_qs.aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

    net_cash_surplus = income_inflows - total_outflow
    if income_inflows > 0:
        savings_rate_pct = round(float(savings_total / income_inflows) * 100, 1)
    elif total_outflow > 0:
        savings_rate_pct = round(float(savings_total / total_outflow) * 100, 1)
    else:
        savings_rate_pct = 0.0

    # Scope detailed breakdowns if category_type filter applied
    filtered_expenses = base_expenses
    if category_type == Category.TYPE_EXPENSE:
        filtered_expenses = filtered_expenses.filter(category__type=Category.TYPE_EXPENSE)
    elif category_type == Category.TYPE_SAVINGS:
        filtered_expenses = filtered_expenses.filter(category__type=Category.TYPE_SAVINGS)

    filtered_aggs = filtered_expenses.aggregate(
        total=Sum('amount'),
        cnt=Count('id'),
        recurring_sum=Sum('amount', filter=Q(is_recurring=True)),
        discretionary_sum=Sum('amount', filter=Q(is_recurring=False)),
    )
    filtered_total = filtered_aggs['total'] or Decimal('0.00')
    filtered_count = filtered_aggs['cnt'] or 0
    fixed_spend = filtered_aggs['recurring_sum'] or Decimal('0.00')
    discretionary_spend = filtered_aggs['discretionary_sum'] or Decimal('0.00')

    fixed_pct = round(float(fixed_spend / filtered_total) * 100, 1) if filtered_total > 0 else 0.0
    discretionary_pct = round(100.0 - fixed_pct, 1) if filtered_total > 0 else 0.0
    avg_tx_amount = (filtered_total / Decimal(filtered_count)).quantize(Decimal('0.01')) if filtered_count > 0 else Decimal('0.00')
    daily_avg_spend = (consumption_spend / Decimal(total_days)).quantize(Decimal('0.01'))

    largest_expense = filtered_expenses.order_by('-amount', '-date').first()

    # 3. Monthly Trend (Income vs Consumption vs Savings)
    months_seq = []
    cy, cm = range_start.year, range_start.month
    while (cy, cm) <= (range_end.year, range_end.month):
        months_seq.append((cy, cm))
        if cm == 12:
            cy, cm = cy + 1, 1
        else:
            cm += 1
    if len(months_seq) > 24:
        months_seq = months_seq[-24:]
    num_months = max(1, len(months_seq))
    monthly_avg_spend = (consumption_spend / Decimal(num_months)).quantize(Decimal('0.01'))

    monthly_exp_map = {}
    for row in base_expenses.values('date__year', 'date__month').annotate(
        cons=Sum('amount', filter=Q(category__type=Category.TYPE_EXPENSE)),
        sav=Sum('amount', filter=Q(category__type=Category.TYPE_SAVINGS)),
    ):
        monthly_exp_map[(row['date__year'], row['date__month'])] = (
            float(row['cons'] or 0),
            float(row['sav'] or 0),
        )

    monthly_inc_map = {}
    for row in income_qs.values('date__year', 'date__month').annotate(inc=Sum('amount')):
        monthly_inc_map[(row['date__year'], row['date__month'])] = float(row['inc'] or 0)

    trend_labels = []
    trend_consumption = []
    trend_savings = []
    trend_income = []
    for y, m in months_seq:
        trend_labels.append(f"{calendar.month_abbr[m]} '{str(y)[-2:]}")
        c_val, s_val = monthly_exp_map.get((y, m), (0.0, 0.0))
        trend_consumption.append(c_val)
        trend_savings.append(s_val)
        trend_income.append(monthly_inc_map.get((y, m), 0.0))

    # 4. Category Leaderboard
    category_rows = []
    for row in filtered_expenses.values(
        'category_id', 'category__name', 'category__type', 'category__color', 'category__icon'
    ).annotate(
        total=Sum('amount'),
        tx_count=Count('id'),
    ).order_by('-total'):
        tot = row['total'] or Decimal('0.00')
        cnt = row['tx_count'] or 0
        category_rows.append({
            'id': row['category_id'],
            'name': row['category__name'],
            'type': row['category__type'],
            'color': row['category__color'] or '#64748B',
            'icon': row['category__icon'] or 'tag',
            'total': tot,
            'tx_count': cnt,
            'avg': (tot / Decimal(cnt)).quantize(Decimal('0.01')) if cnt > 0 else Decimal('0.00'),
            'pct': round(float(tot / filtered_total) * 100, 1) if filtered_total > 0 else 0.0,
        })

    # 5. Payment Method & Account Breakdown
    payment_method_rows = []
    for row in filtered_expenses.values(
        'payment_method__name', 'payment_method__badge_color'
    ).annotate(total=Sum('amount'), tx_count=Count('id')).order_by('-total'):
        tot = row['total'] or Decimal('0.00')
        payment_method_rows.append({
            'name': row['payment_method__name'] or 'Unspecified',
            'color': row['payment_method__badge_color'] or 'slate',
            'total': tot,
            'tx_count': row['tx_count'],
            'pct': round(float(tot / filtered_total) * 100, 1) if filtered_total > 0 else 0.0,
        })

    account_rows = []
    for row in filtered_expenses.values(
        'account_id', 'account__name', 'account__account_type', 'account__color_hex'
    ).annotate(total=Sum('amount'), tx_count=Count('id')).order_by('-total'):
        tot = row['total'] or Decimal('0.00')
        account_rows.append({
            'id': row['account_id'],
            'name': row['account__name'] or 'Unlinked Account',
            'account_type': row['account__account_type'] or '',
            'color': row['account__color_hex'] or '#64748B',
            'total': tot,
            'tx_count': row['tx_count'],
            'pct': round(float(tot / filtered_total) * 100, 1) if filtered_total > 0 else 0.0,
        })

    # 6. Day-of-Week Pattern, Top Merchants, & Tags (single efficient values_list pass)
    weekday_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    weekday_totals = [Decimal('0.00')] * 7
    weekday_counts = [0] * 7
    merchant_stats = {}
    tag_stats = {}

    for txn_date, amt, raw_title, raw_tags in filtered_expenses.values_list('date', 'amount', 'title', 'tags'):
        wd = txn_date.weekday()
        weekday_totals[wd] += amt
        weekday_counts[wd] += 1

        m_key = (raw_title or 'Unknown').strip()
        m_lower = m_key.lower()
        if m_lower not in merchant_stats:
            merchant_stats[m_lower] = {
                'title': m_key,
                'total': Decimal('0.00'),
                'count': 0,
                'last_date': txn_date,
            }
        merchant_stats[m_lower]['total'] += amt
        merchant_stats[m_lower]['count'] += 1
        if txn_date > merchant_stats[m_lower]['last_date']:
            merchant_stats[m_lower]['last_date'] = txn_date

        if raw_tags:
            for part in re.split(r'[,\s]+', raw_tags.strip()):
                clean_tag = part.strip()
                if not clean_tag:
                    continue
                if not clean_tag.startswith('#'):
                    clean_tag = f"#{clean_tag}"
                tag_key = clean_tag.lower()
                if tag_key not in tag_stats:
                    tag_stats[tag_key] = {'tag': clean_tag, 'total': Decimal('0.00'), 'count': 0}
                tag_stats[tag_key]['total'] += amt
                tag_stats[tag_key]['count'] += 1

    top_merchants = sorted(merchant_stats.values(), key=lambda x: (-x['total'], -x['count']))[:10]
    for m in top_merchants:
        m['avg'] = (m['total'] / Decimal(m['count'])).quantize(Decimal('0.01'))
        m['pct'] = round(float(m['total'] / filtered_total) * 100, 1) if filtered_total > 0 else 0.0

    top_tags = sorted(tag_stats.values(), key=lambda x: (-x['total'], -x['count']))[:10]
    for t in top_tags:
        t['pct'] = round(float(t['total'] / filtered_total) * 100, 1) if filtered_total > 0 else 0.0

    weekday_spend = sum(weekday_totals[:5], Decimal('0.00'))
    weekend_spend = sum(weekday_totals[5:], Decimal('0.00'))
    weekend_pct = round(float(weekend_spend / filtered_total) * 100, 1) if filtered_total > 0 else 0.0

    peak_wd_idx = max(range(7), key=lambda i: weekday_totals[i]) if filtered_total > 0 else 0
    peak_day_name = weekday_names[peak_wd_idx]
    peak_day_total = weekday_totals[peak_wd_idx]

    # 7. Automated Smart Insights
    insights = []
    if filtered_total > 0:
        if category_rows:
            top_c = category_rows[0]
            insights.append({
                'tone': 'indigo',
                'icon': 'layers',
                'title': f"Top bucket: {top_c['name']} ({top_c['pct']}%)",
                'detail': f"{format_inr(top_c['total'])} across {top_c['tx_count']} txns (avg {format_inr(top_c['avg'])}).",
            })
        insights.append({
            'tone': 'amber' if weekend_pct >= 35 else 'emerald',
            'icon': 'calendar',
            'title': f"Peak spend day: {peak_day_name}s",
            'detail': f"{format_inr(peak_day_total)} total on {peak_day_name}s • Weekends make up {weekend_pct}% of spend.",
        })
        insights.append({
            'tone': 'indigo',
            'icon': 'repeat',
            'title': f"Fixed vs Discretionary: {fixed_pct}% / {discretionary_pct}%",
            'detail': f"{format_inr(fixed_spend)} recurring commitments vs {format_inr(discretionary_spend)} variable spend.",
        })
        if payment_method_rows:
            top_pm = payment_method_rows[0]
            insights.append({
                'tone': 'emerald',
                'icon': 'credit-card',
                'title': f"Primary rail: {top_pm['name']}",
                'detail': f"{top_pm['pct']}% of volume ({format_inr(top_pm['total'])}) routed through this rail.",
            })

    return {
        'period': period,
        'period_label': period_label,
        'range_start': range_start,
        'range_end': range_end,
        'total_days': total_days,
        'num_months': num_months,
        'category_type': category_type,
        'consumption_spend': consumption_spend,
        'savings_total': savings_total,
        'total_outflow': total_outflow,
        'income_inflows': income_inflows,
        'net_cash_surplus': net_cash_surplus,
        'savings_rate_pct': savings_rate_pct,
        'filtered_total': filtered_total,
        'filtered_count': filtered_count,
        'avg_tx_amount': avg_tx_amount,
        'daily_avg_spend': daily_avg_spend,
        'monthly_avg_spend': monthly_avg_spend,
        'largest_expense': largest_expense,
        'fixed_spend': fixed_spend,
        'discretionary_spend': discretionary_spend,
        'fixed_pct': fixed_pct,
        'discretionary_pct': discretionary_pct,
        'category_rows': category_rows,
        'payment_method_rows': payment_method_rows,
        'account_rows': account_rows,
        'top_merchants': top_merchants,
        'top_tags': top_tags,
        'weekday_spend': weekday_spend,
        'weekend_spend': weekend_spend,
        'weekend_pct': weekend_pct,
        'peak_day_name': peak_day_name,
        'peak_day_total': peak_day_total,
        'insights': insights,
        # Chart.js JSON payloads
        'trend_chart_data': {
            'labels': trend_labels,
            'income': trend_income,
            'consumption': trend_consumption,
            'savings': trend_savings,
        },
        'category_chart_data': {
            'labels': [c['name'] for c in category_rows[:8]],
            'values': [float(c['total']) for c in category_rows[:8]],
            'colors': [c['color'] for c in category_rows[:8]],
        },
        'weekday_chart_data': {
            'labels': weekday_names,
            'values': [float(v) for v in weekday_totals],
            'counts': weekday_counts,
        },
        'payment_chart_data': {
            'labels': [p['name'] for p in payment_method_rows[:6]],
            'values': [float(p['total']) for p in payment_method_rows[:6]],
        },
    }

