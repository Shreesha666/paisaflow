import calendar
import json
from datetime import date, datetime
from decimal import Decimal

from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.http import HttpResponse, JsonResponse
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash, views as auth_views
from django.contrib.auth.decorators import login_required, login_not_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.db.models import Q, Sum, Count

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
from .forms import (
    ExpenseForm,
    MonthlyBudgetForm,
    RecurringTemplateForm,
    CSVUploadForm,
    CategoryForm,
    PaymentMethodForm,
    AccountForm,
    IncomeDepositForm,
    TransferForm,
    CCBillPaymentForm,
    UserProfileForm,
    ResetMonthConfirmForm,
    ResetAccountConfirmForm,
    UserSignupForm,
    PaisaFlowAuthenticationForm
)
from .services import (
    get_dashboard_analytics,
    generate_recurring_expenses,
    copy_budgets_from_previous_month,
    export_transactions_csv,
    parse_and_categorize_statement,
    format_inr,
    get_previous_month,
    get_month_date_range,
    get_user_cycle_range,
    get_all_account_balances,
    calculate_account_balance,
    get_credit_card_cycle_summary,
    get_net_liquidity_summary,
    get_account_passbook,
    get_comprehensive_analytics,
    reset_month_data,
    reset_account_data,
    generate_backup_data,
    provision_default_user_workspace
)


class PaisaFlowLoginView(auth_views.LoginView):
    """Custom login view supporting remember-me session persistence."""
    template_name = 'registration/login.html'
    authentication_form = PaisaFlowAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        remember_me = form.cleaned_data.get('remember_me', True)
        response = super().form_valid(form)
        if remember_me:
            self.request.session.set_expiry(1209600)  # 14 days
        else:
            self.request.session.set_expiry(0)  # Browser close
        return response


@login_not_required
def signup_view(request):
    """Handles new user registration and provisions an isolated workspace."""
    if request.user.is_authenticated:
        return redirect('tracker:dashboard')

    if request.method == 'POST':
        form = UserSignupForm(request.POST)
        if form.is_valid():
            is_first_legacy_user = (
                User.objects.count() == 0
                and UserProfile.objects.filter(user__isnull=True).exists()
            )
            user = form.save(commit=False)
            email = form.cleaned_data.get('email', '')
            full_name = form.cleaned_data.get('full_name', '').strip()
            name_parts = full_name.split(None, 1)
            user.email = email
            user.first_name = name_parts[0] if name_parts else ''
            user.last_name = name_parts[1] if len(name_parts) > 1 else ''
            user.save()

            provision_default_user_workspace(
                user,
                full_name=full_name,
                email=email,
                claim_legacy=is_first_legacy_user
            )
            login(request, user)
            messages.success(request, f"Welcome to PaisaFlow, {full_name or user.username}!")
            return redirect('tracker:dashboard')
    else:
        form = UserSignupForm()

    return render(request, 'registration/signup.html', {'form': form})


def get_nav_date_context(request):
    """Helper to extract selected year and month from GET or fallback to current."""
    now = timezone.localdate()
    try:
        year = int(request.GET.get('year', now.year))
        month = int(request.GET.get('month', now.month))
    except (ValueError, TypeError):
        year, month = now.year, now.month

    if month < 1:
        month = 1
    elif month > 12:
        month = 12

    # Calculate previous and next months for navigation buttons
    prev_year, prev_month = get_previous_month(year, month)
    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    user = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
    cycle_start, cycle_end, _, cycle_day = get_user_cycle_range(year, month, user=user)

    return {
        'year': year,
        'month': month,
        'month_name': calendar.month_name[month],
        'month_abbr': calendar.month_abbr[month],
        'prev_year': prev_year,
        'prev_month': prev_month,
        'next_year': next_year,
        'next_month': next_month,
        'is_current_month': (year == now.year and month == now.month),
        'cycle_start_day': cycle_day,
        'cycle_start_date': cycle_start,
        'cycle_end_date': cycle_end,
        'is_custom_cycle': (cycle_day > 1),
    }


@login_required
def dashboard_view(request):
    """Executive Dashboard with 4 KPIs, interactive Chart.js widgets, and quick action widgets."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']

    analytics = get_dashboard_analytics(year, month, user=request.user)
    quick_form = ExpenseForm(user=request.user, initial={'date': timezone.localdate()})

    context = {
        **nav_ctx,
        'analytics': analytics,
        'quick_form': quick_form,
        'categories': Category.objects.filter(user=request.user),
        'payment_methods': PaymentMethod.objects.filter(user=request.user, is_active=True),
    }
    return render(request, 'tracker/dashboard.html', context)


@login_required
def transactions_list_view(request):
    """
    Searchable, filterable transactions ledger with multi-select category, payment method,
    date ranges, amounts, and bulk deletion.
    """
    nav_ctx = get_nav_date_context(request)
    now = timezone.localdate()

    queryset = Expense.objects.filter(user=request.user).select_related('category', 'payment_method', 'account')

    # Filtering logic
    filter_mode = request.GET.get('filter_mode', 'month')  # 'month', 'custom', 'all'
    if filter_mode not in ('month', 'custom', 'all'):
        filter_mode = 'month'

    if filter_mode == 'month':
        queryset = queryset.filter(date__range=(
            nav_ctx['cycle_start_date'],
            nav_ctx['cycle_end_date']
        ))
    elif filter_mode == 'custom':
        start_date_str = request.GET.get('start_date', '')
        end_date_str = request.GET.get('end_date', '')
        if start_date_str:
            try:
                start_dt = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                queryset = queryset.filter(date__gte=start_dt)
            except ValueError:
                pass
        if end_date_str:
            try:
                end_dt = datetime.strptime(end_date_str, '%Y-%m-%d').date()
                queryset = queryset.filter(date__lte=end_dt)
            except ValueError:
                pass

    # Category filter (multi-select)
    raw_category_ids = request.GET.getlist('category')
    category_ids = [int(c) for c in raw_category_ids if c.isdigit()]
    if category_ids:
        queryset = queryset.filter(category_id__in=category_ids)

    # Category Type filter (EXPENSE vs SAVINGS)
    category_type = request.GET.get('category_type', '').strip()
    if category_type in (Category.TYPE_EXPENSE, Category.TYPE_SAVINGS):
        queryset = queryset.filter(category__type=category_type)
    else:
        category_type = ''

    # Account filter (scoped strictly to user's accounts)
    user_accounts = Account.objects.filter(user=request.user, is_active=True).order_by('account_type', 'name')
    raw_account_id = request.GET.get('account', '').strip()
    selected_account = None
    if raw_account_id.isdigit():
        cand_id = int(raw_account_id)
        if user_accounts.filter(id=cand_id).exists():
            selected_account = cand_id
            queryset = queryset.filter(account_id=cand_id)

    # Payment method filter
    payment_method_id = request.GET.get('payment_method', '').strip()
    selected_payment_method = None
    if payment_method_id.isdigit():
        selected_payment_method = int(payment_method_id)
        queryset = queryset.filter(payment_method_id=selected_payment_method)

    # Recurring filter
    recurring_only = request.GET.get('recurring') in ('1', 'true', 'yes')
    if recurring_only:
        queryset = queryset.filter(is_recurring=True)

    # Min/Max Amount filter
    min_amount = request.GET.get('min_amount', '').strip()
    if min_amount:
        try:
            queryset = queryset.filter(amount__gte=Decimal(min_amount))
        except Exception:
            min_amount = ''

    max_amount = request.GET.get('max_amount', '').strip()
    if max_amount:
        try:
            queryset = queryset.filter(amount__lte=Decimal(max_amount))
        except Exception:
            max_amount = ''

    # Keyword search
    query = request.GET.get('q', '').strip()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query) |
            Q(notes__icontains=query) |
            Q(tags__icontains=query) |
            Q(receipt_ref__icontains=query)
        )

    # Sorting
    sort_by = request.GET.get('sort', '-date')
    valid_sorts = ['-date', 'date', '-amount', 'amount', 'title', '-title']
    if sort_by in valid_sorts:
        queryset = queryset.order_by(sort_by, '-created_at')
    else:
        sort_by = '-date'
        queryset = queryset.order_by('-date', '-created_at')

    # Ledger KPI summary aggregates
    aggs = queryset.aggregate(
        total=Sum('amount'),
        total_cnt=Count('id'),
        consumption=Sum('amount', filter=Q(category__type=Category.TYPE_EXPENSE)),
        savings=Sum('amount', filter=Q(category__type=Category.TYPE_SAVINGS)),
        recurring_cnt=Count('id', filter=Q(is_recurring=True)),
        recurring_sum=Sum('amount', filter=Q(is_recurring=True)),
    )
    total_amount = aggs['total'] or Decimal('0.00')
    total_count = aggs['total_cnt'] or 0
    consumption_total = aggs['consumption'] or Decimal('0.00')
    savings_total = aggs['savings'] or Decimal('0.00')
    recurring_count = aggs['recurring_cnt'] or 0
    recurring_total = aggs['recurring_sum'] or Decimal('0.00')
    avg_amount = (total_amount / Decimal(total_count)).quantize(Decimal('0.01')) if total_count > 0 else Decimal('0.00')

    # Pagination (25 entries per page)
    paginator = Paginator(queryset, 25)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Preserve GET parameters for pagination & CSV export links
    query_params = request.GET.copy()
    if 'page' in query_params:
        query_params.pop('page')

    active_filter_count = (
        len(category_ids)
        + (1 if selected_payment_method else 0)
        + (1 if selected_account else 0)
        + (1 if category_type else 0)
        + (1 if recurring_only else 0)
        + (1 if min_amount else 0)
        + (1 if max_amount else 0)
    )

    context = {
        **nav_ctx,
        'page_obj': page_obj,
        'expenses': page_obj.object_list,
        'total_amount': total_amount,
        'total_count': total_count,
        'consumption_total': consumption_total,
        'savings_total': savings_total,
        'recurring_count': recurring_count,
        'recurring_total': recurring_total,
        'avg_amount': avg_amount,
        'categories': Category.objects.filter(user=request.user),
        'payment_methods': PaymentMethod.objects.filter(user=request.user, is_active=True),
        'accounts': user_accounts,
        'selected_categories': category_ids,
        'selected_payment_method': selected_payment_method,
        'selected_account': selected_account,
        'selected_category_type': category_type,
        'recurring_only': recurring_only,
        'search_query': query,
        'sort_by': sort_by,
        'filter_mode': filter_mode,
        'start_date': request.GET.get('start_date', ''),
        'end_date': request.GET.get('end_date', ''),
        'min_amount': min_amount,
        'max_amount': max_amount,
        'active_filter_count': active_filter_count,
        'query_string': query_params.urlencode(),
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/transactions.html', context)


@login_required
def expense_create_modal_view(request):
    """Handles adding a new expense via Slide-over drawer (AJAX/Fetch or standard POST)."""
    if request.method == 'POST':
        form = ExpenseForm(request.POST, user=request.user)
        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')

        if form.is_valid():
            expense = form.save(commit=False)
            expense.user = request.user
            if not expense.account and expense.payment_method and expense.payment_method.default_account:
                expense.account = expense.payment_method.default_account
            expense.save()
            messages.success(request, f"Added ₹{expense.amount} for '{expense.title}'")
            if is_ajax:
                return JsonResponse({
                    'status': 'success',
                    'message': f"Added ₹{expense.amount} for '{expense.title}'",
                    'expense': {
                        'id': expense.id,
                        'title': expense.title,
                        'amount': float(expense.amount),
                        'formatted_amount': format_inr(expense.amount),
                        'category': expense.category.name,
                        'category_color': expense.category.color,
                        'date': expense.date.strftime('%Y-%m-%d')
                    }
                })
            next_url = request.POST.get('next', 'tracker:dashboard')
            return redirect(next_url)
        else:
            if is_ajax:
                return JsonResponse({'status': 'error', 'errors': form.errors}, status=400)
            messages.error(request, "Please correct the errors in the expense form.")
    return redirect('tracker:dashboard')


@login_required
def expense_edit_modal_view(request, pk):
    """Handles editing an existing expense."""
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')

    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=expense, user=request.user)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.user = request.user
            if not expense.account and expense.payment_method and expense.payment_method.default_account:
                expense.account = expense.payment_method.default_account
            expense.save()
            messages.success(request, f"Updated expense '{expense.title}'")
            if is_ajax:
                return JsonResponse({
                    'status': 'success',
                    'message': f"Updated expense '{expense.title}'",
                    'expense': {
                        'id': expense.id,
                        'title': expense.title,
                        'amount': float(expense.amount),
                        'formatted_amount': format_inr(expense.amount),
                        'category': expense.category.name,
                        'date': expense.date.strftime('%Y-%m-%d')
                    }
                })
            next_url = request.POST.get('next', 'tracker:transactions')
            return redirect(next_url)
        else:
            if is_ajax:
                return JsonResponse({'status': 'error', 'errors': form.errors}, status=400)
            messages.error(request, "Failed to update expense. Check form values.")
    else:
        # GET returns expense JSON for Alpine drawer populate
        return JsonResponse({
            'id': expense.id,
            'title': expense.title,
            'amount': str(expense.amount),
            'category_id': expense.category_id,
            'payment_method_id': expense.payment_method_id,
            'account_id': expense.account_id or '',
            'date': expense.date.strftime('%Y-%m-%d'),
            'tags': expense.tags,
            'notes': expense.notes,
            'receipt_ref': expense.receipt_ref,
            'is_recurring': expense.is_recurring,
        })
    return redirect('tracker:transactions')


@login_required
@require_POST
def expense_delete_view(request, pk):
    """Deletes an expense item."""
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    title = expense.title
    amount = expense.amount
    expense.delete()
    messages.success(request, f"Deleted '{title}' (₹{amount})")
    
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'status': 'success', 'message': f"Deleted '{title}'"})
    
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'tracker:transactions'
    return redirect(next_url)


@login_required
@require_POST
def expense_bulk_delete_view(request):
    """Deletes multiple selected expense items."""
    selected_ids = request.POST.getlist('selected_ids')
    if selected_ids:
        deleted_count, _ = Expense.objects.filter(id__in=selected_ids, user=request.user).delete()
        messages.success(request, f"Successfully deleted {deleted_count} selected transactions.")
    else:
        messages.warning(request, "No transactions were selected for deletion.")
    
    next_url = request.POST.get('next') or 'tracker:transactions'
    return redirect(next_url)


@login_required
def budget_planner_view(request):
    """Budget Planner: sets overall monthly limit and individual category limits."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']

    if request.method == 'POST':
        # Overall cap
        overall_limit_str = request.POST.get('overall_limit', '').strip()
        if overall_limit_str:
            try:
                overall_limit = Decimal(overall_limit_str)
                MonthlyBudget.objects.update_or_create(
                    user=request.user,
                    year=year,
                    month=month,
                    category=None,
                    defaults={'limit_amount': overall_limit}
                )
            except Exception:
                pass
        else:
            MonthlyBudget.objects.filter(user=request.user, year=year, month=month, category__isnull=True).delete()

        # Category caps
        for cat in Category.objects.filter(user=request.user, type=Category.TYPE_EXPENSE):
            cat_limit_str = request.POST.get(f"category_limit_{cat.id}", '').strip()
            if cat_limit_str:
                try:
                    cat_limit = Decimal(cat_limit_str)
                    MonthlyBudget.objects.update_or_create(
                        user=request.user,
                        year=year,
                        month=month,
                        category=cat,
                        defaults={'limit_amount': cat_limit}
                    )
                except Exception:
                    pass
            else:
                MonthlyBudget.objects.filter(user=request.user, year=year, month=month, category=cat).delete()

        messages.success(request, f"Updated budgets for {calendar.month_name[month]} {year}")
        return redirect(f"{request.path}?year={year}&month={month}")

    # Fetch current budgets
    overall_budget = MonthlyBudget.objects.filter(user=request.user, year=year, month=month, category__isnull=True).first()
    category_budgets = {
        b.category_id: b.limit_amount
        for b in MonthlyBudget.objects.filter(user=request.user, year=year, month=month, category__isnull=False)
    }

    # Fetch cycle's actual spend per category
    spend_query = Expense.objects.filter(
        user=request.user,
        date__range=(nav_ctx['cycle_start_date'], nav_ctx['cycle_end_date'])
    ).values('category_id').annotate(total=Sum('amount'))
    spend_map = {row['category_id']: row['total'] for row in spend_query}

    expense_categories = Category.objects.filter(user=request.user, type=Category.TYPE_EXPENSE)
    category_budget_rows = []
    total_allocated_category_caps = Decimal('0.00')
    total_actual_spend = Decimal('0.00')

    for cat in expense_categories:
        limit = category_budgets.get(cat.id, None)
        spent = spend_map.get(cat.id, Decimal('0.00'))
        total_actual_spend += spent

        if limit:
            total_allocated_category_caps += limit
            util_pct = round(float(spent / limit) * 100, 1)
        else:
            util_pct = 0.0

        category_budget_rows.append({
            'category': cat,
            'limit': limit,
            'spent': spent,
            'util_pct': util_pct,
            'remaining': (limit - spent) if limit else None
        })

    overall_limit_val = overall_budget.limit_amount if overall_budget else total_allocated_category_caps
    warn_threshold = UserProfile.get_solo(request.user).budget_warning_threshold

    context = {
        **nav_ctx,
        'overall_budget': overall_budget,
        'overall_limit_val': overall_limit_val,
        'budget_warning_threshold': warn_threshold,
        'category_budget_rows': category_budget_rows,
        'total_allocated_category_caps': total_allocated_category_caps,
        'total_actual_spend': total_actual_spend,
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/budgets.html', context)


@login_required
@require_POST
def budget_copy_previous_view(request):
    """1-Click Copy Previous Month's Budgets."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']

    copied = copy_budgets_from_previous_month(year, month, user=request.user)
    if copied > 0:
        messages.success(request, f"Successfully cloned {copied} budget caps from previous month into {calendar.month_name[month]} {year}.")
    else:
        messages.warning(request, "No budget records found in the previous month to copy.")

    return redirect(f"/budgets/?year={year}&month={month}")


@login_required
def recurring_bills_view(request):
    """Recurring bills management and template editor."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']
    
    if request.method == 'POST':
        form = RecurringTemplateForm(request.POST, user=request.user)
        if form.is_valid():
            tpl = form.save(commit=False)
            tpl.user = request.user
            if not tpl.account and tpl.payment_method and tpl.payment_method.default_account:
                tpl.account = tpl.payment_method.default_account
            tpl.save()
            messages.success(request, f"Created recurring bill template for '{tpl.title}'")
            return redirect(f"{reverse('tracker:recurring')}?year={year}&month={month}")
        else:
            messages.error(request, "Please correct errors in recurring template form.")
    else:
        form = RecurringTemplateForm(user=request.user)

    templates = RecurringTemplate.objects.filter(user=request.user).select_related('category', 'payment_method').all()
    total_recurring_monthly = templates.filter(is_active=True).aggregate(t=Sum('amount'))['t'] or Decimal('0.00')

    context = {
        **nav_ctx,
        'form': form,
        'templates': templates,
        'total_recurring_monthly': total_recurring_monthly,
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/recurring.html', context)


@login_required
def recurring_edit_view(request, pk):
    """Handles editing an existing recurring bill template."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']
    tpl = get_object_or_404(RecurringTemplate, pk=pk, user=request.user)

    if request.method == 'POST':
        form = RecurringTemplateForm(request.POST, instance=tpl, user=request.user)
        if form.is_valid():
            tpl = form.save(commit=False)
            tpl.user = request.user
            if tpl.payment_method and tpl.payment_method.default_account:
                tpl.account = tpl.payment_method.default_account
            tpl.save()
            messages.success(request, f"Updated recurring template '{tpl.title}'")
            return redirect(f"{reverse('tracker:recurring')}?year={year}&month={month}")
        else:
            messages.error(request, "Failed to update recurring template. Please check the values.")
            return redirect(f"{reverse('tracker:recurring')}?year={year}&month={month}")
    else:
        # GET returns JSON for instant Alpine populate
        return JsonResponse({
            'id': tpl.id,
            'title': tpl.title,
            'amount': str(tpl.amount),
            'category_id': tpl.category_id,
            'payment_method_id': tpl.payment_method_id or '',
            'day_of_month': tpl.day_of_month,
            'is_active': tpl.is_active,
        })


@login_required
@require_POST
def recurring_delete_view(request, pk):
    """Deletes a recurring template."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']
    tpl = get_object_or_404(RecurringTemplate, pk=pk, user=request.user)
    title = tpl.title
    tpl.delete()
    messages.success(request, f"Deleted recurring template '{title}'")
    return redirect(f"{reverse('tracker:recurring')}?year={year}&month={month}")


@login_required
@require_POST
def recurring_toggle_view(request, pk):
    """Toggles active/paused status of a recurring template."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']
    tpl = get_object_or_404(RecurringTemplate, pk=pk, user=request.user)
    tpl.is_active = not tpl.is_active
    tpl.save(update_fields=['is_active'])
    status = "Activated" if tpl.is_active else "Paused"
    messages.info(request, f"{status} recurring template '{tpl.title}'")
    return redirect(f"{reverse('tracker:recurring')}?year={year}&month={month}")


@login_required
@require_POST
def recurring_generate_view(request):
    """1-Click Generation of Recurring Bills for selected month."""
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']

    created_count = generate_recurring_expenses(year, month, user=request.user)
    if created_count > 0:
        messages.success(request, f"Generated {created_count} recurring bills for {calendar.month_name[month]} {year}.")
    else:
        messages.info(request, f"All recurring bills for {calendar.month_name[month]} {year} have already been generated.")

    next_url = request.POST.get('next') or f"/?year={year}&month={month}"
    return redirect(next_url)


@login_required
def categories_view(request):
    """Directory of financial categories and payment methods with management modals."""
    nav_ctx = get_nav_date_context(request)
    
    categories = Category.objects.filter(user=request.user).annotate(
        tx_count=Count('expenses'),
        total_spent=Sum('expenses__amount')
    ).order_by('type', 'order', 'name')

    payment_methods = PaymentMethod.objects.filter(user=request.user).annotate(
        tx_count=Count('expenses'),
        total_spent=Sum('expenses__amount')
    ).order_by('name')

    context = {
        **nav_ctx,
        'categories': categories,
        'payment_methods': payment_methods,
        'category_form': CategoryForm(user=request.user),
        'payment_method_form': PaymentMethodForm(user=request.user),
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/categories.html', context)


@login_required
@require_POST
def category_create_view(request):
    """Creates a new financial category."""
    form = CategoryForm(request.POST, user=request.user)
    if form.is_valid():
        cat = form.save(commit=False)
        cat.user = request.user
        cat.save()
        messages.success(request, f"Added category '{cat.name}'")
    else:
        messages.error(request, f"Failed to add category: {form.errors.as_text()}")
    
    next_url = request.POST.get('next') or reverse('tracker:categories')
    return redirect(next_url)


@login_required
def category_edit_view(request, pk):
    """Edits an existing category."""
    cat = get_object_or_404(Category, pk=pk, user=request.user)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=cat, user=request.user)
        if form.is_valid():
            cat = form.save(commit=False)
            cat.user = request.user
            cat.save()
            messages.success(request, f"Updated category '{cat.name}'")
        else:
            messages.error(request, "Failed to update category. Please verify input.")
        next_url = request.POST.get('next') or reverse('tracker:categories')
        return redirect(next_url)
    else:
        return JsonResponse({
            'id': cat.id,
            'name': cat.name,
            'type': cat.type,
            'icon': cat.icon,
            'color': cat.color,
            'description': cat.description,
            'order': cat.order,
        })


@login_required
@require_POST
def category_delete_view(request, pk):
    """Deletes a category if it has no associated expenses or cascades safely."""
    cat = get_object_or_404(Category, pk=pk, user=request.user)
    name = cat.name
    tx_count = cat.expenses.count()
    if tx_count > 0:
        messages.warning(request, f"Cannot delete '{name}' because it contains {tx_count} transactions. Please reassign transactions first.")
    else:
        cat.delete()
        messages.success(request, f"Deleted category '{name}'")
    next_url = request.POST.get('next') or reverse('tracker:categories')
    return redirect(next_url)


@login_required
@require_POST
def payment_method_create_view(request):
    """Creates a new payment method rail."""
    form = PaymentMethodForm(request.POST, user=request.user)
    if form.is_valid():
        pm = form.save(commit=False)
        pm.user = request.user
        pm.save()
        messages.success(request, f"Added payment method '{pm.name}'")
    else:
        messages.error(request, f"Failed to add payment method: {form.errors.as_text()}")
    next_url = request.POST.get('next') or reverse('tracker:categories')
    return redirect(next_url)


@login_required
def payment_method_edit_view(request, pk):
    """Edits a payment method rail."""
    pm = get_object_or_404(PaymentMethod, pk=pk, user=request.user)
    if request.method == 'POST':
        form = PaymentMethodForm(request.POST, instance=pm, user=request.user)
        if form.is_valid():
            pm = form.save(commit=False)
            pm.user = request.user
            pm.save()
            messages.success(request, f"Updated payment method '{pm.name}'")
        else:
            messages.error(request, "Failed to update payment method.")
        next_url = request.POST.get('next') or reverse('tracker:categories')
        return redirect(next_url)
    else:
        return JsonResponse({
            'id': pm.id,
            'name': pm.name,
            'icon': pm.icon,
            'badge_color': pm.badge_color,
            'is_active': pm.is_active,
        })


@login_required
@require_POST
def payment_method_delete_view(request, pk):
    """Deletes a payment method."""
    pm = get_object_or_404(PaymentMethod, pk=pk, user=request.user)
    name = pm.name
    tx_count = pm.expenses.count()
    if tx_count > 0:
        messages.warning(request, f"Cannot delete '{name}' because it is linked to {tx_count} transactions.")
    else:
        pm.delete()
        messages.success(request, f"Deleted payment method '{name}'")
    next_url = request.POST.get('next') or reverse('tracker:categories')
    return redirect(next_url)


# -----------------------------------------------------------------------------
# ACCOUNTS, CARDS & CASH FLOW TRANSFERS
# -----------------------------------------------------------------------------
@login_required
def accounts_view(request):
    """
    Accounts & Cards Dashboard:
    - Net Liquidity KPI cards (Total Cash, Card Debt, Net Balance)
    - Bank & Cash Accounts Grid (with live balances)
    - Credit Cards Section (with cycle analysis, utilization, due dates, 1-click pay)
    - Recent Transfers Ledger
    """
    nav_ctx = get_nav_date_context(request)
    balances_data = get_all_account_balances(user=request.user)
    recent_transfers = AccountTransfer.objects.filter(
        user=request.user
    ).select_related('from_account', 'to_account').order_by('-date', '-created_at')[:15]

    bank_count = len(balances_data.get('bank_accounts', []))
    cash_count = len(balances_data.get('cash_accounts', []))
    card_count = len(balances_data.get('credit_cards', []))
    liquid_accounts_count = bank_count + cash_count
    total_accounts_count = liquid_accounts_count + card_count

    context = {
        **nav_ctx,
        **balances_data,
        'bank_count': bank_count,
        'cash_count': cash_count,
        'card_count': card_count,
        'liquid_accounts_count': liquid_accounts_count,
        'total_accounts_count': total_accounts_count,
        'recent_transfers': recent_transfers,
        'account_form': AccountForm(user=request.user),
        'deposit_form': IncomeDepositForm(user=request.user, initial={'date': timezone.localdate()}),
        'transfer_form': TransferForm(user=request.user, initial={'date': timezone.localdate()}),
        'cc_payment_form': CCBillPaymentForm(user=request.user, initial={'date': timezone.localdate()}),
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/accounts.html', context)


@login_required
def account_detail_view(request, pk):
    """Running Passbook Statement & Drilldown for a single Bank, Cash, or Credit Card account."""
    nav_ctx = get_nav_date_context(request)
    acc = get_object_or_404(Account, pk=pk, user=request.user)

    entry_filter = request.GET.get('type', 'all')
    query = request.GET.get('q', '').strip()
    passbook = get_account_passbook(acc, entry_filter=entry_filter, query=query)
    cycle_summary = get_credit_card_cycle_summary(acc) if acc.account_type == Account.TYPE_CREDIT_CARD else None

    context = {
        **nav_ctx,
        'account': acc,
        'passbook': passbook,
        'cycle_summary': cycle_summary,
        'entry_filter': entry_filter,
        'passbook_query': query,
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate(), 'account': acc}),
    }
    return render(request, 'tracker/account_detail.html', context)


@login_required
def analytics_report_view(request):
    """Comprehensive multi-period Spend Analytics & Insights report."""
    nav_ctx = get_nav_date_context(request)
    year = nav_ctx['year']
    month = nav_ctx['month']

    period = request.GET.get('period', '6m')
    category_type = request.GET.get('category_type', 'all')
    if category_type not in ('all', Category.TYPE_EXPENSE, Category.TYPE_SAVINGS):
        category_type = 'all'

    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    parsed_start = None
    parsed_end = None
    if start_date_str and end_date_str:
        try:
            parsed_start = date.fromisoformat(start_date_str)
            parsed_end = date.fromisoformat(end_date_str)
        except ValueError:
            parsed_start = None
            parsed_end = None

    user_accounts = Account.objects.filter(user=request.user, is_active=True).order_by('account_type', 'name')
    raw_account_id = request.GET.get('account_id', '').strip()
    selected_account_id = None
    if raw_account_id:
        try:
            cand_id = int(raw_account_id)
            if user_accounts.filter(id=cand_id).exists():
                selected_account_id = cand_id
        except ValueError:
            selected_account_id = None

    analytics = get_comprehensive_analytics(
        user=request.user,
        period=period,
        year=year,
        month=month,
        start_date=parsed_start,
        end_date=parsed_end,
        category_type=category_type,
        account_id=selected_account_id,
    )

    context = {
        **nav_ctx,
        'analytics': analytics,
        'accounts': user_accounts,
        'selected_account_id': selected_account_id,
        'period_options': [
            ('this_month', 'This Cycle'),
            ('3m', '3M'),
            ('6m', '6M'),
            ('fy', 'FY'),
            ('12m', '12M'),
            ('all', 'All Time'),
        ],
        'category_type_options': [
            ('all', 'All Outflows'),
            (Category.TYPE_EXPENSE, 'Consumption Only'),
            (Category.TYPE_SAVINGS, 'Savings & SIPs Only'),
        ],
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/analytics.html', context)


@login_required
@require_POST
def account_create_view(request):
    """Creates a new Bank Account, Credit Card, or Cash Wallet."""
    form = AccountForm(request.POST, user=request.user)
    if form.is_valid():
        acc = form.save(commit=False)
        acc.user = request.user
        acc.save()
        messages.success(request, f"Created {acc.get_account_type_display()} '{acc.name}'")
    else:
        messages.error(request, f"Failed to create account: {form.errors.as_text()}")
    next_url = request.POST.get('next') or reverse('tracker:accounts')
    return redirect(next_url)


@login_required
def account_edit_view(request, pk):
    """Edits an existing Account."""
    acc = get_object_or_404(Account, pk=pk, user=request.user)
    if request.method == 'POST':
        form = AccountForm(request.POST, instance=acc, user=request.user)
        if form.is_valid():
            acc = form.save(commit=False)
            acc.user = request.user
            acc.save()
            messages.success(request, f"Updated account '{acc.name}'")
        else:
            messages.error(request, "Failed to update account. Please check input values.")
        next_url = request.POST.get('next') or reverse('tracker:accounts')
        return redirect(next_url)
    else:
        return JsonResponse({
            'id': acc.id,
            'name': acc.name,
            'account_type': acc.account_type,
            'institution': acc.institution,
            'last_four': acc.last_four,
            'opening_balance': str(acc.opening_balance),
            'credit_limit': str(acc.credit_limit) if acc.credit_limit else '',
            'statement_day': acc.statement_day or '',
            'due_day': acc.due_day or '',
            'color_hex': acc.color_hex,
            'icon_name': acc.icon_name,
            'is_active': acc.is_active,
        })


@login_required
@require_POST
def account_delete_view(request, pk):
    """Deletes an account if it has no linked expenses or transfers."""
    acc = get_object_or_404(Account, pk=pk, user=request.user)
    name = acc.name
    exp_count = acc.expenses.count()
    tr_count = acc.transfers_from.count() + acc.transfers_to.count()
    if exp_count > 0 or tr_count > 0:
        messages.warning(request, f"Cannot delete '{name}' because it contains {exp_count} transactions and {tr_count} transfers. Deactivate it instead.")
    else:
        acc.delete()
        messages.success(request, f"Deleted account '{name}'")
    next_url = request.POST.get('next') or reverse('tracker:accounts')
    return redirect(next_url)


@login_required
@require_POST
def account_deposit_view(request):
    """Records an external income or cash deposit into a Bank/Cash account."""
    form = IncomeDepositForm(request.POST, user=request.user)
    if form.is_valid():
        to_acc = form.cleaned_data['to_account']
        amt = form.cleaned_data['amount']
        d = form.cleaned_data['date']
        notes = form.cleaned_data['notes']
        ref = form.cleaned_data['reference_id']

        AccountTransfer.objects.create(
            user=request.user,
            transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
            to_account=to_acc,
            amount=amt,
            date=d,
            notes=notes or "Income / Deposit",
            reference_id=ref
        )
        messages.success(request, f"Deposited ₹{amt} into '{to_acc.name}'")
    else:
        messages.error(request, "Failed to record deposit. Please check input values.")
    next_url = request.POST.get('next') or reverse('tracker:accounts')
    return redirect(next_url)


@login_required
@require_POST
def account_transfer_view(request):
    """Records an internal transfer between two liquid accounts (e.g. Bank to Bank or Bank to Cash)."""
    form = TransferForm(request.POST, user=request.user)
    if form.is_valid():
        from_acc = form.cleaned_data['from_account']
        to_acc = form.cleaned_data['to_account']
        amt = form.cleaned_data['amount']
        d = form.cleaned_data['date']
        notes = form.cleaned_data['notes']

        if from_acc == to_acc:
            messages.error(request, "Source and destination accounts cannot be the same.")
        else:
            AccountTransfer.objects.create(
                user=request.user,
                transfer_type=AccountTransfer.TYPE_SELF_TRANSFER,
                from_account=from_acc,
                to_account=to_acc,
                amount=amt,
                date=d,
                notes=notes or f"Transfer from {from_acc.name} to {to_acc.name}"
            )
            messages.success(request, f"Transferred ₹{amt} from '{from_acc.name}' to '{to_acc.name}'")
    else:
        messages.error(request, "Failed to process transfer. Please check input values.")
    next_url = request.POST.get('next') or reverse('tracker:accounts')
    return redirect(next_url)


@login_required
@require_POST
def cc_bill_payment_view(request):
    """
    Settles a credit card bill from a bank account.
    CRITICAL: Reduces bank cash and reduces card outstanding debt.
    EXCLUDED from monthly consumption expense totals to prevent double counting.
    """
    form = CCBillPaymentForm(request.POST, user=request.user)
    if form.is_valid():
        from_acc = form.cleaned_data['from_account']
        to_acc = form.cleaned_data['to_account']
        amt = form.cleaned_data['amount']
        d = form.cleaned_data['date']
        notes = form.cleaned_data['notes']
        ref = form.cleaned_data['reference_id']

        AccountTransfer.objects.create(
            user=request.user,
            transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
            from_account=from_acc,
            to_account=to_acc,
            amount=amt,
            date=d,
            notes=notes or f"Credit Card Bill Payment for {to_acc.name}",
            reference_id=ref
        )
        messages.success(request, f"Paid ₹{amt} towards '{to_acc.name}' from '{from_acc.name}' (Zero double-counting applied)")
    else:
        messages.error(request, "Failed to process card payment. Please verify fields.")
    next_url = request.POST.get('next') or reverse('tracker:accounts')
    return redirect(next_url)


@login_required
def api_account_info_view(request, pk):
    """Returns real-time account balance / available credit for dynamic UI widgets."""
    acc = get_object_or_404(Account, pk=pk, user=request.user)
    if acc.account_type == Account.TYPE_CREDIT_CARD:
        cycle_info = get_credit_card_cycle_summary(acc)
        return JsonResponse({
            'id': acc.id,
            'name': acc.name,
            'type': acc.account_type,
            'outstanding': float(cycle_info['current_outstanding']),
            'formatted_outstanding': format_inr(cycle_info['current_outstanding']),
            'available_credit': float(cycle_info['available_credit']),
            'formatted_available_credit': format_inr(cycle_info['available_credit']),
            'credit_limit': float(cycle_info['credit_limit']),
            'utilization_pct': cycle_info['utilization_pct'],
            'billed_amount': float(cycle_info['billed_statement_amount']),
            'formatted_billed_amount': format_inr(cycle_info['billed_statement_amount']),
        })
    else:
        balance = calculate_account_balance(acc)
        return JsonResponse({
            'id': acc.id,
            'name': acc.name,
            'type': acc.account_type,
            'balance': float(balance),
            'formatted_balance': format_inr(balance),
        })


@login_required
def csv_export_view(request):
    """Exports filtered transactions as a UTF-8 CSV with BOM."""
    nav_ctx = get_nav_date_context(request)
    queryset = Expense.objects.filter(user=request.user).select_related('category', 'payment_method')

    # Apply date filters
    filter_mode = request.GET.get('filter_mode', 'month')
    if filter_mode == 'month':
        queryset = queryset.filter(date__range=(nav_ctx['cycle_start_date'], nav_ctx['cycle_end_date']))
    elif filter_mode == 'custom':
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)

    # Category and query filters
    cat_ids = request.GET.getlist('category')
    if cat_ids:
        queryset = queryset.filter(category_id__in=cat_ids)
    
    q = request.GET.get('q', '').strip()
    if q:
        queryset = queryset.filter(
            Q(title__icontains=q) | Q(notes__icontains=q) | Q(tags__icontains=q)
        )

    csv_data = export_transactions_csv(queryset.order_by('-date'))
    filename = f"expenses_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    
    response = HttpResponse(csv_data, content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
def csv_import_view(request):
    """
    CSV Import statement wizard:
    Step 1: Upload CSV and preview auto-categorized rows.
    Step 2: Commit confirmed rows to database.
    """
    nav_ctx = get_nav_date_context(request)
    categories = Category.objects.filter(user=request.user).order_by('name')
    payment_methods = PaymentMethod.objects.filter(user=request.user, is_active=True)

    if request.method == 'POST' and 'commit_import' in request.POST:
        # Step 2: Commit rows
        count = int(request.POST.get('row_count', 0))
        created = 0
        user_cat_ids = set(categories.values_list('id', flat=True))
        user_pm_map = {pm.id: pm for pm in payment_methods.select_related('default_account')}

        for i in range(count):
            if request.POST.get(f'include_{i}') == '1':
                title = request.POST.get(f'title_{i}', '').strip()
                amt_str = request.POST.get(f'amount_{i}', '').strip()
                date_str = request.POST.get(f'date_{i}', '').strip()
                cat_id = request.POST.get(f'category_{i}')
                pay_id = request.POST.get(f'payment_method_{i}')

                if title and amt_str and cat_id and str(cat_id).isdigit() and int(cat_id) in user_cat_ids:
                    try:
                        amt = Decimal(amt_str)
                        txn_date = datetime.strptime(date_str, '%Y-%m-%d').date()
                        pm_obj = user_pm_map.get(int(pay_id)) if pay_id and str(pay_id).isdigit() else None
                        Expense.objects.create(
                            user=request.user,
                            title=title,
                            amount=amt,
                            date=txn_date,
                            category_id=int(cat_id),
                            payment_method=pm_obj,
                            account=pm_obj.default_account if pm_obj else None,
                            notes="Imported via statement CSV"
                        )
                        created += 1
                    except Exception:
                        continue

        messages.success(request, f"Successfully imported {created} transactions into your ledger.")
        return redirect('tracker:transactions')

    elif request.method == 'POST':
        # Step 1: Upload file and parse
        upload_form = CSVUploadForm(request.POST, request.FILES, user=request.user)
        if upload_form.is_valid():
            csv_file = request.FILES['csv_file']
            default_pay = upload_form.cleaned_data.get('default_payment_method')
            
            try:
                content = csv_file.read().decode('utf-8-sig', errors='ignore')
                preview_items = parse_and_categorize_statement(content, user=request.user)
                
                if not preview_items:
                    messages.warning(request, "No valid transaction rows could be parsed from the CSV.")
                    return redirect('tracker:import_export')

                context = {
                    **nav_ctx,
                    'preview_items': preview_items,
                    'default_payment_method': default_pay,
                    'categories': categories,
                    'payment_methods': payment_methods,
                    'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
                }
                return render(request, 'tracker/import_preview.html', context)
            except Exception as e:
                messages.error(request, f"Error reading CSV file: {str(e)}")
                return redirect('tracker:import_export')

    upload_form = CSVUploadForm(user=request.user)
    context = {
        **nav_ctx,
        'upload_form': upload_form,
        'categories': categories,
        'payment_methods': payment_methods,
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/import_export.html', context)


# -----------------------------------------------------------------------------
# User Profile, Password & Account Reset Controls Views
# -----------------------------------------------------------------------------

@login_required
def profile_view(request):
    """
    User Profile & Account Controls Hub:
    - Tab 1: Profile details, cycle start day, financial targets, preferences
    - Tab 2: Password change, session status, privacy mode
    - Tab 3: Granular Reset Month, Danger Zone Reset Account, and Full JSON Backup
    """
    nav_ctx = get_nav_date_context(request)
    year, month = nav_ctx['year'], nav_ctx['month']
    profile = UserProfile.get_solo(request.user)

    active_tab = request.GET.get('tab', 'profile')

    profile_form = UserProfileForm(instance=profile, user=request.user)
    password_form = PasswordChangeForm(user=request.user)
    
    reset_month_form = ResetMonthConfirmForm(initial={
        'year': year,
        'month': month,
        'include_budgets': True,
        'include_transfers': True,
    })
    reset_account_form = ResetAccountConfirmForm()

    # Previews for confirmation modals
    start_date, end_date = nav_ctx['cycle_start_date'], nav_ctx['cycle_end_date']
    month_expense_count = Expense.objects.filter(user=request.user, date__range=(start_date, end_date)).count()
    month_transfer_count = AccountTransfer.objects.filter(user=request.user, date__range=(start_date, end_date)).count()
    month_budget_count = MonthlyBudget.objects.filter(user=request.user, year=year, month=month).count()

    total_expense_count = Expense.objects.filter(user=request.user).count()
    total_transfer_count = AccountTransfer.objects.filter(user=request.user).count()
    total_budget_count = MonthlyBudget.objects.filter(user=request.user).count()
    total_account_count = Account.objects.filter(user=request.user).count()

    context = {
        **nav_ctx,
        'profile': profile,
        'active_tab': active_tab,
        'profile_form': profile_form,
        'password_form': password_form,
        'reset_month_form': reset_month_form,
        'reset_account_form': reset_account_form,
        'month_expense_count': month_expense_count,
        'month_transfer_count': month_transfer_count,
        'month_budget_count': month_budget_count,
        'total_expense_count': total_expense_count,
        'total_transfer_count': total_transfer_count,
        'total_budget_count': total_budget_count,
        'total_account_count': total_account_count,
        'quick_form': ExpenseForm(user=request.user, initial={'date': timezone.localdate()}),
    }
    return render(request, 'tracker/profile.html', context)


@login_required
@require_POST
def profile_update_view(request):
    """Updates user profile information, cycle defaults, and UI preferences."""
    profile = UserProfile.get_solo(request.user)
    form = UserProfileForm(request.POST, instance=profile, user=request.user)
    if form.is_valid():
        updated = form.save()
        if updated.email and request.user.email != updated.email:
            request.user.email = updated.email
            request.user.save(update_fields=['email'])
        messages.success(request, "Profile settings and financial targets updated successfully.")
    else:
        messages.error(request, "Failed to update profile. Please correct highlighted errors.")
    return redirect('tracker:profile')


@login_required
@require_POST
def api_toggle_privacy_view(request):
    """Persists header / quick-toggle privacy blur state to UserProfile."""
    profile = UserProfile.get_solo(request.user)
    desired_state = not profile.privacy_mode
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
        if 'privacy_mode' in payload:
            desired_state = bool(payload['privacy_mode'])
    except (ValueError, TypeError, UnicodeDecodeError):
        pass

    profile.privacy_mode = desired_state
    profile.save(update_fields=['privacy_mode', 'updated_at'])
    return JsonResponse({'privacy_mode': profile.privacy_mode})


@login_required
@require_POST
def password_change_view(request):
    """Changes password for the logged-in user and maintains active session auth hash."""
    form = PasswordChangeForm(user=request.user, data=request.POST)
    if form.is_valid():
        form.save()
        update_session_auth_hash(request, form.user)
        messages.success(request, "Your password has been changed successfully.")
    else:
        for field, errors in form.errors.items():
            for err in errors:
                messages.error(request, f"{field.replace('_', ' ').capitalize()}: {err}")
    return redirect(reverse('tracker:profile') + '?tab=security')


@login_required
@require_POST
def reset_month_view(request):
    """Executes granular reset of a single month's transactions, transfers, and budget caps."""
    form = ResetMonthConfirmForm(request.POST)
    if form.is_valid():
        y = form.cleaned_data['year']
        m = form.cleaned_data['month']
        inc_b = form.cleaned_data['include_budgets']
        inc_t = form.cleaned_data['include_transfers']

        res = reset_month_data(
            month=m,
            year=y,
            include_budgets=inc_b,
            include_transfers=inc_t,
            profile=UserProfile.get_solo(request.user),
            user=request.user
        )
        messages.success(
            request,
            f"Successfully reset {calendar.month_name[m]} {y}. Removed {res['expenses_deleted']} expenses, "
            f"{res['transfers_deleted']} transfers, and {res['budgets_deleted']} budget caps."
        )
        return redirect(f"{reverse('tracker:dashboard')}?year={y}&month={m}")
    else:
        err_msg = form.errors.get('confirm_phrase', ["Failed to reset month. You must type exactly 'RESET MONTH'."])[0]
        messages.error(request, err_msg)
        return redirect(reverse('tracker:profile') + '?tab=reset')


@login_required
@require_POST
def reset_account_view(request):
    """Executes account wipe (ledger only or full workspace reset)."""
    form = ResetAccountConfirmForm(request.POST)
    if form.is_valid():
        pwd = form.cleaned_data.get('password')
        if not pwd or not request.user.check_password(pwd):
            messages.error(request, "Authentication failed. Incorrect password entered for reset confirmation.")
            return redirect(reverse('tracker:profile') + '?tab=reset')

        scope = form.cleaned_data['scope']
        res = reset_account_data(
            scope=scope,
            profile=UserProfile.get_solo(request.user),
            user=request.user
        )
        messages.success(
            request,
            f"Account reset complete ({scope}). Cleared {res['expenses_deleted']} transactions, "
            f"{res['transfers_deleted']} transfers, and {res['budgets_deleted']} budgets. Live balances restored."
        )
        return redirect('tracker:accounts')
    else:
        err_msg = form.errors.get('confirm_phrase', ["Confirmation failed. You must type exactly 'RESET ACCOUNT'."])[0]
        messages.error(request, err_msg)
        return redirect(reverse('tracker:profile') + '?tab=reset')


@login_required
def export_backup_json_view(request):
    """Streams a complete JSON backup of all workspace models for the logged-in user."""
    data = generate_backup_data(request.user)
    timestamp = timezone.now().strftime('%Y-%m-%d_%H%M%S')
    response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="paisaflow_backup_{timestamp}.json"'
    return response
