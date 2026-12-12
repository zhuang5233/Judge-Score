from django.db import migrations
def create_groups(apps, schema_editor):
    groups=apps.get_model("auth","Group")
    for name in ["裁判长","播报员",*(f"J{i}" for i in range(1,8))]:
        groups.objects.get_or_create(name=name)
class Migration(migrations.Migration):
    dependencies=[("competition","0002_attempt_outcome"),("auth","0012_alter_user_first_name_max_length")]
    operations=[migrations.RunPython(create_groups,migrations.RunPython.noop)]
