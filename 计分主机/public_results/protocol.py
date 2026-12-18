"""The only data contract accepted by the public mirror. No judging records."""
import re
import math
from datetime import datetime

IDENTITY={"id","sequence","bib","name","unit","code","dd","ramp","right_ramp","jump"}
ROW={"id","sequence","bib","name","unit","team","member","code","dd","ramp","jump","outcome","score"}
RANK={"bib","name","unit","rank","score"}
STAGE={"id","event","group","name","discipline","phase","paused","current","upcoming","rows","standings","version","published_at","published_id"}
ROOT={"schema","title","venue","date","publishing","live_round","rounds"}


def exact_keys(value,keys):
    if not isinstance(value,dict) or set(value)!=keys:raise ValueError("成绩字段与公开协议不一致")


def scalar_fields(row):
    for value in row.values():
        if value is not None and type(value) not in (str,int,float,bool):raise ValueError("公开字段仅接收文字与数值")
        if isinstance(value,str) and len(value)>1000:raise ValueError("公开字段过长")
        if isinstance(value,float) and not math.isfinite(value):raise ValueError("数值无效")


def validate(payload):
    exact_keys(payload,ROOT)
    if type(payload["schema"]) is not int or payload["schema"]!=1 or type(payload["publishing"]) is not bool:raise ValueError("公开协议版本无效")
    for key in ("title","venue","date"):
        if not isinstance(payload[key],str) or len(payload[key])>500:raise ValueError("赛事信息无效")
    if not isinstance(payload["rounds"],list) or len(payload["rounds"])>200:raise ValueError("轮次数量无效")
    ids=[]
    for stage in payload["rounds"]:
        if "starts" in stage:
            exact_keys(stage,STAGE | {"starts","overall","qualified"})
            for key,names in (("starts",IDENTITY | {"team","member"}),("overall",RANK),("qualified",RANK)):
                if not isinstance(stage[key],list) or len(stage[key])>10000:
                    raise ValueError("转播数据无效")
                for row in stage[key]:
                    exact_keys(row,names)
                    scalar_fields(row)
        else:
            exact_keys(stage,STAGE)
        for key in ("event","group","name"):
            if not isinstance(stage[key],str) or len(stage[key])>500:raise ValueError("比赛信息无效")
        if type(stage["paused"]) is not bool:raise ValueError("暂停状态无效")
        if stage["published_at"] is not None:datetime.fromisoformat(stage["published_at"])
        if stage["discipline"] not in ("AE","AET","AES") or stage["phase"] not in ("准备","开始","完赛"):raise ValueError("比赛阶段无效")
        if not isinstance(stage["id"],str) or not stage["id"].isdigit() or stage["id"] in ids:raise ValueError("轮次编号无效")
        ids.append(stage["id"])
        if type(stage["version"]) is not int or stage["version"]<0:raise ValueError("成绩版本无效")
        if stage["current"] is not None:
            exact_keys(stage["current"],IDENTITY);scalar_fields(stage["current"])
        for key,fields in (("upcoming",IDENTITY),("rows",ROW),("standings",RANK)):
            if not isinstance(stage[key],list) or len(stage[key])>10000:raise ValueError("公开数据条目无效")
            for row in stage[key]:
                exact_keys(row,fields)
                scalar_fields(row)
    if payload["live_round"] is not None and payload["live_round"] not in ids:raise ValueError("当前轮次不在赛事内")
    return payload


def valid_code(code):
    return bool(re.fullmatch(r"[a-f0-9]{12}",code))
