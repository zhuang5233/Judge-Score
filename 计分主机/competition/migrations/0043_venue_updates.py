from django.db import migrations


class Migration(migrations.Migration):
    dependencies=[("competition","0042_public_results")]

    operations=[migrations.RunSQL(
        """
        CREATE FUNCTION yiwei_notify_venue_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_notify('yiwei_venue_update', '');
            RETURN NULL;
        END;
        $$;
        CREATE TRIGGER yiwei_record_update AFTER INSERT OR DELETE ON competition_record
            FOR EACH STATEMENT EXECUTE FUNCTION yiwei_notify_venue_update();
        CREATE TRIGGER yiwei_live_round_update AFTER UPDATE OF live_round ON competition_meeting
            FOR EACH STATEMENT EXECUTE FUNCTION yiwei_notify_venue_update();
        CREATE TRIGGER yiwei_device_update AFTER UPDATE OF account_id, paired OR DELETE ON competition_device
            FOR EACH STATEMENT EXECUTE FUNCTION yiwei_notify_venue_update();
        """,
        """
        DROP TRIGGER yiwei_device_update ON competition_device;
        DROP TRIGGER yiwei_live_round_update ON competition_meeting;
        DROP TRIGGER yiwei_record_update ON competition_record;
        DROP FUNCTION yiwei_notify_venue_update();
        """,
    )]
