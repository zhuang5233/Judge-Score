import asyncio
import logging
from contextlib import contextmanager

import psycopg
from django.db import connections


logger=logging.getLogger(__name__)
_subscribers={}


async def listen(viewers):
    params=connections["default"].get_connection_params()
    params.pop("cursor_factory",None)
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(**params,autocommit=True) as listener:
                await listener.execute("LISTEN yiwei_venue_update")
                for signal in viewers:
                    signal.set()
                async for _ in listener.notifies():
                    for signal in viewers:
                        signal.set()
        except psycopg.OperationalError:
            logger.warning("Venue event listener disconnected; reconnecting")
            await asyncio.sleep(1)


@contextmanager
def subscribe():
    loop=asyncio.get_running_loop()
    if loop not in _subscribers:
        viewers=set()
        _subscribers[loop]=(viewers,loop.create_task(listen(viewers)))
    viewers,task=_subscribers[loop]
    signal=asyncio.Event()
    viewers.add(signal)
    try:
        yield signal
    finally:
        viewers.remove(signal)
        if not viewers:
            _subscribers.pop(loop)
            task.cancel()
