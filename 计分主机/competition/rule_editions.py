import hashlib
import json
from collections import defaultdict
from django.core import signing
from .models import Attempt, Round, RuleEdition

RULE_FIELDS=("discipline","group","name","jumps","aggregation","quota","next_phase","tie_policy",
             "basis","seats","precision","method","dd_table","unique_codes","domestic_roster","eligibility_required","all_advance","short_policy","start_order","repechage","carry_score","repeat_qualified")

def current(event):
    return list(event.round_set.order_by("pk").values(*RULE_FIELDS)) if event.pk else []

def proposed(formset):
    return [{key:f.cleaned_data[key] for key in RULE_FIELDS} for f in formset.forms
            if f.cleaned_data and not f.cleaned_data.get("DELETE") and f.cleaned_data.get("name")]

def impact(event,existing,new):
    result=[]
    def index(rows):
        return {(r["discipline"],r["group"],r["name"]):r for r in rows}
    before,after=index(existing),index(new)
    for key in sorted(before.keys() | after.keys()):
        a,b=before.get(key),after.get(key)
        if a==b: continue
        changes=[]
        for field in RULE_FIELDS:
            old,new_value=(a or {}).get(field),(b or {}).get(field)
            if old!=new_value:
                changes.append(f"{Round._meta.get_field(field).verbose_name}：{old if old is not None else '—'} → {new_value if new_value is not None else '—'}")
        count=Attempt.objects.filter(round__event=event,round__discipline=key[0],round__group=key[1],round__name=key[2]).count()
        result.append((" · ".join(key),changes,count))
    return result

def consent_key(event,revision,rows,reason):
    raw=json.dumps([event.pk,revision,rows,reason],sort_keys=True,ensure_ascii=False).encode()
    return signing.Signer(salt="event-rule-revision").sign(hashlib.sha256(raw).hexdigest())

def save_edition(event,old,new,operator,reason):
    if old==new: return
    latest=RuleEdition.objects.filter(event=event).order_by("-version").first()
    version=latest.version if latest else 0
    if not latest and old:
        RuleEdition.objects.create(event=event,version=1,rules=old,reason="升级前已登记规则")
        version=1
    RuleEdition.objects.create(event=event,version=version+1,rules=new,reason=reason,editor=operator)
