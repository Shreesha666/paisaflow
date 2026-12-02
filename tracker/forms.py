from decimal import Decimal
from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth.models import User
from .models import (
    Expense,
    MonthlyBudget,
    RecurringTemplate,
    Category,
    PaymentMethod,
    Account,
    AccountTransfer,
    UserProfile
)


class PaisaFlowAuthenticationForm(AuthenticationForm):
    """Styled login form supporting username or email login and remember-me."""
    remember_me = forms.BooleanField(required=False, initial=True, label="Keep me signed in")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'placeholder': 'Enter your username or email',
            'autocomplete': 'username',
            'class': 'w-full rounded-xl border border-slate-300 bg-white pl-10 pr-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
        self.fields['password'].widget.attrs.update({
            'placeholder': 'Enter your password',
            'autocomplete': 'current-password',
            'class': 'w-full rounded-xl border border-slate-300 bg-white pl-10 pr-10 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })

    def clean_username(self):
        identifier = self.cleaned_data.get('username', '').strip()
        if identifier and not User.objects.filter(username=identifier).exists():
            matched_user = User.objects.filter(email__iexact=identifier).first()
            if matched_user:
                return matched_user.username
        return identifier


class UserSignupForm(UserCreationForm):
    """Styled user registration form with full name and email."""
    full_name = forms.CharField(
        max_length=150,
        required=True,
        label="Full Name",
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. Shreesha Gundmi',
            'autocomplete': 'name',
        })
    )
    email = forms.EmailField(
        required=True,
        label="Email Address",
        widget=forms.EmailInput(attrs={
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
        })
    )

    class Meta:
        model = User
        fields = ('username', 'full_name', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        input_cls = 'w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        self.fields['username'].widget.attrs.update({'placeholder': 'Choose a username', 'autocomplete': 'username'})
        self.fields['password1'].widget.attrs.update({'placeholder': 'Create a strong password', 'autocomplete': 'new-password'})
        self.fields['password2'].widget.attrs.update({'placeholder': 'Confirm your password', 'autocomplete': 'new-password'})
        for field in self.fields.values():
            field.widget.attrs['class'] = input_cls

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email


class BaseTailwindForm(forms.ModelForm):
    """Adds uniform modern fintech styling to all form fields and stores optional user scope."""
    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({
                    'class': 'h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500 dark:border-slate-700 dark:bg-slate-800'
                })
            elif isinstance(field.widget, (forms.Select, forms.SelectMultiple)):
                field.widget.attrs.update({
                    'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm transition focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
                })
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs.update({
                    'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm transition focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100',
                    'rows': 3
                })
            else:
                field.widget.attrs.update({
                    'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm transition focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
                })


class ExpenseForm(BaseTailwindForm):
    class Meta:
        model = Expense
        fields = [
            'title', 'amount', 'category', 'payment_method', 'account',
            'date', 'tags', 'notes', 'is_recurring', 'receipt_ref'
        ]
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'amount': forms.NumberInput(attrs={'step': '0.01', 'placeholder': '0.00'}),
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Swiggy, Rent, Shell Petrol'}),
            'tags': forms.TextInput(attrs={'placeholder': '#dining, #monthly, #tax'}),
            'notes': forms.Textarea(attrs={'placeholder': 'Optional details or bill breakdown'}),
            'receipt_ref': forms.TextInput(attrs={'placeholder': 'UPI ID / Transaction reference'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields['category'].queryset = Category.objects.filter(user=user)
        self.fields['payment_method'].queryset = PaymentMethod.objects.filter(user=user, is_active=True)
        self.fields['account'].queryset = Account.objects.filter(user=user, is_active=True)
        self.fields['account'].empty_label = "Auto-assign from payment rail"


class MonthlyBudgetForm(BaseTailwindForm):
    class Meta:
        model = MonthlyBudget
        fields = ['year', 'month', 'category', 'limit_amount']
        widgets = {
            'limit_amount': forms.NumberInput(attrs={'step': '1.00', 'placeholder': '50000.00'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields['category'].queryset = Category.objects.filter(user=user)
        self.fields['category'].empty_label = "Overall Monthly Cap (All Categories)"


class RecurringTemplateForm(BaseTailwindForm):
    class Meta:
        model = RecurringTemplate
        fields = ['title', 'amount', 'category', 'payment_method', 'day_of_month', 'is_active']
        widgets = {
            'day_of_month': forms.NumberInput(attrs={'min': 1, 'max': 31, 'placeholder': '1'}),
            'amount': forms.NumberInput(attrs={'step': '0.01', 'placeholder': '15000.00'}),
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Apartment Rent, Netflix, SIP'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields['category'].queryset = Category.objects.filter(user=user)
        self.fields['payment_method'].queryset = PaymentMethod.objects.filter(user=user, is_active=True)


class CSVUploadForm(forms.Form):
    csv_file = forms.FileField(
        label="Select Bank or UPI Statement CSV",
        widget=forms.FileInput(attrs={
            'accept': '.csv,text/csv',
            'class': 'block w-full text-sm text-slate-500 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-emerald-50 file:text-emerald-700 hover:file:bg-emerald-100 dark:file:bg-slate-800 dark:file:text-emerald-400'
        })
    )
    default_payment_method = forms.ModelChoiceField(
        queryset=PaymentMethod.objects.none(),
        required=False,
        empty_label="Auto-detect or Select Payment Method",
        widget=forms.Select(attrs={
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm transition focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['default_payment_method'].queryset = PaymentMethod.objects.filter(user=user, is_active=True)


class CategoryForm(BaseTailwindForm):
    class Meta:
        model = Category
        fields = ['name', 'type', 'icon', 'color', 'description', 'order']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Travel & Vacations'}),
            'icon': forms.TextInput(attrs={'placeholder': 'plane, coffee, car, heart-pulse'}),
            'color': forms.TextInput(attrs={'type': 'color', 'class': 'h-9 w-16 p-1 rounded-lg border border-slate-300 cursor-pointer'}),
            'description': forms.Textarea(attrs={'placeholder': 'Flight tickets, hotels, tours...', 'rows': 2}),
            'order': forms.NumberInput(attrs={'placeholder': '10'}),
        }

    def clean_name(self):
        name = self.cleaned_data.get('name', '').strip()
        qs = Category.objects.filter(user=self.user, name=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(f"Category '{name}' already exists.")
        return name


class PaymentMethodForm(BaseTailwindForm):
    class Meta:
        model = PaymentMethod
        fields = ['name', 'icon', 'badge_color', 'default_account', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. UPI Lite / Wallet'}),
            'icon': forms.TextInput(attrs={'placeholder': 'smartphone, wallet, credit-card'}),
            'badge_color': forms.TextInput(attrs={'placeholder': 'emerald, violet, blue, amber'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields['default_account'].queryset = Account.objects.filter(user=user, is_active=True)

    def clean_name(self):
        name = self.cleaned_data.get('name', '').strip()
        qs = PaymentMethod.objects.filter(user=self.user, name=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(f"Payment method '{name}' already exists.")
        return name


class AccountForm(BaseTailwindForm):
    class Meta:
        model = Account
        fields = [
            'name', 'account_type', 'institution', 'last_four',
            'opening_balance', 'credit_limit', 'statement_day', 'due_day',
            'color_hex', 'icon_name', 'is_active'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. HDFC Salary Account'}),
            'institution': forms.TextInput(attrs={'placeholder': 'e.g. HDFC Bank, SBI'}),
            'last_four': forms.TextInput(attrs={'placeholder': '1234', 'maxlength': '4'}),
            'opening_balance': forms.NumberInput(attrs={'step': '0.01', 'placeholder': '0.00'}),
            'credit_limit': forms.NumberInput(attrs={'step': '1.00', 'placeholder': 'Optional, for cards'}),
            'statement_day': forms.NumberInput(attrs={'min': 1, 'max': 28, 'placeholder': '15'}),
            'due_day': forms.NumberInput(attrs={'min': 1, 'max': 28, 'placeholder': '5'}),
            'color_hex': forms.TextInput(attrs={'type': 'color', 'class': 'h-9 w-16 p-1 rounded-lg border border-slate-300 cursor-pointer'}),
            'icon_name': forms.TextInput(attrs={'placeholder': 'landmark, credit-card, wallet'}),
        }

    def clean_name(self):
        name = self.cleaned_data.get('name', '').strip()
        qs = Account.objects.filter(user=self.user, name=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(f"Account '{name}' already exists.")
        return name


class IncomeDepositForm(forms.Form):
    to_account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        label="Deposit To Account",
        widget=forms.Select(attrs={
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={
            'step': '0.01',
            'placeholder': '0.00',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-bold text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    notes = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. Monthly Salary, Freelance Payout, Dividend',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    reference_id = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'NEFT / UPI Ref Number',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['to_account'].queryset = Account.objects.filter(
            user=user, is_active=True
        ).exclude(account_type=Account.TYPE_CREDIT_CARD)


class TransferForm(forms.Form):
    from_account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        label="From Account",
        widget=forms.Select(attrs={
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    to_account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        label="To Account",
        widget=forms.Select(attrs={
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={
            'step': '0.01',
            'placeholder': '0.00',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-bold text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    notes = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. Bank to cash ATM withdrawal, inter-bank transfer',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        liquid_qs = Account.objects.filter(
            user=user, is_active=True
        ).exclude(account_type=Account.TYPE_CREDIT_CARD)
        self.fields['from_account'].queryset = liquid_qs
        self.fields['to_account'].queryset = liquid_qs


class CCBillPaymentForm(forms.Form):
    from_account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        label="Pay From Bank Account",
        widget=forms.Select(attrs={
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    to_account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        label="Target Credit Card",
        widget=forms.Select(attrs={
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={
            'step': '0.01',
            'placeholder': '0.00',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-bold text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    notes = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. November Statement Full Settlement',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    reference_id = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'UPI / NetBanking Ref ID',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['from_account'].queryset = Account.objects.filter(
            user=user, is_active=True, account_type=Account.TYPE_BANK
        )
        self.fields['to_account'].queryset = Account.objects.filter(
            user=user, is_active=True, account_type=Account.TYPE_CREDIT_CARD
        )


class UserProfileForm(BaseTailwindForm):
    """Form for editing user identity, financial targets, and UI preferences."""
    class Meta:
        model = UserProfile
        fields = [
            'full_name',
            'email',
            'phone',
            'city',
            'timezone',
            'cycle_start_day',
            'monthly_income',
            'target_savings_pct',
            'default_payment_method',
            'default_category',
            'budget_warning_threshold',
            'bill_reminder_days',
            'table_density',
            'theme_preference',
            'privacy_mode',
        ]
        widgets = {
            'monthly_income': forms.NumberInput(attrs={'step': '0.01', 'placeholder': '0.00'}),
            'cycle_start_day': forms.NumberInput(attrs={'min': 1, 'max': 28}),
            'target_savings_pct': forms.NumberInput(attrs={'min': 0, 'max': 90}),
            'budget_warning_threshold': forms.NumberInput(attrs={'min': 50, 'max': 95}),
            'bill_reminder_days': forms.NumberInput(attrs={'min': 1, 'max': 15}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields['default_payment_method'].queryset = PaymentMethod.objects.filter(user=user, is_active=True)
        self.fields['default_category'].queryset = Category.objects.filter(user=user)


class ResetMonthConfirmForm(forms.Form):
    """Safety guard form for resetting a single month's ledger."""
    year = forms.IntegerField(widget=forms.HiddenInput())
    month = forms.IntegerField(widget=forms.HiddenInput(), min_value=1, max_value=12)
    include_budgets = forms.BooleanField(
        required=False,
        initial=True,
        label="Also remove budget caps set for this month",
        widget=forms.CheckboxInput(attrs={
            'class': 'h-4 w-4 rounded border-slate-300 text-rose-600 focus:ring-rose-500 dark:border-slate-700 dark:bg-slate-800'
        })
    )
    include_transfers = forms.BooleanField(
        required=False,
        initial=True,
        label="Also remove cash flow transfers and card payments in this month",
        widget=forms.CheckboxInput(attrs={
            'class': 'h-4 w-4 rounded border-slate-300 text-rose-600 focus:ring-rose-500 dark:border-slate-700 dark:bg-slate-800'
        })
    )
    confirm_phrase = forms.CharField(
        label="Type 'RESET MONTH' to confirm",
        widget=forms.TextInput(attrs={
            'placeholder': 'RESET MONTH',
            'autocomplete': 'off',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono uppercase text-slate-900 focus:border-rose-500 focus:outline-none focus:ring-1 focus:ring-rose-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )

    def clean_confirm_phrase(self):
        phrase = self.cleaned_data.get('confirm_phrase', '').strip()
        if phrase != 'RESET MONTH':
            raise forms.ValidationError("You must type exactly 'RESET MONTH' to confirm.")
        return phrase


class ResetAccountConfirmForm(forms.Form):
    """Safety guard form for resetting account ledger or full workspace."""
    SCOPE_CHOICES = [
        ('ledger_only', 'Reset Ledger & Balances Only (Keeps Master Accounts, Categories, Profile)'),
        ('full_workspace', 'Full Reset (Wipes Ledger, Templates & Resets Profile Preferences to Defaults)'),
    ]
    scope = forms.ChoiceField(
        choices=SCOPE_CHOICES,
        initial='ledger_only',
        widget=forms.RadioSelect(attrs={
            'class': 'text-rose-600 focus:ring-rose-500 dark:border-slate-700 dark:bg-slate-800'
        })
    )
    password = forms.CharField(
        required=False,
        label="Account Password",
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter your password to verify',
            'autocomplete': 'current-password',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-rose-500 focus:outline-none focus:ring-1 focus:ring-rose-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )
    confirm_phrase = forms.CharField(
        label="Type 'RESET ACCOUNT' to confirm",
        widget=forms.TextInput(attrs={
            'placeholder': 'RESET ACCOUNT',
            'autocomplete': 'off',
            'class': 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono uppercase text-slate-900 focus:border-rose-500 focus:outline-none focus:ring-1 focus:ring-rose-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100'
        })
    )

    def clean_confirm_phrase(self):
        phrase = self.cleaned_data.get('confirm_phrase', '').strip()
        if phrase != 'RESET ACCOUNT':
            raise forms.ValidationError("You must type exactly 'RESET ACCOUNT' to confirm.")
        return phrase
