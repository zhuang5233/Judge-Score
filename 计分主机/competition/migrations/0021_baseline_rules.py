from django.db import migrations

def seed(apps,editor):
    Event=apps.get_model("competition","Event")
    Round=apps.get_model("competition","Round")
    Edition=apps.get_model("competition","RuleEdition")
    keys=("discipline","group","name","jumps","aggregation","quota","next_phase","tie_policy","basis","seats","precision","method","dd_table","unique_codes","domestic_roster")
    for pk in Event.objects.values_list("pk",flat=True):
        rows=list(Round.objects.filter(event_id=pk).order_by("pk").values(*keys))
        if rows: Edition.objects.create(event_id=pk,version=1,rules=rows,reason="升级时登记的规则基线")


class Migration(migrations.Migration):
    dependencies=[("competition","0020_rule_edition")]
    operations=[migrations.RunPython(seed,reverse_code=migrations.RunPython.noop),migrations.RunSQL("CREATE TRIGGER check_archive BEFORE INSERT OR UPDATE OR DELETE ON competition_ruleedition FOR EACH ROW EXECUTE FUNCTION check_archive_official()", "DROP TRIGGER check_archive ON competition_ruleedition")]
