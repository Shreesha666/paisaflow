from django.utils import timezone
from .models import Category, PaymentMethod, Account, UserProfile
from .services import get_user_notifications


def global_navigation_context(request):
    """
    Supplies active date context (selected month & year), user-scoped global models,
    and live actionable alerts for navigation & drawers when authenticated.
    """
    now = timezone.now()
    try:
        selected_year = int(request.GET.get('year', now.year))
        selected_month = int(request.GET.get('month', now.month))
    except (ValueError, TypeError):
        selected_year = now.year
        selected_month = now.month

    # Clamp month
    if selected_month < 1 or selected_month > 12:
        selected_month = now.month

    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        user_profile = UserProfile.get_solo(user)
        categories = Category.objects.filter(user=user).order_by('type', 'name')
        payment_methods = PaymentMethod.objects.filter(user=user, is_active=True).select_related('default_account')
        accounts = Account.objects.filter(user=user, is_active=True).order_by('account_type', 'name')
        notifications = get_user_notifications(user, profile=user_profile)
    else:
        user_profile = None
        categories = Category.objects.none()
        payment_methods = PaymentMethod.objects.none()
        accounts = Account.objects.none()
        notifications = []

    return {
        'current_year': now.year,
        'current_month': now.month,
        'selected_year': selected_year,
        'selected_month': selected_month,
        'global_categories': categories,
        'global_payment_methods': payment_methods,
        'global_accounts': accounts,
        'user_profile': user_profile,
        'notifications': notifications,
        'notifications_count': len(notifications),
    }
