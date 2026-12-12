from django import forms
from django.forms import BaseFormSet,formset_factory


SECTIONS=(('inrun','助滑道'),('table','平台'),('landing','着陆坡'))
ALIASES={'助滑道':'inrun','inrun':'inrun','in-run':'inrun','平台':'table','table':'table','着陆坡':'landing','着陆区':'landing','landing':'landing'}


class CourseForm(forms.Form):
    def __init__(self,*args,course,**kwargs):
        self.previous={ALIASES.get(row['section'].lower()):row for row in course if row['section'].lower() in ALIASES}
        initial={f'{key}_{field}':row.get(field) for key,row in self.previous.items() for field in ('length','slope')}
        super().__init__(*args,initial=initial,**kwargs)
        for key,label in SECTIONS:
            self.fields[key+'_length']=forms.DecimalField(label=label+'距离',max_digits=7,decimal_places=2,min_value=0,required=False)
            self.fields[key+'_slope']=forms.DecimalField(label=label+'坡度',max_digits=5,decimal_places=2,required=False)
        self.rows=[dict(label=label,length=self[key+'_length'],slope=self[key+'_slope']) for key,label in SECTIONS]

    def course_rows(self):
        rows=[]
        for key,label in SECTIONS:
            row=dict(section=label,length=self.cleaned_data[key+'_length'],slope=self.cleaned_data[key+'_slope'],height=self.previous.get(key,{}).get('height'))
            if any(row[field] is not None for field in ('length','slope','height')):rows.append(row)
        return rows


class KickerForm(forms.Form):
    section=forms.CharField(label='台号',max_length=50)
    length=forms.DecimalField(label='距离',max_digits=7,decimal_places=2,min_value=0,required=False)
    height=forms.DecimalField(label='高度',max_digits=7,decimal_places=2,min_value=0,required=False)
    slope=forms.DecimalField(label='坡度',max_digits=5,decimal_places=2,required=False)

    def clean_section(self):
        value=self.cleaned_data['section']
        if value.isdecimal():value='跳台'+value
        if value.lower() in ALIASES:raise forms.ValidationError('助滑道、平台和着陆坡请在左表填写')
        return value


class KickerFormSet(BaseFormSet):
    def clean(self):
        if any(self.errors):return
        numbers=[]
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get('DELETE'):continue
            numbers.append(form.cleaned_data['section'])
        if len(numbers)!=len(set(numbers)):raise forms.ValidationError('台号不能重复')


Kickers=formset_factory(KickerForm,formset=KickerFormSet,extra=0,can_delete=True,max_num=64,validate_max=True)


def kicker_initial(course):
    rows=[]
    for row in course:
        if row['section'].lower() in ALIASES:continue
        item=dict(row)
        if item['section'].startswith('跳台') and item['section'][2:].isdecimal():item['section']=item['section'][2:]
        rows.append(item)
    return rows
