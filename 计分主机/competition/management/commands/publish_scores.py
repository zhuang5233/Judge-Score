import logging
import time
from django.core.management.base import BaseCommand
from django.db import connection
from competition.cloud_publish import sync_once


class Command(BaseCommand):
    help="Synchronize only published results to the public mirror."

    def handle(self,*args,**options):
        # A session lock prevents accidentally running two senders for this host DB.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(186861212)")
            if not cursor.fetchone()[0]:return
        while True:
            try:sync_once()
            except Exception:logging.getLogger(__name__).exception("Public publisher failed; retained local data for retry")
            time.sleep(2)
