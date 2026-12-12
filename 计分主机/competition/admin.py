from django.contrib import admin
from .models import Event,Round,Attempt,Record,Scorecard

from django.forms.models import BaseInlineFormSet
from django.core.exceptions import ValidationError

class RoundRulesFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors): return
        routes={}
        for form in self.forms:
            if form in self.deleted_forms: continue
            row=form.cleaned_data
            if not row or not row.get("name"): continue
            group=(row["discipline"],row["group"])
            route=routes.setdefault(group,{})
            name=row["name"]
            if name in route: raise ValidationError(f"{group[1]}：轮次名称 {name} 重复")
            target=row.get("next_phase","")
            if row.get("all_advance") and (not target or row["quota"]): raise ValidationError(f"{name}：全员晋级时名额填 0，并填写下一轮")
            if not row.get("all_advance") and bool(row["quota"])!=bool(target):
                raise ValidationError(f"{group[1]} {name}：有晋级名额须填去向，末轮名额填 0 并留空去向")
            route[name]=target
        for form in self.forms:
            row=form.cleaned_data
            if not row or not row.get("name") or form in self.deleted_forms: continue
            route=routes[(row["discipline"],row["group"])]
            if row.get("carry_score") and list(route.values()).count(row["name"])!=1:
                raise ValidationError(f"{row['name']}：累计成绩须有一个已设置的前轮来源")
            if row.get("repeat_qualified") and not row.get("repechage"):
                raise ValidationError(f"{row['name']}：全员再赛须设置后续预赛")
            if not row.get("repechage"): continue
            group=(row["discipline"],row["group"])
            route=routes[group]
            again=row["repechage"]
            if not row["quota"] or again==row["name"] or route.get(again)!=row["next_phase"]:
                raise ValidationError(f"{row['name']}：后续预赛须通往同一决赛")
        for key in routes:
            chain={f.cleaned_data["name"]:f.cleaned_data.get("repechage") for f in self.forms
                   if f not in self.deleted_forms and (f.cleaned_data.get("discipline"),f.cleaned_data.get("group"))==key}
            for name in chain:
                seen=set()
                while name:
                    if name in seen: raise ValidationError("后续预赛不能循环")
                    seen.add(name)
                    name=chain.get(name)
        rules={}
        for form in self.forms:
            row=form.cleaned_data
            if form in self.deleted_forms or not row.get("name"): continue
            discipline=row["discipline"]
            mode=row.get("domestic_roster",False)
            key=(discipline,row["group"])
            if mode and discipline=="AE": raise ValidationError("个人项目无需队伍报名限制")
            if key in rules and mode!=rules[key]: raise ValidationError("同组各轮报名限制须一致")
            rules[key]=mode
        for (_,group),route in routes.items():
            if sum(not x for x in route.values())!=1:
                raise ValidationError(f"{group} 须有且仅有一个最终轮次")
            for name in route:
                visited=set()
                current=name
                while current:
                    if current in visited or current not in route:
                        raise ValidationError(f"{group} {name}：晋级路线成环或去向不存在（{current}）")
                    visited.add(current)
                    current=route[current]

class RulesInline(admin.TabularInline):
    formset=RoundRulesFormSet
    model=Round
    min_num=1
    extra=0
    validate_min=True
    def get_formset(self,request,obj=None,**kwargs):
        return super().get_formset(request,obj,validate_min=True,**kwargs)
    def has_change_permission(self,request,obj=None):
        return not obj or not Attempt.objects.filter(round__event=obj).exists()
    def has_delete_permission(self,request,obj=None):
        return self.has_change_permission(request,obj)

from .models import Official,VenueMeasure
class OfficialsInline(admin.TabularInline):
    model=Official
    extra=0

class MeasuresInline(admin.TabularInline):
    model=VenueMeasure
    extra=0

@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    def has_change_permission(self,request,obj=None):
        return super().has_change_permission(request,obj) and not (obj and obj.archived)
    exclude=["number","purpose"]
    inlines=[RulesInline,OfficialsInline,MeasuresInline]
    list_display=["title","number","season","venue","date"]
    search_fields=["title","number","season","venue"]
    list_filter=["season","date"]
    date_hierarchy="date"

@admin.register(Attempt)
class StartAdmin(admin.ModelAdmin):
    list_display=["sequence","bib","name","round","jump","code","dd","status"]
    def has_change_permission(self,request,obj=None):
        return super().has_change_permission(request,obj) and (not obj or obj.status=="就绪" and not obj.round.event.archived)
    def has_delete_permission(self,request,obj=None):
        return False

@admin.register(Record,Scorecard)
class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self,*args): return False
    def has_change_permission(self,*args): return False
    def has_delete_permission(self,*args): return False
