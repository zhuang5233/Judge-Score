from collections import defaultdict
import re

from django import forms
from django.forms import BaseFormSet, formset_factory

from .models import Official


FIELDS = ("category", "position", "name", "unit")


class StaffForm(forms.ModelForm):
    class Meta:
        model = Official
        fields = FIELDS
        labels = {"category": "类别"}

    position = forms.CharField(label="职务", max_length=50, required=False)
    category = forms.ChoiceField(label="类别", choices=[
        ("", "选择类别"), ("仲裁委员会", "仲裁委员会"), ("赛事官员", "技术官员"), ("评分裁判", "评分裁判"),
    ])

    def clean(self):
        data = super().clean()
        if data.get("category") == "评分裁判":
            data["position"] = "评分裁判"
        elif data.get("category") and not data.get("position"):
            self.add_error("position", "请填写职务")
        return data


class StaffFormSet(BaseFormSet):
    def clean(self):
        if any(self.errors):
            return
        if self.initial_form_count() != len(self.initial or ()) or self.total_form_count() < self.initial_form_count():
            raise forms.ValidationError("人员清单已更新，请重新打开赛事资料。")
        seen = set()
        for form in self.forms:
            data = form.cleaned_data
            if not data or data.get("DELETE"):
                continue
            key = tuple(data[field] for field in FIELDS)
            if key in seen:
                raise forms.ValidationError("人员名单中有重复记录。")
            seen.add(key)

    def changes(self):
        for form in self.forms:
            data = form.cleaned_data
            if data:
                before = form.initial or None
                after = None if data.get("DELETE") else {field: data[field] for field in FIELDS}
                yield before, after


Staff = formset_factory(StaffForm, formset=StaffFormSet, extra=0, can_delete=True)


def identity(person):
    return (person.category, "" if person.category == "评分裁判" else person.position, person.name, person.unit)


def legacy_seat(person):
    if person.category == "评分裁判":
        match = re.fullmatch(r"(?:J|评分裁判|裁判)?\s*([1-7])(?:号|席)?", person.position.strip().upper())
        if match:
            return "J" + match[1]
    return ""


def roster(meeting):
    people = meeting.officials
    if people is None:
        if not meeting.pk:
            return []
        people = Official.objects.filter(event__meeting=meeting).order_by(*FIELDS).values(*FIELDS).distinct()
    # Older meetings may list the same judge at different seats.
    unique = {}
    for person in people:
        if person["category"] == "评分裁判":
            person = dict(person, position="评分裁判")
        unique[tuple(person[field] for field in FIELDS)] = person
    return list(unique.values())


def choices(meeting, event):
    # Some older event copies only contain a subset of the meeting roster.
    existing = {identity(p): p for p in event.official_set.order_by("pk")}
    result = {}
    for index, data in enumerate(roster(meeting)):
        candidate = Official(event=event, **data)
        person = existing.get(identity(candidate), candidate)
        person.choice_id = str(person.pk) if person.pk else f"shared-{index}"
        result[person.choice_id] = person
    return result


def seed(event, meeting):
    Official.objects.bulk_create(Official(event=event, **person) for person in roster(meeting))


def apply(event, changes):
    original = defaultdict(list)
    for person in event.official_set.all():
        original[identity(person)].append(person)
    removed, edited, added = [], [], []
    for before, after in changes:
        matches = original[identity(Official(**before))] if before else []
        if after is None:
            removed.extend(person.pk for person in matches)
        elif not matches:
            added.append(Official(event=event, **after))
        else:
            for person in matches:
                if all(getattr(person, field) == after[field] for field in FIELDS):
                    continue
                seat = legacy_seat(person)
                if seat:
                    person.roundofficial_set.filter(role="").update(role=seat)
                for field, value in after.items():
                    setattr(person, field, value)
                edited.append(person)
    if removed:
        event.official_set.filter(pk__in=removed).delete()
    Official.objects.bulk_update(edited, FIELDS)
    Official.objects.bulk_create(added)
