import logging
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from competition.online_entries import sync_once


class Command(BaseCommand):
    help = "Exchange public registrations and declarations with the venue."

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            try:
                sync_once()
            except DatabaseError:
                logging.exception("Entry synchronization failed; queued submissions remain available")
            time.sleep(2)
