from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from .models import User
from . import validators as v


class RegisterForm(UserCreationForm):
    email = forms.EmailField(label="Почта")
    username = forms.CharField(label="Логин", max_length=150)

    class Meta:
        model = User
        fields = ("email", "username", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Email уже занят")
        return email

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Логин уже занят")
        return username

    def save(self, commit=True):

        return self.cleaned_data


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label="Почта")


class ConfirmEmailForm(forms.Form):
    code = forms.CharField(
        label="Код из письма",
        max_length=6,
        min_length=4,
    )

    def clean_code(self):
        value = (self.cleaned_data["code"] or "").strip()
        if not value.isdigit():
            raise forms.ValidationError("Код должен состоять только из цифр")
        return value.zfill(6)


class VerificationForm(forms.Form):
    full_name = forms.CharField(label="ФИО", max_length=255)
    passport_series = forms.CharField(
        label="Серия паспорта",
        max_length=10,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "off",
                "placeholder": "4510",
                "pattern": r"\d{2}\s?\d{2}",
            }
        ),
    )
    passport_number = forms.CharField(
        label="Номер паспорта",
        max_length=10,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "off",
                "placeholder": "123456",
                "pattern": r"\d{6}",
            }
        ),
    )
    birth_date = forms.DateField(
        label="Дата рождения",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    issued_by = forms.CharField(label="Кем выдан", widget=forms.Textarea(attrs={"rows": 2}))
    issue_date = forms.DateField(
        label="Дата выдачи",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    department_code = forms.CharField(
        label="Код подразделения",
        max_length=7,
        required=False,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "placeholder": "123-456",
                "pattern": r"\d{3}-?\d{3}",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        bmin, bmax = v.birth_date_input_bounds()
        imin, imax = v.issue_date_input_bounds()
        self.fields["birth_date"].widget.attrs.update({"min": bmin, "max": bmax})
        self.fields["issue_date"].widget.attrs.update({"min": imin, "max": imax})

    def clean_passport_series(self):
        return v.clean_passport_series(self.cleaned_data["passport_series"])

    def clean_passport_number(self):
        return v.clean_passport_number(self.cleaned_data["passport_number"])

    def clean_department_code(self):
        return v.clean_department_code(self.cleaned_data.get("department_code", ""))

    def clean_birth_date(self):
        return v.clean_birth_date(self.cleaned_data["birth_date"])

    def clean_issue_date(self):
        return v.clean_issue_date(self.cleaned_data["issue_date"])

    def clean(self):
        cleaned = super().clean()
        birth = cleaned.get("birth_date")
        issued = cleaned.get("issue_date")
        if birth and issued:
            try:
                cleaned["issue_date"] = v.clean_issue_date(issued, birth_date=birth)
            except ValidationError as exc:
                self.add_error("issue_date", exc)
        return cleaned


class ProfileForm(forms.Form):
    nickname = forms.CharField(label="Никнейм", max_length=64, required=False)
    bio = forms.CharField(label="О себе", widget=forms.Textarea(attrs={"rows": 3}), required=False)
    avatar = forms.ImageField(label="Аватар", required=False)
    background = forms.ImageField(label="Фон профиля", required=False)
    clear_avatar = forms.BooleanField(label="Удалить аватар", required=False)
    clear_background = forms.BooleanField(label="Удалить фон", required=False)


class VerificationReviewForm(forms.Form):
    approve = forms.BooleanField(label="Одобрить", required=False)
    comment = forms.CharField(label="Комментарий", required=False, widget=forms.Textarea(attrs={"rows": 2}))
