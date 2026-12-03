from django import forms

from communities.models import Community
from communities.services import communities_for_posting

from .models import Post


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"multiple": True, "accept": "image/*,.pdf,.doc,.docx"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if not data:
            if self.required:
                return single_clean(data, initial)
            return []
        if isinstance(data, (list, tuple)):
            cleaned = []
            for item in data:
                value = single_clean(item, initial)
                if value:
                    cleaned.append(value)
            return cleaned
        value = single_clean(data, initial)
        return [value] if value else []


class PostForm(forms.Form):
    title = forms.CharField(label="Заголовок", max_length=200, required=False)
    body = forms.CharField(
        label="Текст",
        widget=forms.Textarea(attrs={"rows": 6, "placeholder": "Текст поста"}),
        required=False,
    )
    post_type = forms.ChoiceField(
        label="Тип",
        choices=Post.PostType.choices,
        initial=Post.PostType.TEXT,
        required=False,
    )
    media_layout = forms.ChoiceField(
        label="Фото",
        choices=Post.MediaLayout.choices,
        initial=Post.MediaLayout.COLLAGE,
        required=False,
        widget=forms.RadioSelect,
    )
    community = forms.ModelChoiceField(
        label="Сообщество",
        queryset=Community.objects.none(),
        required=False,
        empty_label="Личный пост",
    )
    files = MultipleFileField(label="Вложения", required=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["files"].widget.attrs.update({"data-file-input": "1"})
        if user is not None:
            self.fields["community"].queryset = communities_for_posting(user)

    def clean(self):
        cleaned = super().clean()
        body = (cleaned.get("body") or "").strip()
        files = cleaned.get("files") or []
        if not body and not files:
            raise forms.ValidationError("Добавьте текст или хотя бы одно вложение.")
        cleaned["body"] = body
        if not cleaned.get("post_type"):
            cleaned["post_type"] = Post.PostType.TEXT
        if not cleaned.get("media_layout"):
            cleaned["media_layout"] = Post.MediaLayout.COLLAGE
        return cleaned


class CommentForm(forms.Form):
    body = forms.CharField(label="Комментарий", widget=forms.Textarea(attrs={"rows": 3}))
