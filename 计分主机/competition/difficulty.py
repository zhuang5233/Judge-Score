from decimal import Decimal
import json
from pathlib import Path
from django.core.exceptions import ValidationError

TABLE=json.loads(Path(__file__).with_name("dd_20230623.json").read_text())

def event_table(event):
    table=TABLE.copy()
    for code,factors in event.dd_overrides.items():
        if factors is None: table.pop(code,None)
        else: table[code]=factors
    return table


def difficulty(code,category,event=None):
    table=event_table(event) if event is not None else TABLE
    if category not in ("M","F"):
        raise ValidationError("采用 FIS 表时必须选择男女 DD 栏别")
    if code not in table:
        raise ValidationError(f"动作库中没有 {code}")
    return Decimal(table[code][category])


def entry_categories(round_obj):
    """Use roster identities within this event, discipline and group."""
    from .registration import entries
    from .teams import roster_for
    sexes = {"男": "M", "女": "F"}
    mapping = {}
    roster = roster_for(round_obj)
    if roster:
        if round_obj.discipline == "AES":
            sides = {}
            for member in roster.members:
                if member["slot"] != "替补":
                    sides.setdefault(member["team"], set()).add(member["gender"])
            mapping.update({bib: sexes.get(next(iter(values)), "") for bib, values in sides.items() if len(values) == 1})
        else:
            mapping.update({m["bib"]: sexes.get(m["gender"], "") for m in roster.members})
    for bib, sex in entries(round_obj).values_list("bib", "sex"):
        if sex in sexes and not mapping.get(bib):
            mapping[bib] = sexes[sex]
    return mapping


def entry_category(attempt, categories):
    group = attempt.round.group
    group_category = "M" if group.startswith("男子") else "F" if group.startswith("女子") else ""
    return attempt.dd_category or categories.get(attempt.bib) or group_category


def edited_dd(attempt, code, category, posted):
    from .rules import number
    mode = posted.get("dd_mode", "keep")
    if mode == "manual" and posted.get("dd_for", code) == code:
        value = number(posted.get("dd", ""))
        if not 0 < value < 100 or value.as_tuple().exponent < -4:
            raise ValueError("DD 应大于 0、小于 100，最多四位小数")
        return value
    if mode not in ("auto", "restore") and attempt.dd and code == attempt.code and (category == attempt.dd_category or not attempt.dd_category and not posted.get("dd_category")):
        return attempt.dd
    pair = event_table(attempt.round.event).get(code)
    if not pair:
        raise ValueError("未收录该动作，请填写本跳 DD")
    if category in ("M", "F"):
        return Decimal(pair[category])
    if Decimal(pair["M"]) == Decimal(pair["F"]):
        return Decimal(pair["M"])
    raise ValueError("请选择本名运动员采用的 DD 栏别")
