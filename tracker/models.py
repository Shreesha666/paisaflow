from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal


class Account(models.Model):
    """
    Financial accounts including Bank Accounts, Credit Cards, Cash, and Digital Wallets.
    Supports real-time balance calculations, credit limit tracking, and billing cycle days.
    """
    TYPE_BANK = 'BANK'
    TYPE_CREDIT_CARD = 'CREDIT_CARD'
    TYPE_CASH = 'CASH'
    TYPE_WALLET = 'WALLET'
    
    ACCOUNT_TYPES = [
        (TYPE_BANK, 'Bank Account'),
        (TYPE_CREDIT_CARD, 'Credit Card'),
        (TYPE_CASH, 'Cash / Currency'),
        (TYPE_WALLET, 'Digital Wallet / UPI Lite'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='accounts'
    )
    name = models.CharField(max_length=100, help_text="e.g. HDFC Salary, ICICI Amazon Pay CC, Cash Wallet")
    account_type = models.CharField(max_length=20, choices=ACCOUNT_TYPES, default=TYPE_BANK)
    institution = models.CharField(max_length=100, blank=True, help_text="Bank or Issuer name, e.g. HDFC Bank, SBI, ICICI")
    last_four = models.CharField(max_length=4, blank=True, help_text="Last 4 digits of account or card")
    
    # Opening Balance:
    # For BANK / CASH / WALLET: initial liquid cash balance
    # For CREDIT_CARD: initial unpaid/billed statement balance
    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Starting balance or initial credit card outstanding"
    )

    # Credit Card Specific Fields
    credit_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Credit limit (for Credit Cards only)"
    )
    statement_day = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text="Billing cycle statement generation day (1-28)"
    )
    due_day = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text="Payment due day of month (1-28)"
    )

    color_hex = models.CharField(max_length=10, default='#3B82F6', help_text="Hex color code for visual card theme")
    icon_name = models.CharField(max_length=50, default='landmark', help_text="Lucide icon name")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['account_type', 'name']
        verbose_name = "Account"
        verbose_name_plural = "Accounts"
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'name'],
                name='unique_account_name_per_user'
            )
        ]

    def __str__(self):
        acc_label = f" (..{self.last_four})" if self.last_four else ""
        return f"{self.name}{acc_label} [{self.get_account_type_display()}]"


class PaymentMethod(models.Model):
    """
    Payment methods common in Indian financial workflows:
    UPI (GPay / PhonePe / Paytm), Credit Card, Debit Card, Net Banking / Auto-Debit, Cash.
    Can be mapped to a default Account so transactions hit the right ledger balance automatically.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='payment_methods'
    )
    name = models.CharField(max_length=80)
    icon = models.CharField(max_length=50, default='credit-card', help_text="Lucide icon name")
    badge_color = models.CharField(max_length=30, default='blue', help_text="Tailwind color name e.g. emerald, blue, violet")
    default_account = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='linked_payment_methods',
        help_text="Default account debited/credited when this payment method is chosen"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name = "Payment Method"
        verbose_name_plural = "Payment Methods"
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'name'],
                name='unique_payment_method_per_user'
            )
        ]

    def __str__(self):
        return self.name


class Category(models.Model):
    """
    Financial categories categorized as EXPENSE (Consumption) vs SAVINGS (Wealth Building).
    Consumption spend drives budget exhaustion and safe-to-spend limits.
    """
    TYPE_EXPENSE = 'EXPENSE'
    TYPE_SAVINGS = 'SAVINGS'
    CATEGORY_TYPES = [
        (TYPE_EXPENSE, 'Expense (Consumption)'),
        (TYPE_SAVINGS, 'Savings & Investments'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='categories'
    )
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=20, choices=CATEGORY_TYPES, default=TYPE_EXPENSE)
    icon = models.CharField(max_length=50, default='tag', help_text="Lucide icon name")
    color = models.CharField(max_length=10, default='#3B82F6', help_text="Hex color code e.g. #10B981")
    description = models.TextField(blank=True, help_text="Typical subcategories or merchants")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'name']
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'name'],
                name='unique_category_name_per_user'
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.get_type_display()})"


class Expense(models.Model):
    """
    Single financial ledger entry representing an outflow (consumption or savings/investment deposit).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='expenses'
    )
    title = models.CharField(max_length=200, help_text="Merchant, payee, or description")
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='expenses')
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='expenses'
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='expenses',
        help_text="Account from which funds were debited or card debt incurred"
    )
    date = models.DateField(default=timezone.now)
    notes = models.TextField(blank=True)
    tags = models.CharField(max_length=255, blank=True, help_text="Comma-separated tags e.g. #dining, #groceries")
    is_recurring = models.BooleanField(default=False)
    receipt_ref = models.CharField(max_length=100, blank=True, help_text="Invoice or UPI transaction reference")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']
        indexes = [
            models.Index(fields=['user', 'date']),
            models.Index(fields=['date']),
            models.Index(fields=['category']),
            models.Index(fields=['payment_method']),
            models.Index(fields=['account']),
        ]

    def __str__(self):
        return f"{self.date} - {self.title} (₹{self.amount})"


class AccountTransfer(models.Model):
    """
    Inflows, internal transfers, and credit card bill payments.
    CRITICAL ACCOUNTING INTEGRITY:
    - INCOME_DEPOSIT: from_account=None, to_account=Bank -> increases liquid cash.
    - SELF_TRANSFER: from_account=Bank A, to_account=Bank B -> neutral cash flow.
    - CC_BILL_PAYMENT: from_account=Bank, to_account=CreditCard -> reduces bank cash, reduces card debt.
      EXCLUDED from consumption expense/budget math to guarantee zero double counting!
    """
    TYPE_INCOME_DEPOSIT = 'INCOME_DEPOSIT'
    TYPE_SELF_TRANSFER = 'SELF_TRANSFER'
    TYPE_CC_BILL_PAYMENT = 'CC_BILL_PAYMENT'

    TRANSFER_TYPES = [
        (TYPE_INCOME_DEPOSIT, 'Income / Deposit (Inflow)'),
        (TYPE_SELF_TRANSFER, 'Self Transfer Between Accounts'),
        (TYPE_CC_BILL_PAYMENT, 'Credit Card Bill Payment'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='account_transfers'
    )
    transfer_type = models.CharField(max_length=25, choices=TRANSFER_TYPES, default=TYPE_SELF_TRANSFER)
    from_account = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='transfers_from',
        help_text="Source account (None for income/external deposit)"
    )
    to_account = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='transfers_to',
        help_text="Destination account"
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    date = models.DateField(default=timezone.now)
    notes = models.TextField(blank=True, help_text="Description, e.g. Salary, HDFC Bill settlement, ATM withdrawal")
    reference_id = models.CharField(max_length=100, blank=True, help_text="NEFT/IMPS/UPI ref number")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']
        indexes = [
            models.Index(fields=['user', 'date']),
            models.Index(fields=['date']),
            models.Index(fields=['transfer_type']),
            models.Index(fields=['from_account']),
            models.Index(fields=['to_account']),
        ]

    def __str__(self):
        return f"{self.date} [{self.get_transfer_type_display()}] ₹{self.amount}"


class MonthlyBudget(models.Model):
    """
    Budget cap allocated for a specific month and year.
    category=None represents the Overall Monthly Budget cap.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='monthly_budgets'
    )
    month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    year = models.PositiveIntegerField(
        validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='budgets'
    )
    limit_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )

    class Meta:
        ordering = ['year', 'month', 'category__name']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'month', 'year', 'category'],
                name='unique_budget_per_user_month_category'
            )
        ]

    def __str__(self):
        cat_name = self.category.name if self.category else "Overall Monthly Cap"
        return f"{self.year}-{self.month:02d} | {cat_name}: ₹{self.limit_amount}"


class RecurringTemplate(models.Model):
    """
    Templates for fixed recurring monthly expenses (Rent, Maid, Internet, OTT, SIPs).
    Supports 1-click generation each month with idempotency tracking.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='recurring_templates'
    )
    title = models.CharField(max_length=200)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name='recurring_templates'
    )
    payment_method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Account debited when this bill is generated"
    )
    day_of_month = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Expected billing day of month (1-31)"
    )
    is_active = models.BooleanField(default=True)
    last_generated_month = models.CharField(
        max_length=7,
        blank=True,
        help_text="Last generated month in YYYY-MM format to ensure idempotency"
    )

    class Meta:
        ordering = ['day_of_month', 'title']

    def __str__(self):
        return f"{self.title} - ₹{self.amount} (Every {self.day_of_month}th)"


class UserProfile(models.Model):
    """
    User Profile, financial & billing cycle preferences, density and theme controls.
    Supports single-user / standalone mode via get_solo().
    """
    DENSITY_COMFORTABLE = 'comfortable'
    DENSITY_COMPACT = 'compact'
    DENSITY_CHOICES = [
        (DENSITY_COMFORTABLE, 'Comfortable'),
        (DENSITY_COMPACT, 'Compact'),
    ]

    THEME_SYSTEM = 'system'
    THEME_LIGHT = 'light'
    THEME_DARK = 'dark'
    THEME_CHOICES = [
        (THEME_SYSTEM, 'System Default'),
        (THEME_LIGHT, 'Light Mode'),
        (THEME_DARK, 'Dark Mode'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
        null=True,
        blank=True
    )
    full_name = models.CharField(max_length=150, default='Shreesha Gundmi')
    email = models.EmailField(default='shreesha@example.com')
    phone = models.CharField(max_length=20, blank=True, default='+91 98765 43210')
    city = models.CharField(max_length=100, default='Bengaluru')
    timezone = models.CharField(max_length=50, default='Asia/Kolkata')

    # Financial & Billing Cycle Defaults
    cycle_start_day = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text="Day of month when financial cycle starts (1-28)"
    )
    monthly_income = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Expected monthly net take-home income"
    )
    target_savings_pct = models.PositiveSmallIntegerField(
        default=20,
        validators=[MinValueValidator(0), MaxValueValidator(90)],
        help_text="Target savings & investment percentage of income (0-90%)"
    )
    default_payment_method = models.ForeignKey(
        PaymentMethod,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+'
    )
    default_category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+'
    )

    # Preferences & Privacy
    privacy_mode = models.BooleanField(default=False, help_text="Mask sensitive balances with blur")
    table_density = models.CharField(max_length=20, choices=DENSITY_CHOICES, default=DENSITY_COMFORTABLE)
    theme_preference = models.CharField(max_length=20, choices=THEME_CHOICES, default=THEME_SYSTEM)
    budget_warning_threshold = models.PositiveSmallIntegerField(
        default=80,
        validators=[MinValueValidator(50), MaxValueValidator(95)],
        help_text="Alert threshold percent for budget consumption"
    )
    bill_reminder_days = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(15)],
        help_text="Days prior to due date to highlight upcoming bills"
    )
    last_reset_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def avatar_initials(self):
        parts = self.full_name.strip().split()
        if not parts:
            return "PF"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    @classmethod
    def get_solo(cls, user=None):
        """
        Retrieves or creates the user profile.
        If a user is logged in, retrieves/creates profile linked to that user.
        Otherwise, returns a singleton profile for standalone/local mode.
        """
        if user and user.is_authenticated:
            profile, _ = cls.objects.get_or_create(
                user=user,
                defaults={
                    'full_name': user.get_full_name() or user.username,
                    'email': user.email or 'user@example.com'
                }
            )
            return profile

        # Standalone / demo profile
        profile = cls.objects.filter(user__isnull=True).first()
        if not profile:
            profile = cls.objects.create(
                full_name='Shreesha Gundmi',
                email='shreesha@example.com',
                city='Bengaluru'
            )
        return profile

    def __str__(self):
        return f"{self.full_name} ({self.email})"
