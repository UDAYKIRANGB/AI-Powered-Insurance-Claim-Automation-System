from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import Policy, Property, User, Vehicle


class Command(BaseCommand):
    help = 'Create demo users, vehicles, a property and policies for local testing (safe to run repeatedly).'

    def add_arguments(self, parser):
        parser.add_argument('--skip-admin', action='store_true',
                            help='Do not create the Django superuser (use this on any public deployment); creates a non-staff senior adjuster instead.')

    def handle(self, *args, **options):
        today = timezone.localdate()

        def user(email, first, last, role, password, **extra):
            u, created = User.objects.get_or_create(email=email, defaults=dict(
                username=email.split('@')[0], first_name=first, last_name=last, role=role, **extra))
            if created:
                u.set_password(password)
                u.save()
            return u

        demo = user('demo@insureai.com', 'Arjun', 'Mehta', 'policyholder', 'Demo@12345')
        user('adjuster@insureai.com', 'Priya', 'Sharma', 'adjuster', 'Adjuster@123')
        if options['skip_admin']:
            user('senior@insureai.com', 'Senior', 'Adjuster', 'admin', 'Senior@12345')      # senior adjuster role, no Django admin access
        else:
            user('admin@insureai.com', 'Admin', 'User', 'admin', 'Admin@12345', is_staff=True, is_superuser=True)

        def vehicle(reg, klass, make, model, year, cc):
            return Vehicle.objects.get_or_create(registration_number=reg, defaults=dict(
                owner=demo, vehicle_class=klass, make=make, model=model, year=year, engine_cc=cc))[0]

        flat = Property.objects.get_or_create(owner=demo, address='Flat 4B, Prestige Towers, Madhapur', defaults=dict(
            property_type='apartment', city='Hyderabad', state='Telangana', pincode='500081', area_sqft=1850,
            built_year=2015, market_value=3500000))[0]
        rows = [
            ('POL-V2W-1001', 'vehicle_2w', 'comprehensive', 165000, 8250, vehicle('TS09EF4521', '2w_bike', 'Royal Enfield', 'Classic 350', 2022, 349), None),
            ('POL-V4W-1002', 'vehicle_4w', 'comprehensive', 780000, 22500, vehicle('TS10GH7892', '4w_suv', 'Hyundai', 'Creta', 2021, 1497), None),
            ('POL-VCOM-1003', 'vehicle_com', 'comprehensive', 1800000, 48000, vehicle('TS15UB9021', 'com_mini', 'Tata', '407', 2020, 3300), None),
            ('POL-HLT-1004', 'health', 'family_floater', 500000, 18000, None, None),
            ('POL-HOM-1005', 'home', 'building_contents', 3500000, 6500, None, flat),
        ]
        for number, line, ptype, cover, premium, veh, prop in rows:
            Policy.objects.get_or_create(policy_number=number, defaults=dict(
                user=demo, insurance_line=line, policy_type=ptype, sum_insured=cover, idv=cover if veh else None,
                premium_amount=premium, vehicle=veh, property=prop, members_covered=4 if line == 'health' else 1,
                start_date=today - timedelta(days=200), end_date=today + timedelta(days=165)))
        self.stdout.write(self.style.SUCCESS('Demo data ready.'))
        if not settings.DEBUG:                   # hosted servers: never write passwords into logs (they are in the README)
            accounts = ['demo@insureai.com', 'adjuster@insureai.com', 'senior@insureai.com' if options['skip_admin'] else 'admin@insureai.com']
            self.stdout.write('  Accounts created: ' + ', '.join(accounts))
            return
        self.stdout.write('  User     demo@insureai.com      / Demo@12345')
        self.stdout.write('  Adjuster adjuster@insureai.com  / Adjuster@123')
        if options['skip_admin']:
            self.stdout.write('  Senior   senior@insureai.com    / Senior@12345  (no Django admin access)')
        else:
            self.stdout.write('  Admin    admin@insureai.com     / Admin@12345   (Django admin: /admin/)')