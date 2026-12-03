import re
import uuid

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

_property = property      # Policy has a field named `property`, which shadows the builtin inside the class body


class User(AbstractUser):
    ROLES = [('policyholder', 'Policyholder'), ('adjuster', 'Adjuster'), ('admin', 'Admin')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=15, blank=True)
    role = models.CharField(max_length=20, choices=ROLES, default='policyholder', db_index=True)
    profile_photo_url = models.URLField(blank=True)
    profile_photo_public_id = models.CharField(max_length=255, blank=True)
    is_phone_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'first_name', 'last_name']

    class Meta:
        db_table = 'users'

    @property
    def is_claims_staff(self):
        return self.role in ('adjuster', 'admin') or self.is_superuser


def validate_registration(value):
    if not re.fullmatch(r'[A-Z0-9]{6,12}', value or ''):
        raise ValidationError('Enter a valid registration number, e.g. TS09EF4521.')


class Vehicle(models.Model):
    CLASSES = [('2w_bike', '2W Bike'), ('2w_scooter', '2W Scooter'), ('4w_sedan', '4W Sedan'),
               ('4w_suv', '4W SUV'), ('4w_hatchback', '4W Hatchback'), ('com_truck', 'Truck'),
               ('com_bus', 'Bus'), ('com_mini', 'Mini truck')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='vehicles')
    vehicle_class = models.CharField(max_length=30, choices=CLASSES)
    registration_number = models.CharField(max_length=12, unique=True, validators=[validate_registration])
    make = models.CharField(max_length=100)
    model = models.CharField(max_length=100)
    year = models.PositiveSmallIntegerField()
    engine_cc = models.PositiveIntegerField(default=0)
    color = models.CharField(max_length=50, blank=True)
    chassis_number = models.CharField(max_length=50, unique=True, null=True, blank=True)
    engine_number = models.CharField(max_length=50, unique=True, null=True, blank=True)
    payload_tons = models.FloatField(null=True, blank=True)
    permit_number = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'vehicles'

    def save(self, *args, **kwargs):
        self.registration_number = (self.registration_number or '').replace(' ', '').replace('-', '').upper()
        self.chassis_number = self.chassis_number or None     # '' would break the unique index
        self.engine_number = self.engine_number or None
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.make} {self.model} ({self.registration_number})'


class Property(models.Model):
    TYPES = [('apartment', 'Apartment'), ('independent_house', 'Independent house'), ('villa', 'Villa'),
             ('commercial_office', 'Office'), ('commercial_shop', 'Shop'), ('warehouse', 'Warehouse')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='properties')
    property_type = models.CharField(max_length=30, choices=TYPES)
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=10)
    area_sqft = models.FloatField()
    built_year = models.PositiveSmallIntegerField()
    market_value = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'properties'
        verbose_name_plural = 'properties'


class Policy(models.Model):
    LINES = [('vehicle_2w', '2-Wheeler'), ('vehicle_4w', '4-Wheeler'), ('vehicle_com', 'Commercial vehicle'),
             ('health', 'Health'), ('home', 'Home / property')]
    TYPES = [('third_party', 'Third party'), ('comprehensive', 'Comprehensive'), ('own_damage', 'Own damage'),
             ('family_floater', 'Family floater'), ('individual', 'Individual'), ('building', 'Building'),
             ('contents', 'Contents'), ('building_contents', 'Building + contents')]
    STATUS = [('active', 'Active'), ('expired', 'Expired'), ('cancelled', 'Cancelled')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    policy_number = models.CharField(max_length=30, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='policies')
    insurance_line = models.CharField(max_length=20, choices=LINES)
    policy_type = models.CharField(max_length=30, choices=TYPES)
    status = models.CharField(max_length=20, choices=STATUS, default='active')
    premium_amount = models.DecimalField(max_digits=10, decimal_places=2)
    sum_insured = models.DecimalField(max_digits=14, decimal_places=2)
    idv = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    deductible = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='policies')
    property = models.ForeignKey(Property, on_delete=models.SET_NULL, null=True, blank=True, related_name='policies')
    members_covered = models.PositiveSmallIntegerField(default=1)
    start_date = models.DateField()
    end_date = models.DateField()
    insurer_name = models.CharField(max_length=100, default='InsureAI')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'policies'
        verbose_name_plural = 'policies'
        indexes = [models.Index(fields=['user', 'status'], name='pol_user_status_idx'),
                   models.Index(fields=['status', 'end_date'], name='pol_status_end_idx')]
        constraints = [models.CheckConstraint(check=Q(end_date__gt=F('start_date')), name='policy_end_after_start')]

    def clean(self):
        if self.insurance_line.startswith('vehicle') and not self.vehicle_id:
            raise ValidationError({'vehicle': 'A vehicle is required for vehicle policies.'})
        if self.insurance_line == 'home' and not self.property_id:
            raise ValidationError({'property': 'A property is required for home policies.'})

    @_property
    def max_payable(self):
        return self.idv or self.sum_insured

    def covers(self, day):
        return self.status == 'active' and self.start_date <= day <= self.end_date

    @_property
    def days_remaining(self):
        return max(0, (self.end_date - timezone.localdate()).days)

    def __str__(self):
        return self.policy_number
