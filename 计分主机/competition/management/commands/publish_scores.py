import logging
import time
from django.core.management.base import BaseCommand
from django.db import connection
from competition.cloud_publish import UPDATE_CHANNEL,sync_once

logger=logging.getLogger(__name__)


class Command(BaseCommand):
    help="Synchronize only published results to the public mirror."

    def handle(self,*args,**options):
        while True:
            try:
                # Keep notifications and the sender lock on the same dedicated session.
                with connection.Database.connect(**connection.get_connection_params(),autocommit=True) as listener:
                    if not listener.execute("SELECT pg_try_advisory_lock(186861212)").fetchone()[0]:
                        return
                    listener.execute(f"LISTEN {UPDATE_CHANNEL}")
                    listener.execute("LISTEN yiwei_venue_update")
                    while True:
                        try:
                            sync_once()
                        except Exception:
                            logger.exception("Public publisher failed; retained local data for retry")
                            connection.close_if_unusable_or_obsolete()
                        # The timeout handles retries, heartbeats and changes outside publication.
                        for _ in listener.notifies(timeout=2,stop_after=1):
                            pass
            except connection.Database.OperationalError:
                logger.exception("Public publisher lost its database listener; reconnecting")
                time.sleep(2)
