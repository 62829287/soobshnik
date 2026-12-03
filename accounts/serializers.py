from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import PersonalData, Profile, Role, User, VerificationRequest
from . import services
from . import validators as v


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = (
            "id",
            "code",
            "name",
            "description",
            "can_moderate_content",
            "can_review_verification",
            "can_manage_backups",
            "can_manage_roles",
        )


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ("bio", "avatar", "background", "updated_at")
        read_only_fields = ("updated_at",)


class UserSerializer(serializers.ModelSerializer):
    role = RoleSerializer(read_only=True)
    profile = ProfileSerializer(read_only=True)
    display_name = serializers.CharField(read_only=True)
    can_use_app = serializers.BooleanField(read_only=True)
    is_online = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "username",
            "nickname",
            "display_name",
            "role",
            "profile",
            "is_email_confirmed",
            "is_identity_verified",
            "can_use_app",
            "is_online",
            "last_seen_at",
            "date_joined",
        )
        read_only_fields = (
            "email",
            "username",
            "is_email_confirmed",
            "is_identity_verified",
            "is_online",
            "last_seen_at",
            "date_joined",
        )


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True)

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Email уже занят")
        return value.lower()

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Логин уже занят")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Пароли не совпадают"})
        validate_password(attrs["password"])
        return attrs

    def create(self, validated_data):
        user, _code, _email_sent = services.register_user(
            email=validated_data["email"],
            username=validated_data["username"],
            password=validated_data["password"],
        )
        return user


class ConfirmEmailSerializer(serializers.Serializer):
    code = serializers.CharField(min_length=4, max_length=6)

    def validate_code(self, value):
        value = (value or "").strip()
        if not value.isdigit():
            raise serializers.ValidationError("Код должен состоять только из цифр")
        return value.zfill(6)

    def save(self, **kwargs):
        user = self.context["request"].user
        return services.confirm_email(user=user, code=self.validated_data["code"])


class VerificationSubmitSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255)
    passport_series = serializers.CharField(max_length=10)
    passport_number = serializers.CharField(max_length=10)
    birth_date = serializers.DateField()
    issued_by = serializers.CharField(max_length=512)
    issue_date = serializers.DateField()
    department_code = serializers.CharField(max_length=10, required=False, allow_blank=True)

    def validate_passport_series(self, value):
        try:
            return v.clean_passport_series(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_passport_number(self, value):
        try:
            return v.clean_passport_number(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_department_code(self, value):
        try:
            return v.clean_department_code(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_birth_date(self, value):
        try:
            return v.clean_birth_date(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_issue_date(self, value):
        try:
            return v.clean_issue_date(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate(self, attrs):
        birth = attrs.get("birth_date")
        issued = attrs.get("issue_date")
        if birth and issued:
            try:
                attrs["issue_date"] = v.clean_issue_date(issued, birth_date=birth)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({"issue_date": exc.messages})
        return attrs

    def create(self, validated_data):
        user = self.context["request"].user
        return services.submit_verification(
            user=user,
            full_name=validated_data["full_name"],
            passport_series=validated_data["passport_series"],
            passport_number=validated_data["passport_number"],
            birth_date=validated_data["birth_date"].isoformat(),
            issued_by=validated_data["issued_by"],
            issue_date=validated_data["issue_date"].isoformat(),
            department_code=validated_data.get("department_code", ""),
        )


class VerificationRequestSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = VerificationRequest
        fields = (
            "id",
            "user",
            "status",
            "review_comment",
            "created_at",
            "reviewed_at",
        )


class VerificationReviewSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    comment = serializers.CharField(required=False, allow_blank=True)

    def save(self, **kwargs):
        request_obj = self.context["verification"]
        reviewer = self.context["request"].user
        return services.review_verification(
            request_obj=request_obj,
            reviewer=reviewer,
            approve=self.validated_data["approve"],
            comment=self.validated_data.get("comment", ""),
        )


class ProfileUpdateSerializer(serializers.Serializer):
    nickname = serializers.CharField(max_length=64, required=False, allow_blank=True)
    bio = serializers.CharField(required=False, allow_blank=True)
    avatar = serializers.ImageField(required=False, allow_null=True)
    background = serializers.ImageField(required=False, allow_null=True)
    clear_avatar = serializers.BooleanField(required=False, default=False)
    clear_background = serializers.BooleanField(required=False, default=False)

    def save(self, **kwargs):
        user = self.context["request"].user
        data = self.validated_data
        return services.update_profile(
            user=user,
            nickname=data.get("nickname"),
            bio=data.get("bio"),
            avatar=data.get("avatar"),
            background=data.get("background"),
            clear_avatar=data.get("clear_avatar", False),
            clear_background=data.get("clear_background", False),
        )


class PersonalDataSerializer(serializers.ModelSerializer):

    class Meta:
        model = PersonalData
        fields = (
            "full_name",
            "passport_series",
            "passport_number",
            "birth_date",
            "issued_by",
            "issue_date",
            "department_code",
            "updated_at",
        )
