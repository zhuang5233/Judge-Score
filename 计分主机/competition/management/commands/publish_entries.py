import logging
import ssl
import threading
import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from competition.cloud_publish import NoRedirect
from competition.models import CloudConnection, OnlineEntry
from competition.online_entries import sync_once


def listen(wake):
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    while True:
        delay = 2
        try:
            close_old_connections()
            config = CloudConnection.objects.filter(pk=1).first()
            if config and config.endpoint and config.token and OnlineEntry.objects.filter(enabled=True).exists():
                request = Request(config.endpoint + "/live/api/entry/events/", headers={
                    "Authorization": "Bearer " + config.token, "Accept": "text/event-stream"})
                with opener.open(request, timeout=12) as response:
                    if response.headers.get_content_type() == "text/event-stream":
                        for line in response:
                            if line.strip() == b"data: pending":
                                wake.set()
                            if line.startswith(b":") and (not OnlineEntry.objects.filter(enabled=True).exists()
                                    or not CloudConnection.objects.filter(pk=1, endpoint=config.endpoint,
                                                                          token=config.token).exists()):
                                break
        except HTTPError as exc:
            delay = 30 if exc.code == 404 else 5
            exc.close()
        except (OSError, HTTPException, DatabaseError):
            logging.warning("Entry stream disconnected; periodic synchronization remains active")
        time.sleep(delay)


class Command(BaseCommand):
    help = "Exchange public registrations and declarations with the venue."

    def handle(self, *args, **options):
        wake = threading.Event()
        threading.Thread(target=listen, args=(wake,), daemon=True).start()
        while True:
            wake.clear()
            close_old_connections()
            try:
                sync_once()
            except DatabaseError:
                logging.exception("Entry synchronization failed; queued submissions remain available")
            wake.wait(2)
