from django.db import migrations

def populate(apps,editor):
    Attempt=apps.get_model("competition","Attempt")
    Entry=apps.get_model("competition","Registration")
    seen=set()
    for a in Attempt.objects.select_related("round").order_by("pk").iterator():
        key=(a.round.event_id,a.round.discipline,a.round.group,a.bib)
        if key in seen: continue
        seen.add(key)
        Entry.objects.create(event_id=key[0],discipline=key[1],group=key[2],bib=key[3],
                             code=f"本场-{a.pk}",name=a.name,unit=a.unit,status="待核验")

class Migration(migrations.Migration):
    dependencies=[("competition","0023_registration_eligibility")]
    operations=[migrations.RunPython(populate,reverse_code=migrations.RunPython.noop),
                migrations.RunSQL("CREATE TRIGGER check_archive BEFORE INSERT OR UPDATE OR DELETE ON competition_registration FOR EACH ROW EXECUTE FUNCTION check_archive_official()","DROP TRIGGER check_archive ON competition_registration")]
