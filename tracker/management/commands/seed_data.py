import calendar
from datetime import date
from decimal import Decimal
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from tracker.models import (
    PaymentMethod,
    Category,
    Expense,
    MonthlyBudget,
    RecurringTemplate,
    Account,
    AccountTransfer,
    UserProfile
)


class Command(BaseCommand):
    help = "Seeds database with comprehensive Indian fintech categories, accounts, payment methods, recurring templates, budgets, and realistic household transactions for a user."

    def add_arguments(self, parser):
        parser.add_argument('--username', type=str, default='demo', help='Target username to seed data for (created if missing)')
        parser.add_argument('--password', type=str, default='paisaflow123', help='Password when creating a new user')

    def handle(self, *args, **options):
        username = options['username']
        password = options['password']

        user, created = User.objects.get_or_create(
            username=username,
            defaults={'email': f'{username}@example.com', 'first_name': 'Shreesha', 'last_name': 'Gundmi'}
        )
        if created:
            user.set_password(password)
            user.save()
            self.stdout.write(self.style.SUCCESS(f"✓ Created user '{username}'"))
        else:
            self.stdout.write(self.style.NOTICE(f"Seeding into existing user '{username}'..."))

        self.stdout.write(self.style.NOTICE("Starting comprehensive database seeding for PaisaFlow..."))

        # 1. Seed Accounts (Banks, Cash Wallets, Credit Cards)
        accounts_data = [
            {
                'name': 'HDFC Salary Account',
                'account_type': Account.TYPE_BANK,
                'institution': 'HDFC Bank',
                'last_four': '4109',
                'opening_balance': Decimal('125000.00'),
                'credit_limit': None,
                'statement_day': None,
                'due_day': None,
                'color_hex': '#004C8F',
                'icon_name': 'landmark',
            },
            {
                'name': 'SBI Savings Account',
                'account_type': Account.TYPE_BANK,
                'institution': 'State Bank of India',
                'last_four': '8823',
                'opening_balance': Decimal('45000.00'),
                'credit_limit': None,
                'statement_day': None,
                'due_day': None,
                'color_hex': '#1E88E5',
                'icon_name': 'building-2',
            },
            {
                'name': 'Physical Cash Wallet',
                'account_type': Account.TYPE_CASH,
                'institution': 'Cash',
                'last_four': '',
                'opening_balance': Decimal('6500.00'),
                'credit_limit': None,
                'statement_day': None,
                'due_day': None,
                'color_hex': '#10B981',
                'icon_name': 'wallet',
            },
            {
                'name': 'ICICI Amazon Pay Credit Card',
                'account_type': Account.TYPE_CREDIT_CARD,
                'institution': 'ICICI Bank',
                'last_four': '9021',
                'opening_balance': Decimal('0.00'),
                'credit_limit': Decimal('250000.00'),
                'statement_day': 15,
                'due_day': 5,
                'color_hex': '#B71C1C',
                'icon_name': 'credit-card',
            },
            {
                'name': 'HDFC Regalia Gold Credit Card',
                'account_type': Account.TYPE_CREDIT_CARD,
                'institution': 'HDFC Bank',
                'last_four': '5514',
                'opening_balance': Decimal('0.00'),
                'credit_limit': Decimal('400000.00'),
                'statement_day': 20,
                'due_day': 10,
                'color_hex': '#D4AF37',
                'icon_name': 'credit-card',
            },
        ]
        accounts = {}
        for a in accounts_data:
            obj, _ = Account.objects.update_or_create(
                user=user,
                name=a['name'],
                defaults=a
            )
            accounts[a['name']] = obj
        self.stdout.write(self.style.SUCCESS(f"✓ Seeded {len(accounts)} Accounts & Credit Cards"))

        # 2. Seed Payment Methods (Linked to Default Accounts)
        methods_data = [
            {'name': 'UPI (GPay / PhonePe / Paytm)', 'icon': 'smartphone', 'badge_color': 'emerald', 'default_account': accounts['HDFC Salary Account']},
            {'name': 'Credit Card', 'icon': 'credit-card', 'badge_color': 'violet', 'default_account': accounts['ICICI Amazon Pay Credit Card']},
            {'name': 'Debit Card', 'icon': 'credit-card', 'badge_color': 'blue', 'default_account': accounts['HDFC Salary Account']},
            {'name': 'Net Banking / Auto-Debit', 'icon': 'landmark', 'badge_color': 'indigo', 'default_account': accounts['HDFC Salary Account']},
            {'name': 'Cash', 'icon': 'banknote', 'badge_color': 'amber', 'default_account': accounts['Physical Cash Wallet']},
            {'name': 'UPI Lite / Digital Wallet', 'icon': 'wallet', 'badge_color': 'teal', 'default_account': accounts['SBI Savings Account']},
            {'name': 'Buy Now Pay Later (Simpl / LazyPay)', 'icon': 'clock', 'badge_color': 'rose', 'default_account': accounts['ICICI Amazon Pay Credit Card']},
            {'name': 'Meal & Food Card (Pluxee / Sodexo)', 'icon': 'utensils', 'badge_color': 'amber', 'default_account': accounts['SBI Savings Account']},
            {'name': 'Forex / Travel Card', 'icon': 'globe', 'badge_color': 'purple', 'default_account': accounts['HDFC Regalia Gold Credit Card']},
            {'name': 'Cheque / Demand Draft', 'icon': 'file-text', 'badge_color': 'slate', 'default_account': accounts['SBI Savings Account']},
        ]
        payment_methods = {}
        for m in methods_data:
            obj, _ = PaymentMethod.objects.update_or_create(
                user=user,
                name=m['name'],
                defaults={
                    'icon': m['icon'],
                    'badge_color': m['badge_color'],
                    'default_account': m['default_account'],
                    'is_active': True
                }
            )
            payment_methods[m['name']] = obj
        self.stdout.write(self.style.SUCCESS(f"✓ Seeded {len(payment_methods)} Payment Methods"))

        # 3. Seed Categories (Full Suite of Consumption & Savings Buckets)
        categories_data = [
            # Consumption Spend
            {'name': 'Housing & Rent', 'type': Category.TYPE_EXPENSE, 'icon': 'home', 'color': '#3B82F6', 'description': 'Apartment rent, maintenance, society dues, property tax', 'order': 1},
            {'name': 'Utilities & Bills', 'type': Category.TYPE_EXPENSE, 'icon': 'zap', 'color': '#0EA5E9', 'description': 'Electricity/BESCOM, water, LPG gas cylinder, broadband, mobile postpaid', 'order': 2},
            {'name': 'Groceries & Daily Essentials', 'type': Category.TYPE_EXPENSE, 'icon': 'shopping-cart', 'color': '#10B981', 'description': 'Supermarkets, BigBasket, Zepto, Blinkit, D-Mart, milk & vegetables', 'order': 3},
            {'name': 'Food Delivery & Dining Out', 'type': Category.TYPE_EXPENSE, 'icon': 'utensils', 'color': '#F59E0B', 'description': 'Swiggy, Zomato, cafes, dining out, weekend restaurants, bakery', 'order': 4},
            {'name': 'Transport & Fuel', 'type': Category.TYPE_EXPENSE, 'icon': 'car', 'color': '#6366F1', 'description': 'Fuel (Petrol/Diesel/CNG), tolls/Fastag, parking, vehicle servicing', 'order': 5},
            {'name': 'Cabs & Public Transit', 'type': Category.TYPE_EXPENSE, 'icon': 'navigation', 'color': '#8B5CF6', 'description': 'Uber, Ola, Rapido, Namma Metro, local trains, bus tickets', 'order': 6},
            {'name': 'Healthcare & Pharmacy', 'type': Category.TYPE_EXPENSE, 'icon': 'heart-pulse', 'color': '#EC4899', 'description': 'Doctor visits, Apollo, 1mg, diagnostic tests, prescription medicines', 'order': 7},
            {'name': 'Fitness & Sports', 'type': Category.TYPE_EXPENSE, 'icon': 'dumbbell', 'color': '#F43F5E', 'description': 'Gym memberships, Cult.fit, yoga, personal training, turf booking', 'order': 8},
            {'name': 'Insurance & Protection', 'type': Category.TYPE_EXPENSE, 'icon': 'shield-check', 'color': '#14B8A6', 'description': 'Term life insurance, health insurance premiums, vehicle insurance', 'order': 9},
            {'name': 'Household Staff & Upkeep', 'type': Category.TYPE_EXPENSE, 'icon': 'users', 'color': '#A855F7', 'description': 'Cook, maid, laundry, Urban Company repairs, deep cleaning', 'order': 10},
            {'name': 'Children & Education', 'type': Category.TYPE_EXPENSE, 'icon': 'graduation-cap', 'color': '#3B82F6', 'description': 'School/college fees, tuition classes, textbooks, stationery', 'order': 11},
            {'name': 'Subscriptions & OTT', 'type': Category.TYPE_EXPENSE, 'icon': 'tv', 'color': '#06B6D4', 'description': 'Netflix, Amazon Prime, Spotify, YouTube Premium, Disney+ Hotstar', 'order': 12},
            {'name': 'Cloud, Software & AI', 'type': Category.TYPE_EXPENSE, 'icon': 'cpu', 'color': '#64748B', 'description': 'ChatGPT Plus, Claude, GitHub Pro, Google One/Drive, AWS hosting', 'order': 13},
            {'name': 'Shopping & Fashion', 'type': Category.TYPE_EXPENSE, 'icon': 'shopping-bag', 'color': '#E11D48', 'description': 'Apparel, footwear, Myntra, Zara, Uniqlo, accessories', 'order': 14},
            {'name': 'Electronics & Gadgets', 'type': Category.TYPE_EXPENSE, 'icon': 'laptop', 'color': '#475569', 'description': 'Smartphones, laptops, headphones, desk setup, Croma, Reliance', 'order': 15},
            {'name': 'Personal Care & Salon', 'type': Category.TYPE_EXPENSE, 'icon': 'sparkles', 'color': '#D946EF', 'description': 'Salon, haircuts, spa, skincare, cosmetics, Nykaa', 'order': 16},
            {'name': 'Entertainment & Movies', 'type': Category.TYPE_EXPENSE, 'icon': 'film', 'color': '#F97316', 'description': 'BookMyShow, movie tickets, concerts, comedy shows, gaming', 'order': 17},
            {'name': 'Travel & Holidays', 'type': Category.TYPE_EXPENSE, 'icon': 'plane', 'color': '#0284C7', 'description': 'Flight tickets, IRCTC trains, hotels, Airbnb, tour packages, visa', 'order': 18},
            {'name': 'Gifts, Puja & Celebrations', 'type': Category.TYPE_EXPENSE, 'icon': 'gift', 'color': '#EAB308', 'description': 'Diwali/festival gifts, weddings, birthdays, donations/puja', 'order': 19},
            {'name': 'Loans & EMIs', 'type': Category.TYPE_EXPENSE, 'icon': 'credit-card', 'color': '#EF4444', 'description': 'Home loan EMI, car loan EMI, personal loan, education loan', 'order': 20},
            
            # Savings & Investments (Wealth Building)
            {'name': 'Mutual Funds & SIPs', 'type': Category.TYPE_SAVINGS, 'icon': 'trending-up', 'color': '#10B981', 'description': 'Nifty 50 Index funds, Flexicap SIPs, direct equities via Zerodha/Groww', 'order': 21},
            {'name': 'Equities & Direct Stocks', 'type': Category.TYPE_SAVINGS, 'icon': 'line-chart', 'color': '#059669', 'description': 'Direct equity investments, demat portfolio top-up', 'order': 22},
            {'name': 'PPF, EPF & NPS', 'type': Category.TYPE_SAVINGS, 'icon': 'landmark', 'color': '#047857', 'description': 'Public Provident Fund, NPS Tier 1 retirement account', 'order': 23},
            {'name': 'Fixed Deposits & Gold (SGBs)', 'type': Category.TYPE_SAVINGS, 'icon': 'coins', 'color': '#F59E0B', 'description': 'Bank FDs, RDs, Sovereign Gold Bonds, digital gold', 'order': 24},
            {'name': 'Emergency Fund', 'type': Category.TYPE_SAVINGS, 'icon': 'piggy-bank', 'color': '#10B981', 'description': 'Liquid mutual funds, high-yield contingency savings balance', 'order': 25},
            {'name': 'Miscellaneous & Cash Spends', 'type': Category.TYPE_EXPENSE, 'icon': 'tag', 'color': '#64748B', 'description': 'Uncategorized, cash withdrawals, petty expenses', 'order': 26},
        ]
        categories = {}
        for c in categories_data:
            obj, _ = Category.objects.update_or_create(
                user=user,
                name=c['name'],
                defaults={
                    'type': c['type'],
                    'icon': c['icon'],
                    'color': c['color'],
                    'description': c['description'],
                    'order': c['order']
                }
            )
            categories[c['name']] = obj
        self.stdout.write(self.style.SUCCESS(f"✓ Seeded {len(categories)} Comprehensive Categories"))

        # 4. Seed Recurring Bill Templates
        recurring_data = [
            {'title': 'Apartment Rent (Indiranagar)', 'amount': Decimal('32000.00'), 'cat': 'Housing & Rent', 'pm': 'Net Banking / Auto-Debit', 'day': 1},
            {'title': 'Mutual Fund SIP - Index Nifty 50', 'amount': Decimal('20000.00'), 'cat': 'Mutual Funds & SIPs', 'pm': 'Net Banking / Auto-Debit', 'day': 5},
            {'title': 'Mutual Fund SIP - Flexi Cap', 'amount': Decimal('15000.00'), 'cat': 'Mutual Funds & SIPs', 'pm': 'Net Banking / Auto-Debit', 'day': 5},
            {'title': 'Cook & Housekeeping Staff', 'amount': Decimal('7500.00'), 'cat': 'Household Staff & Upkeep', 'pm': 'UPI (GPay / PhonePe / Paytm)', 'day': 2},
            {'title': 'Apartment Maintenance Society', 'amount': Decimal('4200.00'), 'cat': 'Housing & Rent', 'pm': 'UPI (GPay / PhonePe / Paytm)', 'day': 5},
            {'title': 'Cult.fit Gym & Fitness Membership', 'amount': Decimal('1750.00'), 'cat': 'Fitness & Sports', 'pm': 'Credit Card', 'day': 8},
            {'title': 'ACT Fibernet Gigabit Broadband', 'amount': Decimal('1299.00'), 'cat': 'Utilities & Bills', 'pm': 'Credit Card', 'day': 10},
            {'title': 'Netflix & Spotify Family Premium', 'amount': Decimal('1148.00'), 'cat': 'Subscriptions & OTT', 'pm': 'Credit Card', 'day': 18},
        ]
        for r in recurring_data:
            if r['cat'] in categories:
                pm = payment_methods.get(r['pm'])
                RecurringTemplate.objects.update_or_create(
                    user=user,
                    title=r['title'],
                    defaults={
                        'amount': r['amount'],
                        'category': categories[r['cat']],
                        'payment_method': pm,
                        'account': pm.default_account if pm else None,
                        'day_of_month': r['day'],
                        'is_active': True
                    }
                )
        self.stdout.write(self.style.SUCCESS(f"✓ Seeded {len(recurring_data)} Recurring Templates"))

        # 5. Target Months (Current & Previous)
        now = timezone.localdate()
        target_months = []
        if now.month == 1:
            prev_y, prev_m = now.year - 1, 12
        else:
            prev_y, prev_m = now.year, now.month - 1
        target_months.append((prev_y, prev_m))
        target_months.append((now.year, now.month))

        # 6. Seed Budgets for both months
        for y, m in target_months:
            MonthlyBudget.objects.update_or_create(
                user=user,
                year=y, month=m, category=None,
                defaults={'limit_amount': Decimal('90000.00')}
            )
            cat_caps = {
                'Housing & Rent': Decimal('38000.00'),
                'Utilities & Bills': Decimal('6000.00'),
                'Groceries & Daily Essentials': Decimal('14000.00'),
                'Food Delivery & Dining Out': Decimal('12000.00'),
                'Transport & Fuel': Decimal('8000.00'),
                'Cabs & Public Transit': Decimal('4000.00'),
                'Healthcare & Pharmacy': Decimal('5000.00'),
                'Fitness & Sports': Decimal('3000.00'),
                'Subscriptions & OTT': Decimal('3000.00'),
                'Shopping & Fashion': Decimal('12000.00'),
            }
            for cat_name, limit in cat_caps.items():
                if cat_name in categories:
                    MonthlyBudget.objects.update_or_create(
                        user=user,
                        year=y, month=m, category=categories[cat_name],
                        defaults={'limit_amount': limit}
                    )
        self.stdout.write(self.style.SUCCESS("✓ Seeded Monthly Budgets"))

        # 7. Seed Realistic Household Transactions & Account Links
        sample_transactions = [
            (1, 'Apartment Rent (Indiranagar)', Decimal('32000.00'), 'Housing & Rent', 'Net Banking / Auto-Debit', accounts['HDFC Salary Account'], '#rent, #fixed', 'Monthly rent transfer to landlord', 'UPI/2611019283'),
            (2, 'Cook & Maid Salary', Decimal('7500.00'), 'Household Staff & Upkeep', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#household, #salary', 'Monthly domestic staff settlement', 'UPI/2611029481'),
            (3, 'Nature Basket Groceries', Decimal('2840.50'), 'Groceries & Daily Essentials', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#groceries', 'Weekly organic supplies and dairy', 'POS/NB-7491'),
            (4, 'Shell Fuel Station - Petrol', Decimal('3200.00'), 'Transport & Fuel', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#fuel, #car', 'Full tank fuel Shell V-Power', 'POS/SH-8821'),
            (5, 'Mutual Fund SIP - Index Nifty 50', Decimal('20000.00'), 'Mutual Funds & SIPs', 'Net Banking / Auto-Debit', accounts['HDFC Salary Account'], '#sip, #wealth', 'Automated monthly mandate', 'ACH/ZERODHA-1'),
            (5, 'Mutual Fund SIP - Flexi Cap', Decimal('15000.00'), 'Mutual Funds & SIPs', 'Net Banking / Auto-Debit', accounts['HDFC Salary Account'], '#sip, #wealth', 'Automated monthly mandate', 'ACH/GROWW-2'),
            (5, 'Apartment Maintenance Society', Decimal('4200.00'), 'Housing & Rent', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#maintenance', 'Quarterly common area upkeep', 'UPI/SOC-4412'),
            (6, 'Swiggy Gourmet Dinner', Decimal('1240.00'), 'Food Delivery & Dining Out', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#dining, #weekend', 'Dinner from Toit Brewpub', 'SWIGGY-99128'),
            (7, 'Zepto Quick Groceries', Decimal('680.00'), 'Groceries & Daily Essentials', 'UPI Lite / Digital Wallet', accounts['SBI Savings Account'], '#groceries', 'Milk, eggs, and bread morning run', 'ZEPTO-8311'),
            (8, 'Cult.fit Gym Membership', Decimal('1750.00'), 'Fitness & Sports', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#fitness, #gym', 'Monthly Cult pass subscription', 'CULT-9281'),
            (9, 'Apollo Pharmacy Medicines', Decimal('1450.00'), 'Healthcare & Pharmacy', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#health, #pharmacy', 'Routine vitamins and first-aid replenishment', 'APOLLO-3829'),
            (10, 'ACT Fibernet Gigabit Broadband', Decimal('1299.00'), 'Utilities & Bills', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#internet, #wfh', '300 Mbps unlimited optical fibre', 'ACT-19283'),
            (11, 'Uber Premier Airport Ride', Decimal('1420.00'), 'Cabs & Public Transit', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#cabs, #travel', 'Ride to Kempegowda Intl Airport', 'UBER-9821'),
            (12, 'Starbucks Coffee & Snacks', Decimal('780.00'), 'Food Delivery & Dining Out', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#cafe, #meeting', 'Iced Americano + Almond Croissant', 'POS/SB-1920'),
            (13, 'Amazon.in Electronics - Anker Hub', Decimal('2899.00'), 'Electronics & Gadgets', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#electronics, #wfh', 'USB-C multiport adapter for desk setup', 'AMZN-992182'),
            (14, 'D-Mart Monthly Pantry Run', Decimal('6450.00'), 'Groceries & Daily Essentials', 'Debit Card', accounts['HDFC Salary Account'], '#groceries, #pantry', 'Monthly dry rations, detergents, and pantry bulk', 'POS/DMART-8291'),
            (15, 'BESCOM Electricity Bill', Decimal('2450.00'), 'Utilities & Bills', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#electricity, #utilities', 'October/November power consumption', 'BESCOM-91823'),
            (16, 'Blue Tokai Coffee Roasters', Decimal('950.00'), 'Food Delivery & Dining Out', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#coffee, #artisan', 'Single estate whole beans roasted', 'BT-7721'),
            (17, 'Ola Cab Commute to Tech Park', Decimal('380.00'), 'Cabs & Public Transit', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#commute', 'Office return during peak rain', 'OLA-3312'),
            (18, 'Netflix & Spotify Family Premium', Decimal('1148.00'), 'Subscriptions & OTT', 'Credit Card', accounts['HDFC Regalia Gold Credit Card'], '#subscriptions, #ott', 'Monthly streaming family plan', 'SUB-4821'),
            (19, 'Zomato Biryani Lunch Box', Decimal('890.00'), 'Food Delivery & Dining Out', 'Meal & Food Card (Pluxee / Sodexo)', accounts['SBI Savings Account'], '#dining', 'Meghana Foods chicken boneless biryani', 'ZOMATO-1182'),
            (20, 'Uniqlo Apparel Shopping', Decimal('5990.00'), 'Shopping & Fashion', 'Credit Card', accounts['HDFC Regalia Gold Credit Card'], '#apparel, #winter', 'Airism tees and ultra-light vest', 'UNIQLO-3391'),
            (21, 'Namma Metro Smart Card Recharge', Decimal('500.00'), 'Cabs & Public Transit', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#metro, #public-transit', 'Green/Purple line card balance top-up', 'METRO-9928'),
            (22, 'Urban Company Deep Cleaning', Decimal('2400.00'), 'Household Staff & Upkeep', 'UPI (GPay / PhonePe / Paytm)', accounts['HDFC Salary Account'], '#home, #service', 'Bathroom and balcony deep sanitization', 'UC-88219'),
            (23, 'Blinkit Instant Groceries', Decimal('490.00'), 'Groceries & Daily Essentials', 'UPI Lite / Digital Wallet', accounts['SBI Savings Account'], '#groceries', 'Fresh vegetables and coriander bundle', 'BLINKIT-9182'),
            (24, 'HPCL Fuel Station', Decimal('2500.00'), 'Transport & Fuel', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#fuel, #car', 'City driving fuel replenishment', 'HPCL-7721'),
            (25, 'Doctor Consultation - Manipal', Decimal('1200.00'), 'Healthcare & Pharmacy', 'Credit Card', accounts['HDFC Regalia Gold Credit Card'], '#health, #doctor', 'Annual preventive physician health checkup', 'MANIPAL-2819'),
            (26, 'BookMyShow Movie Tickets', Decimal('1150.00'), 'Entertainment & Movies', 'Credit Card', accounts['ICICI Amazon Pay Credit Card'], '#entertainment, #weekend', 'PVR IMAX 2 tickets with caramel popcorn', 'BMS-99120'),
            (27, 'Bakehouse Pastries & Sourdough', Decimal('620.00'), 'Food Delivery & Dining Out', 'Cash', accounts['Physical Cash Wallet'], '#bakery, #snacks', 'Fresh artisan country loaf and pain au chocolat', ''),
            (28, 'Emergency Fund Top-up (Liquid Fund)', Decimal('10000.00'), 'Emergency Fund', 'Net Banking / Auto-Debit', accounts['HDFC Salary Account'], '#savings, #safety', 'Parag Parikh Liquid Fund deposit', 'ACH/PPFAS-99'),
        ]

        total_seeded_expenses = 0
        for y, m in target_months:
            _, last_day = calendar.monthrange(y, m)
            if y == now.year and m == now.month:
                max_day = min(now.day, last_day)
            else:
                max_day = last_day

            for day, title, amount, cat_name, pm_name, acc_obj, tags, notes, ref in sample_transactions:
                if day > max_day:
                    continue
                txn_date = date(y, m, day)
                is_rec = 'Rent' in title or 'SIP' in title or 'Cook' in title or 'ACT' in title or 'Netflix' in title
                
                cat_obj = categories.get(cat_name)
                pm_obj = payment_methods.get(pm_name)
                if cat_obj and pm_obj:
                    existing = Expense.objects.filter(user=user, title=title, date=txn_date).first()
                    if existing:
                        existing.amount = amount
                        existing.category = cat_obj
                        existing.payment_method = pm_obj
                        existing.account = acc_obj
                        existing.tags = tags
                        existing.notes = notes
                        existing.receipt_ref = ref
                        existing.is_recurring = is_rec
                        existing.save()
                    else:
                        Expense.objects.create(
                            user=user,
                            title=title,
                            date=txn_date,
                            amount=amount,
                            category=cat_obj,
                            payment_method=pm_obj,
                            account=acc_obj,
                            tags=tags,
                            notes=notes,
                            receipt_ref=ref,
                            is_recurring=is_rec
                        )
                    total_seeded_expenses += 1

        self.stdout.write(self.style.SUCCESS(f"✓ Seeded {total_seeded_expenses} Realistic Household Transactions"))

        # 8. Seed Cash Flow Transfers (Salary, Self-Transfers, CC Bill Payments)
        total_transfers = 0
        for y, m in target_months:
            _, last_day = calendar.monthrange(y, m)
            max_d = min(now.day, last_day) if (y == now.year and m == now.month) else last_day

            # 1. Monthly Tech Salary Credit (Day 1)
            if 1 <= max_d:
                AccountTransfer.objects.update_or_create(
                    user=user,
                    date=date(y, m, 1),
                    transfer_type=AccountTransfer.TYPE_INCOME_DEPOSIT,
                    to_account=accounts['HDFC Salary Account'],
                    defaults={
                        'amount': Decimal('175000.00'),
                        'notes': f"Monthly Salary Credit ({calendar.month_name[m]} {y})",
                    }
                )
                total_transfers += 1

            # 2. Self Transfer: HDFC to SBI Secondary Savings (Day 3)
            if 3 <= max_d:
                AccountTransfer.objects.update_or_create(
                    user=user,
                    date=date(y, m, 3),
                    transfer_type=AccountTransfer.TYPE_SELF_TRANSFER,
                    from_account=accounts['HDFC Salary Account'],
                    to_account=accounts['SBI Savings Account'],
                    defaults={
                        'amount': Decimal('20000.00'),
                        'notes': 'Monthly allocation to SBI secondary contingency reserve',
                    }
                )
                total_transfers += 1

            # 3. CC Bill Payment: HDFC to ICICI Amazon Pay (Day 4)
            if 4 <= max_d:
                AccountTransfer.objects.update_or_create(
                    user=user,
                    date=date(y, m, 4),
                    transfer_type=AccountTransfer.TYPE_CC_BILL_PAYMENT,
                    from_account=accounts['HDFC Salary Account'],
                    to_account=accounts['ICICI Amazon Pay Credit Card'],
                    defaults={
                        'amount': Decimal('18500.00'),
                        'notes': 'Autopay previous cycle statement bill',
                    }
                )
                total_transfers += 1

        self.stdout.write(self.style.SUCCESS(f"✓ Seeded {total_transfers} Cash Flow Transfers & Bill Payments"))

        # 9. Seed Default UserProfile
        default_pm = payment_methods.get('UPI (GPay / PhonePe / Paytm)')
        default_cat = Category.objects.filter(user=user, name='Food Delivery & Dining Out').first()
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'full_name': 'Shreesha Gundmi',
                'email': user.email or 'shreesha@example.com',
                'phone': '+91 98765 43210',
                'city': 'Bengaluru',
                'timezone': 'Asia/Kolkata',
                'cycle_start_day': 1,
                'monthly_income': Decimal('175000.00'),
                'target_savings_pct': Decimal('25.00'),
                'budget_warning_threshold': 80,
                'bill_reminder_days': 3,
                'privacy_mode': False,
                'table_density': 'comfortable',
                'theme_preference': 'system',
                'default_payment_method': default_pm,
                'default_category': default_cat,
            }
        )
        self.stdout.write(self.style.SUCCESS("✓ Seeded Default UserProfile (Shreesha Gundmi)"))
        self.stdout.write(self.style.SUCCESS("🎉 PaisaFlow Database Seeding Complete!"))
