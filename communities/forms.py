from django import forms

from .models import Community


class CommunityForm(forms.ModelForm):
    tags = forms.CharField(
        label="Теги",
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "спорт, учёба"}),
    )

    class Meta:
        model = Community
        fields = ("name", "description", "tags", "cover", "is_public")
        labels = {
            "name": "Название",
            "description": "Описание",
            "cover": "Обложка",
            "is_public": "Публичное",
        }
