from django.db import migrations

# Resolve each competition record to its owning event before permitting a write.
def install(schema_apps, editor):
    editor.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    lookups = {
        "round":"item.event_id", "official":"item.event_id", "venuemeasure":"item.event_id",
        "teamroster":"item.event_id", "device":"item.event_id",
        "attempt":"(SELECT event_id FROM competition_round WHERE id=item.round_id)",
        "startlist":"(SELECT event_id FROM competition_round WHERE id=item.round_id)",
        "bulletin":"(SELECT event_id FROM competition_round WHERE id=item.round_id)",
        "advancement":"(SELECT event_id FROM competition_round WHERE id=item.source_id)",
    }
    for table in ("record","scorecard","seatreview"):
        lookups[table]="(SELECT r.event_id FROM competition_attempt a JOIN competition_round r ON r.id=a.round_id WHERE a.id=item.attempt_id)"
    for table, expression in lookups.items():
        editor.execute(f"""
            CREATE FUNCTION check_archive_{table}() RETURNS trigger AS $$
            DECLARE item record; closed boolean;
            BEGIN
              IF TG_OP='DELETE' THEN item:=OLD; ELSE item:=NEW; END IF;
              SELECT archived INTO closed FROM competition_event WHERE id={expression} FOR SHARE;
              IF closed THEN RAISE EXCEPTION 'archived_event_readonly' USING ERRCODE='23514'; END IF;
              IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
            END; $$ LANGUAGE plpgsql;
            CREATE TRIGGER check_archive BEFORE INSERT OR UPDATE OR DELETE ON competition_{table}
            FOR EACH ROW EXECUTE FUNCTION check_archive_{table}();
        """)

def remove(schema_apps,editor):
    for table in ("round","official","venuemeasure","teamroster","device","attempt","startlist","bulletin","advancement","record","scorecard","seatreview"):
        editor.execute(f"DROP TRIGGER check_archive ON competition_{table}; DROP FUNCTION check_archive_{table}()")

class Migration(migrations.Migration):
    dependencies=[("competition","0018_event_library")]
    operations=[migrations.RunPython(install,remove)]
