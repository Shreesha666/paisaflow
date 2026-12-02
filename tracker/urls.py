from django.urls import path
from . import views

app_name = 'tracker'

urlpatterns = [
    # Dashboard
    path('', views.dashboard_view, name='dashboard'),
    path('analytics/', views.analytics_report_view, name='analytics'),
    
    # Transactions Ledger & Actions
    path('transactions/', views.transactions_list_view, name='transactions'),
    path('transactions/create/', views.expense_create_modal_view, name='expense_create'),
    path('transactions/<int:pk>/edit/', views.expense_edit_modal_view, name='expense_edit'),
    path('transactions/<int:pk>/delete/', views.expense_delete_view, name='expense_delete'),
    path('transactions/bulk-delete/', views.expense_bulk_delete_view, name='expense_bulk_delete'),
    
    # Budgets
    path('budgets/', views.budget_planner_view, name='budgets'),
    path('budgets/copy-previous/', views.budget_copy_previous_view, name='budget_copy_previous'),
    
    # Recurring Bills
    path('recurring/', views.recurring_bills_view, name='recurring'),
    path('recurring/<int:pk>/edit/', views.recurring_edit_view, name='recurring_edit'),
    path('recurring/<int:pk>/delete/', views.recurring_delete_view, name='recurring_delete'),
    path('recurring/<int:pk>/toggle/', views.recurring_toggle_view, name='recurring_toggle'),
    path('recurring/generate/', views.recurring_generate_view, name='recurring_generate'),
    
    # Categories & Methods
    path('categories/', views.categories_view, name='categories'),
    path('categories/create/', views.category_create_view, name='category_create'),
    path('categories/<int:pk>/edit/', views.category_edit_view, name='category_edit'),
    path('categories/<int:pk>/delete/', views.category_delete_view, name='category_delete'),
    path('payment-methods/create/', views.payment_method_create_view, name='payment_method_create'),
    path('payment-methods/<int:pk>/edit/', views.payment_method_edit_view, name='payment_method_edit'),
    path('payment-methods/<int:pk>/delete/', views.payment_method_delete_view, name='payment_method_delete'),
    
    # Accounts, Cards & Cash Flow Transfers
    path('accounts/', views.accounts_view, name='accounts'),
    path('accounts/create/', views.account_create_view, name='account_create'),
    path('accounts/<int:pk>/', views.account_detail_view, name='account_detail'),
    path('accounts/<int:pk>/edit/', views.account_edit_view, name='account_edit'),
    path('accounts/<int:pk>/delete/', views.account_delete_view, name='account_delete'),
    path('accounts/deposit/', views.account_deposit_view, name='account_deposit'),
    path('accounts/transfer/', views.account_transfer_view, name='account_transfer'),
    path('accounts/pay-card/', views.cc_bill_payment_view, name='cc_bill_payment'),
    path('api/accounts/<int:pk>/info/', views.api_account_info_view, name='api_account_info'),
    
    # CSV Data Exchange
    path('export/csv/', views.csv_export_view, name='csv_export'),
    path('import-export/', views.csv_import_view, name='import_export'),

    # User Profile & Account Controls
    path('profile/', views.profile_view, name='profile'),
    path('profile/update/', views.profile_update_view, name='profile_update'),
    path('api/profile/privacy/', views.api_toggle_privacy_view, name='api_toggle_privacy'),
    path('profile/password-change/', views.password_change_view, name='password_change'),
    path('profile/reset-month/', views.reset_month_view, name='reset_month'),
    path('profile/reset-account/', views.reset_account_view, name='reset_account'),
    path('profile/backup-json/', views.export_backup_json_view, name='export_backup_json'),
]
