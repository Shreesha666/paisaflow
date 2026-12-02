from django.contrib import admin
from .models import PaymentMethod, Category, Expense, MonthlyBudget, RecurringTemplate, Account, AccountTransfer, UserProfile


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('user', 'name', 'account_type', 'institution', 'last_four', 'opening_balance', 'credit_limit', 'statement_day', 'due_day', 'is_active')
    list_filter = ('user', 'account_type', 'institution', 'is_active')
    search_fields = ('name', 'institution', 'last_four')


@admin.register(AccountTransfer)
class AccountTransferAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'transfer_type', 'from_account', 'to_account', 'amount', 'reference_id')
    list_filter = ('user', 'transfer_type', 'date')
    search_fields = ('notes', 'reference_id')


@admin.register(PaymentMethod)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = ('user', 'name', 'icon', 'badge_color', 'default_account', 'is_active')
    list_filter = ('user', 'is_active')
    search_fields = ('name',)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('user', 'name', 'type', 'icon', 'color', 'order')
    list_filter = ('user', 'type')
    search_fields = ('name', 'description')
    ordering = ('order', 'name')


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'title', 'amount', 'category', 'payment_method', 'account', 'is_recurring')
    list_filter = ('user', 'category', 'payment_method', 'account', 'is_recurring', 'date')
    search_fields = ('title', 'notes', 'tags', 'receipt_ref')
    date_hierarchy = 'date'


@admin.register(MonthlyBudget)
class MonthlyBudgetAdmin(admin.ModelAdmin):
    list_display = ('user', 'year', 'month', 'category', 'limit_amount')
    list_filter = ('user', 'year', 'month', 'category')


@admin.register(RecurringTemplate)
class RecurringTemplateAdmin(admin.ModelAdmin):
    list_display = ('user', 'title', 'amount', 'category', 'payment_method', 'account', 'day_of_month', 'is_active', 'last_generated_month')
    list_filter = ('user', 'is_active')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'full_name', 'email', 'city', 'cycle_start_day', 'monthly_income', 'target_savings_pct', 'privacy_mode', 'last_reset_at')
    search_fields = ('full_name', 'email', 'city')
    list_filter = ('privacy_mode', 'table_density', 'theme_preference', 'city')
