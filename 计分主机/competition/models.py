from django.db import models
from django.core.exceptions import ValidationError
from django.conf import settings
import uuid


def public_code():
    return uuid.uuid4().hex[:12]


class HostNetwork(models.Model):
    address=models.GenericIPAddressField(protocol="IPv4",blank=True,null=True)


class CloudConnection(models.Model):
    endpoint=models.URLField(blank=True)
    token=models.TextField(blank=True)
    checked_at=models.DateTimeField(null=True,blank=True)
    error=models.CharField(max_length=240,blank=True)


class PublicFeed(models.Model):
    meeting=models.OneToOneField("Meeting",null=True,blank=True,on_delete=models.CASCADE)
    event=models.OneToOneField("Event",null=True,blank=True,on_delete=models.CASCADE)
    code=models.CharField(max_length=12,unique=True,default=public_code,editable=False)
    enabled=models.BooleanField(default=False)
    revision=models.PositiveBigIntegerField(default=0)
    acknowledged=models.PositiveBigIntegerField(default=0)
    payload=models.JSONField(default=dict,blank=True)
    updated=models.DateTimeField(auto_now=True)
    attempted_at=models.DateTimeField(null=True,blank=True)
    synced_at=models.DateTimeField(null=True,blank=True)
    error=models.CharField(max_length=240,blank=True)

    class Meta:
        constraints=[models.CheckConstraint(condition=(models.Q(meeting__isnull=False,event__isnull=True)|models.Q(meeting__isnull=True,event__isnull=False)),name="public_feed_one_scope")]


class Meeting(models.Model):
    age_groups=models.JSONField(null=True,blank=True)
    athletes=models.JSONField(null=True,blank=True)
    title=models.CharField("赛事名称",max_length=160)
    details=models.JSONField(default=dict)
    course=models.JSONField(default=list)
    officials=models.JSONField(null=True, blank=True)
    live_round=models.PositiveBigIntegerField(null=True,blank=True)
    revision=models.PositiveIntegerField(default=0)
    def __str__(self): return self.title


class Event(models.Model):
    meeting=models.ForeignKey(Meeting,null=True,blank=True,on_delete=models.PROTECT)
    kind=models.CharField(max_length=3,blank=True)
    dd_overrides=models.JSONField(default=dict,blank=True,editable=False)
    dd_revision=models.PositiveIntegerField(default=0,editable=False)
    format_name=models.CharField(max_length=20,blank=True)
    title=models.CharField("赛事名称",max_length=160)
    venue=models.CharField("场地",max_length=160)
    season=models.CharField("赛季",max_length=32,blank=True)
    number=models.CharField("赛事编号",max_length=32,blank=True)
    organizer=models.CharField("主办单位",max_length=120,blank=True)
    coorganizer=models.CharField("承办单位",max_length=120,blank=True)
    city=models.CharField("比赛城市",max_length=100,blank=True)
    purpose=models.CharField("赛事用途",max_length=8,choices=[("正式","正式"),("训练","训练"),("测试","测试")],blank=True)
    archived=models.BooleanField("已归档",default=False,editable=False)
    last_export=models.DateTimeField("最近导出",null=True,editable=False)
    report_directory=models.CharField("成绩册导出目录",max_length=800,blank=True,editable=False)
    date=models.DateField("开始日期")
    end_date=models.DateField("结束日期",null=True,blank=True)

    @property
    def date_range(self):
        if self.end_date and self.end_date != self.date:
            return f"{self.date} 至 {self.end_date}"
        return str(self.date)
    def __str__(self): return self.title


class Round(models.Model):
    phase=models.CharField(max_length=8,choices=[("准备","准备"),("开始","开始"),("完赛","完赛")],default="准备",editable=False)
    event=models.ForeignKey(Event,on_delete=models.PROTECT)
    group=models.CharField("组别",max_length=100)
    name=models.CharField("轮次",max_length=80)
    discipline=models.CharField("项目",choices=[("AE","个人"),("AET","混团成员"),("AES","双人同步")],max_length=3)
    result_overrides=models.JSONField(default=dict,blank=True,editable=False)
    next_phase=models.CharField("晋级去向（本组同项目轮次名称）",max_length=80,blank=True)
    repechage=models.CharField("未晋级者进入",max_length=80,blank=True)
    repeat_qualified=models.BooleanField("已晋级者继续参加后续预赛",default=False)
    carry_score=models.BooleanField("计入前轮累计成绩",default=False)
    domestic_roster=models.BooleanField("执行国内混团／双人报名限制",default=False)
    dd_table=models.CharField("动作系数来源",max_length=16,choices=[("local","本场规程申报"),("fis20230623","FIS 2023-06-23")],default="local")
    eligibility_required=models.BooleanField("开赛前逐人核验报名资格",default=False)
    unique_codes=models.BooleanField("同一参赛者本轮各跳动作不得重复",default=False)
    start_time=models.DateTimeField("轮次开始",null=True,blank=True)
    end_time=models.DateTimeField("轮次结束",null=True,blank=True)
    measured_at=models.DateTimeField("天气观测时间",null=True,blank=True)
    wind_direction=models.CharField("风向",max_length=40,blank=True)
    wind_speed=models.DecimalField("风速（米／秒）",max_digits=5,decimal_places=1,null=True,blank=True)
    weather=models.CharField("天气",max_length=80,blank=True)
    air_temperature=models.DecimalField("气温 ℃",max_digits=4,decimal_places=1,null=True,blank=True)
    snow_temperature=models.DecimalField("雪温 ℃",max_digits=4,decimal_places=1,null=True,blank=True)
    jumps=models.PositiveSmallIntegerField("跳数",default=1)
    quota=models.PositiveSmallIntegerField("晋级名额（末轮填 0）")
    paused=models.BooleanField(default=False,editable=False)
    seats=models.PositiveSmallIntegerField("席数",default=5)
    precision=models.CharField("双人中间精度",choices=[("full","全精度"),("tenth","截一位")],blank=True,max_length=12)
    method=models.CharField("七席动作取舍",choices=[("half","四席和除二"),("middle","取中间两席")],blank=True,max_length=12)
    aggregation=models.CharField("多跳取分",max_length=8,choices=[("best","最高跳"),("sum","各跳合计")],default="best")
    tie_policy=models.CharField("晋级线并列",max_length=8,choices=[("hold","暂停编排并核对"),("all","并列全部晋级")],default="hold")
    all_advance=models.BooleanField("全部有效参赛单位进入下一轮",default=False)
    short_policy=models.CharField("不足额办法",max_length=12,choices=[("actual","按实际合格数晋级"),("decision","管理员登记现场决定")],default="actual")
    start_order=models.CharField("本轮晋级后出场顺序",max_length=12,choices=[("reverse","按来源名次逆序"),("rank","按来源名次顺序"),("original","沿用原出场序"),("draw","抽签")],default="reverse")
    basis=models.CharField("本场规则依据",max_length=240)
    def clean(self):
        if not self.jumps or self.seats not in ([5,7] if self.discipline=="AES" else [5]): raise ValidationError("跳数或席位无效")
        if self.discipline=="AES" and (not self.precision or self.seats==7 and not self.method): raise ValidationError("请完整填写同步评分规则")
    def __str__(self): return f"{self.event} · {self.group} · {self.name}"


class CurrentAttemptManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().exclude(status__in=["重跳作废","取消编排"])

class Attempt(models.Model):
    objects=CurrentAttemptManager()
    all_attempts=models.Manager()
    replaces=models.OneToOneField("self",null=True,editable=False,on_delete=models.PROTECT,related_name="rerun")

    round=models.ForeignKey(Round,on_delete=models.PROTECT)
    sequence=models.PositiveIntegerField("顺序")
    bib=models.CharField("号码布",max_length=20)
    name=models.CharField("选手／成员／组合",max_length=120)
    jump=models.PositiveSmallIntegerField("跳次",default=1)
    unit=models.CharField("代表单位",max_length=100,blank=True)
    team=models.CharField("混团队号",max_length=40,blank=True)
    member=models.PositiveSmallIntegerField("混团成员顺序",null=True,blank=True)
    dd_category=models.CharField("DD 栏别",max_length=1,choices=[("M","男子"),("F","女子")],blank=True)
    code=models.CharField("动作",max_length=32)
    dd=models.DecimalField("DD",max_digits=6,decimal_places=4,null=True,blank=True)
    ramp=models.CharField("台号",max_length=12)
    right_ramp=models.CharField("右侧台号",max_length=12,blank=True)
    registration=models.ForeignKey("Registration",null=True,blank=True,on_delete=models.PROTECT)
    dd_manual=models.BooleanField(default=False)
    legacy_media_event=models.PositiveBigIntegerField(null=True,blank=True)
    started_at=models.DateTimeField(null=True,blank=True)
    suspended_for_switch=models.BooleanField(default=False)
    start_snapshot=models.JSONField(default=dict,blank=True)
    override_score=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)
    formula_score=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)
    status=models.CharField(default="就绪",max_length=16,editable=False)
    outcome=models.CharField(default="",max_length=16,editable=False)
    revision=models.PositiveIntegerField(default=0,editable=False)
    score=models.DecimalField(max_digits=8,decimal_places=2,null=True,editable=False)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["round","sequence","jump"],condition=~models.Q(status__in=["重跳作废","取消编排"]),name="unique_current_start"),models.UniqueConstraint(fields=["status"],condition=models.Q(status="收分中"),name="one_live_start")]
    def clean(self):
        if self.round_id and not self.dd_manual and self.round.dd_table=="fis20230623" and not (self.pk and (self.started_at or self.start_snapshot or self.status not in ("就绪","收分中"))):
            from .difficulty import difficulty
            self.dd=difficulty(self.code,self.dd_category,self.round.event)
        if self.round_id and self.round.unique_codes and Attempt.objects.filter(round_id=self.round_id,bib=self.bib,code=self.code).exclude(pk=self.pk).exists():
            raise ValidationError("本轮规程禁止同一参赛者重复动作")
        if self.round_id and self.round.discipline=="AET" and (not self.team.strip() or self.member not in (1,2,3)): raise ValidationError("混团须填写队号及成员顺序 1–3")
        if self.dd is None or not 0<self.dd<100 or not self.round_id or not self.jump or not 1<=self.jump<=self.round.jumps: raise ValidationError("DD 或跳次无效")
    def __str__(self): return f"{self.bib}号 {self.name}"


class Scorecard(models.Model):
    attempt=models.ForeignKey(Attempt,on_delete=models.PROTECT)
    seat=models.PositiveSmallIntegerField()
    values=models.JSONField()
    operator=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["attempt","seat"],name="one_card_per_seat")]


class Record(models.Model):
    attempt=models.ForeignKey(Attempt,on_delete=models.PROTECT)
    operator=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    note=models.TextField()
    created=models.DateTimeField(auto_now_add=True)


class Bulletin(models.Model):
    round = models.ForeignKey(Round, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    content = models.JSONField()
    issuer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["round","version"], name="round_bulletin_version")]

class Advancement(models.Model):
    source=models.ForeignKey(Round,on_delete=models.PROTECT,related_name="promotions")
    target=models.ForeignKey(Round,on_delete=models.PROTECT,related_name="qualifications")
    units=models.JSONField(null=True,blank=True)
    bulletin=models.ForeignKey(Bulletin,on_delete=models.PROTECT)
    operator=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    basis=models.TextField()
    created=models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=["source","target"],name="unique_qualification_route")]

class Device(models.Model):
    event=models.ForeignKey(Event,on_delete=models.PROTECT)
    position=models.CharField(max_length=12)
    account=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    official=models.ForeignKey("Official",null=True,blank=True,on_delete=models.SET_NULL)
    short_digest=models.CharField(max_length=64,null=True,blank=True,unique=True)
    ticket=models.CharField(max_length=64,blank=True)
    entry_seed=models.CharField(max_length=64,blank=True,editable=False)
    code_digest=models.CharField(max_length=64,null=True,blank=True,unique=True,editable=False)
    paired=models.BooleanField(default=False)
    entry_origin=models.CharField(max_length=300,blank=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["event","position"], name="event_device_position")]

class Official(models.Model):
    event=models.ForeignKey(Event,on_delete=models.CASCADE)
    category=models.CharField("名单",choices=[("仲裁委员会","仲裁委员会"),("赛事官员","赛事官员"),("评分裁判","评分裁判")],max_length=20)
    position=models.CharField("职务／席位",max_length=50)
    name=models.CharField("姓名",max_length=80)
    unit=models.CharField("单位／国家",max_length=90)

class RoundOfficial(models.Model):
    role=models.CharField(max_length=50,blank=True)
    round=models.ForeignKey(Round,on_delete=models.CASCADE)
    official=models.ForeignKey(Official,on_delete=models.CASCADE)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["round","official"],name="unique_round_official")]

class VenueMeasure(models.Model):
    event=models.ForeignKey(Event,on_delete=models.CASCADE)
    section=models.CharField("区段／台号",max_length=50)
    length=models.DecimalField("距离（米）",max_digits=7,decimal_places=2,null=True,blank=True)
    height=models.DecimalField("高度（米）",max_digits=7,decimal_places=2,null=True,blank=True)
    slope=models.DecimalField("坡度（度）",max_digits=5,decimal_places=2,null=True,blank=True)

class PublishedFile(models.Model):
    bulletin = models.ForeignKey(Bulletin, on_delete=models.PROTECT)
    format = models.CharField(max_length=8)
    payload = models.BinaryField()
    sha256 = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["bulletin", "format"], name="bulletin_file_format")]

class StartList(models.Model):
    round = models.ForeignKey(Round, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    content = models.JSONField()
    issuer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["round","version"], name="round_startlist_version")]


class TeamRoster(models.Model):
    event = models.ForeignKey(Event,on_delete=models.PROTECT)
    discipline = models.CharField(max_length=3)
    group = models.CharField(max_length=100)
    members = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=0)
    locked = models.BooleanField(default=False)
    editor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event","discipline","group"],name="team_roster_group")]

class SeatReview(models.Model):
    attempt=models.ForeignKey(Attempt,on_delete=models.PROTECT)
    seat=models.PositiveSmallIntegerField()
    reason=models.CharField(max_length=300)
    opened_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+")
    resolution=models.CharField(max_length=300,blank=True)
    closed_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="+",null=True)

class EventDraft(models.Model):
    title=models.CharField(max_length=160,default="未命名比赛")
    fields=models.JSONField(default=dict)
    revision=models.PositiveIntegerField(default=1)
    updated=models.DateTimeField(auto_now=True)

class RuleEdition(models.Model):
    event=models.ForeignKey(Event,on_delete=models.PROTECT)
    version=models.PositiveIntegerField()
    rules=models.JSONField()
    reason=models.CharField(max_length=300)
    editor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.PROTECT)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["event","version"],name="unique_rule_edition")]

class ReportBook(models.Model):
    event=models.ForeignKey(Event,on_delete=models.PROTECT)
    version=models.PositiveIntegerField()
    manifest=models.JSONField()
    issuer=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created=models.DateTimeField(auto_now_add=True)
    sha256=models.CharField(max_length=64)
    payload=models.BinaryField()
    class Meta:
        constraints=[models.UniqueConstraint(fields=["event","version"],name="unique_book_version")]

class Declaration(models.Model):
    registration=models.ForeignKey("Registration",on_delete=models.CASCADE)
    round=models.ForeignKey(Round,on_delete=models.CASCADE)
    jump=models.PositiveIntegerField()
    code=models.CharField(max_length=32)
    ramp=models.CharField(max_length=12)
    right_ramp=models.CharField(max_length=12,blank=True)
    dd=models.DecimalField(max_digits=6,decimal_places=4)
    dd_category=models.CharField(max_length=1,blank=True)
    dd_manual=models.BooleanField(default=False)
    revision=models.PositiveIntegerField(default=1)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["registration","round","jump"],name="one_declared_jump")]


class Registration(models.Model):
    pool_key=models.CharField(max_length=32,blank=True,editable=False)
    event=models.ForeignKey(Event,on_delete=models.PROTECT)
    discipline=models.CharField(max_length=3)
    group=models.CharField(max_length=100)
    code=models.CharField("内部编号",max_length=50)
    name=models.CharField("姓名／组合",max_length=120)
    unit=models.CharField("代表单位",max_length=100)
    bib=models.CharField("号码布",max_length=20,blank=True)
    sex=models.CharField("性别",choices=[("男","男"),("女","女"),("混合","混合")],max_length=2,blank=True)
    status=models.CharField("资格核验",choices=[("待核验","待核验"),("已确认","已确认"),("退赛","退赛")],default="待核验",max_length=8)
    fis=models.CharField("FIS 编号",max_length=30,blank=True)
    birth_year=models.PositiveSmallIntegerField("出生年份",null=True,blank=True)
    seed=models.PositiveIntegerField("报名种子序",null=True,blank=True)
    qualification=models.PositiveIntegerField("外部资格名次",null=True,blank=True)
    source=models.CharField("资格来源与依据",max_length=200,blank=True)
    revision=models.PositiveIntegerField(default=1)
    removed=models.BooleanField(default=False,editable=False)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["event","discipline","group","code"],condition=models.Q(removed=False),name="active_registration_code"),models.UniqueConstraint(fields=["event","discipline","group","bib"],condition=models.Q(removed=False) & ~models.Q(bib=""),name="active_registration_bib")]
    def clean(self):
        if self.qualification is not None and (not self.qualification or not self.source.strip()):
            raise ValidationError("外部资格名次须为正整数，并填写资格来源")
        if self.seed==0: raise ValidationError("种子序从 1 开始")
        if self.birth_year is not None and not 1850<=self.birth_year<=self.event.date.year:
            raise ValidationError("请核对出生年份")


class DeclarationChange(models.Model):
    declaration=models.ForeignKey(Declaration,on_delete=models.CASCADE)
    operator=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    before=models.JSONField(default=dict)
    after=models.JSONField()
    created=models.DateTimeField(auto_now_add=True)

class TeamDeclarationAccess(models.Model):
    event=models.ForeignKey(Event,on_delete=models.CASCADE)
    discipline=models.CharField(max_length=3)
    group=models.CharField(max_length=100)
    team=models.CharField(max_length=100)
    token=models.UUIDField(unique=True)
    operator=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)

    class Meta:
        constraints=[models.UniqueConstraint(fields=["event","discipline","group","team"],name="one_team_declaration_access")]


class CertificateTemplate(models.Model):
    event=models.ForeignKey(Event,on_delete=models.CASCADE)
    name=models.CharField(max_length=100)
    layout=models.JSONField()
    background=models.BinaryField(default=bytes,blank=True)
    background_type=models.CharField(max_length=30,blank=True)
    revision=models.PositiveIntegerField(default=1)
    updated=models.DateTimeField(auto_now=True)


class OnlineEntry(models.Model):
    event = models.OneToOneField(Event, on_delete=models.CASCADE)
    code = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    enabled = models.BooleanField(default=False)
    generation = models.PositiveIntegerField(default=0)
    acknowledged = models.PositiveIntegerField(default=0)
    grants = models.JSONField(default=dict)
    proposals = models.JSONField(default=dict)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    synced_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=240, blank=True)


class OnlineEntryReceipt(models.Model):
    entry = models.ForeignKey(OnlineEntry, on_delete=models.CASCADE)
    operation = models.UUIDField(unique=True)
    error = models.CharField(max_length=240, blank=True)
    acknowledged = models.BooleanField(default=False)
