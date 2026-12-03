import re

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from .models import Policy, Property, User, Vehicle


class RegisterSerializer(serializers.ModelSerializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, validators=[validate_password])
    password_confirm = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ['email', 'first_name', 'last_name', 'phone', 'password', 'password_confirm']

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value

    def validate_phone(self, value):
        if value and not re.fullmatch(r'\+?\d{10,14}', value.replace(' ', '')):
            raise serializers.ValidationError('Enter a valid phone number.')
        return value

    def validate(self, data):
        if data['password'] != data.pop('password_confirm'):
            raise serializers.ValidationError({'password': 'Passwords do not match.'})
        return data

    def create(self, validated_data):
        base = validated_data['email'].split('@')[0][:30]
        username, n = base, 1
        while User.objects.filter(username=username).exists():
            username, n = f'{base}{n}', n + 1
        return User.objects.create_user(username=username, **validated_data)    # role is never client-settable


class UserProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source='get_full_name', read_only=True)

    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name', 'full_name', 'phone', 'role',
                  'profile_photo_url', 'is_phone_verified', 'created_at']
        read_only_fields = ['id', 'email', 'role', 'profile_photo_url', 'is_phone_verified', 'created_at']


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = ['id', 'vehicle_class', 'registration_number', 'make', 'model', 'year', 'engine_cc', 'color',
                  'chassis_number', 'engine_number', 'payload_tons', 'permit_number', 'created_at']
        read_only_fields = ['id', 'created_at']
        extra_kwargs = {'registration_number': {'validators': []}}

    def validate_registration_number(self, value):
        value = value.replace(' ', '').replace('-', '').upper()
        if not re.fullmatch(r'[A-Z0-9]{6,12}', value):
            raise serializers.ValidationError('Enter a valid registration number, e.g. TS09EF4521.')
        qs = Vehicle.objects.filter(registration_number=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This registration number is already registered.')
        return value


class PropertySerializer(serializers.ModelSerializer):
    class Meta:
        model = Property
        fields = ['id', 'property_type', 'address', 'city', 'state', 'pincode', 'area_sqft', 'built_year',
                  'market_value', 'created_at']
        read_only_fields = ['id', 'created_at']


class PolicySerializer(serializers.ModelSerializer):
    vehicle_details = VehicleSerializer(source='vehicle', read_only=True)
    property_details = PropertySerializer(source='property', read_only=True)
    days_remaining = serializers.IntegerField(read_only=True)

    class Meta:
        model = Policy
        fields = ['id', 'policy_number', 'insurance_line', 'policy_type', 'status', 'premium_amount', 'sum_insured',
                  'idv', 'deductible', 'members_covered', 'start_date', 'end_date', 'insurer_name', 'days_remaining',
                  'vehicle_details', 'property_details']
        read_only_fields = fields
