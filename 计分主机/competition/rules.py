from decimal import Decimal, InvalidOperation, ROUND_DOWN

D = Decimal


def number(raw):
    try:
        value = D(str(raw))
    except InvalidOperation as exc:
        raise ValueError("分值必须为十进制数字") from exc
    if not value.is_finite():
        raise ValueError("分值必须为有限数")
    return value


def card(values, sync=False):
    limits = [2]*5 if sync else [2, 5, 3]
    step = D(".5" if sync else ".1")
    if len(values) != len(limits):
        raise ValueError("分项数量错误")
    scores = [number(v) for v in values]
    if any(not 0 <= v <= limit or v % step for v, limit in zip(scores, limits)):
        raise ValueError("分项超出范围或精度错误")
    return scores


def result(cards, dd, discipline, precision="", method=""):
    factor = number(dd)
    if not 0 < factor < 100 or factor != factor.quantize(D(".0001")):
        raise ValueError("DD 无效")
    if discipline in ("AE", "AET"):
        if len(cards) != 5:
            raise ValueError("需要五席分卡")
        columns = zip(*(card(row) for row in cards))
        base = sum(sum(sorted(col)[1:-1]) for col in columns)
    elif discipline == "AES":
        if len(cards) not in (5, 7) or precision not in ("tenth", "full"):
            raise ValueError("双人规则未配置")
        action = sorted(sum(card(row)) for row in cards[:-3])
        sync = sum(sum(card(row, True)) for row in cards[-3:])
        if len(action) == 2:
            effective = sum(action)
        elif method == "half":
            effective = sum(action)/2
        elif method == "middle":
            effective = sum(action[1:-1])
        else:
            raise ValueError("七席动作取舍未配置")
        base = (effective + sync)*3/5
        if precision == "tenth":
            base = base.quantize(D(".1"), rounding=ROUND_DOWN)
    else:
        raise ValueError("未知项目")
    return (base*factor).quantize(D(".01"), rounding=ROUND_DOWN)

ACTION_FIELDS = (("腾空 Air",2,"0.1"),("姿态 Form",5,"0.1"),("着陆 Landing",3,"0.1"))
SYNC_FIELDS = tuple((label,2,"0.5") for label in ("起跳","旋转","着陆","落区","滑出"))

def seat_fields(round_obj, seat):
    if round_obj.discipline == "AES" and seat > round_obj.seats-3:
        return SYNC_FIELDS
    return ACTION_FIELDS
