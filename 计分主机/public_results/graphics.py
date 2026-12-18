"""Cloud playout. Only the director can change the cue, never the score."""
import asyncio
import hmac
import json
import secrets

from asgiref.sync import async_to_sync, sync_to_async
from django.db import transaction
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import Feed
from .views import authorized, reply, subscribers


def link(feed, role):
    token = hmac.digest(feed.graphics_key.encode(), role.encode(), 'sha256').hex()
    return f'/live/graphics/{feed.code}/{role}/{token}/'


async def signal(code):
    for event in subscribers.get(code, ()):
        event.set()


@require_POST
@transaction.atomic
def manage(request, code):
    if not authorized(request):
        return reply({}, 401)
    feed = get_object_or_404(Feed, code=code)
    try:
        op = json.loads(request.body)['op']
    except (ValueError, KeyError, TypeError):
        return reply({}, 400)
    if op not in ('start', 'stop', 'rotate', 'status'):
        return reply({}, 400)
    if op in ('stop', 'rotate') or (op == 'start' and not feed.graphics_key):
        feed.graphics_key = '' if op == 'stop' else secrets.token_hex(32)
        feed.cue = None
        feed.save(update_fields=['graphics_key', 'cue'])
        transaction.on_commit(lambda: async_to_sync(signal)(code))
    result = dict(enabled=bool(feed.graphics_key))
    if feed.graphics_key:
        result.update(director=link(feed, 'director'), output=link(feed, 'output'))
    return reply(result)


def access(code, role, token):
    feed = get_object_or_404(Feed, code=code)
    if (not feed.graphics_key or role not in ('director','output')
            or not token.isascii() or not hmac.compare_digest(link(feed,role).split('/')[-2], token)):
        raise Http404
    return feed


@require_GET
@never_cache
def page(request, code, role, token):
    feed = access(code, role, token)
    response = render(request, 'public_results/graphics.html', {
        'director': role == 'director', 'output': link(feed, 'output')})
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Frame-Options'] = 'DENY'
    return response


@require_POST
@transaction.atomic
def take(request, code, role, token):
    if role != 'director':
        return reply({},403)
    feed = access(code, role, token)
    if request.content_type != 'application/json' or len(request.body)>4096:
        return reply({},400)
    try:
        cue = json.loads(request.body)['cue']
        if cue is not None:
            if (not isinstance(cue,dict) or set(cue) != {'stage','row','t','page','msg','title','auto'}
                    or type(cue['t']) is not int or not 0 <= cue['t'] < 12
                    or type(cue['page']) is not int or not 0 <= cue['page'] <= 10000
                    or type(cue['auto']) is not bool
                    or cue['stage'] not in [r['id'] for r in feed.payload['rounds']]
                    or any(not isinstance(cue[k],str) or len(cue[k]) > limit
                           for k,limit in [('row',128),('msg',36),('title',12)])):
                return reply({},400)
    except (KeyError, TypeError, ValueError):
        return reply({},400)
    feed.cue = cue
    feed.save(update_fields=['cue'])
    transaction.on_commit(lambda: async_to_sync(signal)(code))
    return reply({'ok':True})


def unit_settings(feed):
    if feed.graphics_units is None:
        return dict(version=0,mode="smart",aliases={})
    return feed.graphics_units


def unit_names(payload):
    names=set()
    for stage in payload["rounds"]:
        for field in ("starts","upcoming","rows","standings","qualified","overall"):
            for row in stage.get(field,[]):
                names.add(row["unit"])
        if stage["current"]:
            names.add(stage["current"]["unit"])
    return sorted(name for name in names if name and name!="—")


@require_POST
@transaction.atomic
def save_units(request, code, role, token):
    if role != "director":
        return reply({},403)
    feed=access(code,role,token)
    if request.content_type!="application/json":
        return reply({},400)
    try:
        body=json.loads(request.body)
        mode,aliases,version=body["mode"],body["aliases"],body["version"]
    except (ValueError,KeyError,TypeError):
        return reply({"error":"设置内容不完整"},400)
    if mode not in ("smart","full","short") or not isinstance(aliases,dict) or type(version) is not int:
        return reply({"error":"请核对显示方式及简称"},400)
    if version!=unit_settings(feed)["version"]:
        return reply({"error":"另一导播已更新设置，请关闭后重新打开"},409)
    if aliases.keys()-set(unit_names(feed.payload)):
        return reply({"error":"单位名单已更新，请关闭后重新打开"},400)
    if any(not isinstance(v,str) or not v.strip() or len(v)>1000 or not v.replace('　',' ').isprintable() for v in aliases.values()):
        return reply({"error":"请核对转播简称"},400)
    feed.graphics_units=dict(version=version+1,mode=mode,aliases={k:v.strip() for k,v in aliases.items()})
    feed.save(update_fields=["graphics_units"])
    transaction.on_commit(lambda: async_to_sync(signal)(code))
    return reply({"units":feed.graphics_units})


def display_outcomes(rounds):
    # Enrich only this playout packet. Ranking and the stored feed stay numeric.
    def identity(stage, row):
        return (stage['event'], stage['group'], stage['discipline'],
                row['bib'], row['name'], row['unit'])

    previous = {}
    for stage in rounds:
        key = 'team' if stage['discipline'] == 'AET' else 'bib'
        codes = {}
        for jump in stage['rows']:
            if jump['outcome'] in ('DNS', 'DNF', 'DSQ', '退赛') and jump['score'] in ('', None):
                codes.setdefault(jump[key], []).append(jump['outcome'])
        for row in stage['standings']:
            if row['score'] in ('', None) and row['bib'] in codes:
                row['outcome'] = ' / '.join(dict.fromkeys(codes[row['bib']]))
            previous.setdefault(identity(stage, row), set()).add(row.get('outcome'))

    for stage in rounds:
        if not stage.get('overall'):
            continue
        current = {identity(stage, row): row for row in stage['standings']}
        for row in stage['overall']:
            if row['score'] not in ('', None):
                continue
            entrant = identity(stage, row)
            if entrant in current:
                outcome = current[entrant].get('outcome')
            else:
                # Use earlier rounds only if the eliminated entrant has an unambiguous status.
                matches = previous.get(entrant, set())
                outcome = next(iter(matches)) if len(matches) == 1 else None
            if outcome:
                row['outcome'] = outcome


def packet(code, role, token):
    feed = access(code, role, token)
    payload = feed.payload
    display_outcomes(payload['rounds'])
    stale = (timezone.now()-feed.received_at).total_seconds()>20 or not payload['publishing']
    if role == 'output':
        stage = None
        if feed.cue:
            stage = (payload['live_round'] if feed.cue['auto'] else None) or feed.cue['stage']
        payload = dict(payload, rounds=[r for r in payload['rounds'] if r['id']==stage])
    return dict(cue=feed.cue, revision=feed.revision, payload=payload, stale=stale,
                units=unit_settings(feed))


@require_GET
@never_cache
def state(request, code, role, token):
    return JsonResponse(packet(code,role,token))


@require_GET
def events(request, code, role, token):
    access(code, role, token)

    async def stream():
        viewers = subscribers[code]
        changed = asyncio.Event()
        viewers.add(changed)
        last = None
        previous_stage = None
        try:
            yield 'retry: 500\n\n'
            while True:
                changed.clear()
                try:
                    value = await sync_to_async(packet)(code,role,token)
                except Http404:
                    yield 'event: revoked\ndata: 1\n\n'
                    return
                stamp = value['revision'], value['cue'], value['stale'], value['units']['version']
                if stamp != last:
                    stage = [r['id'] for r in value['payload']['rounds']]
                    if last and last[0]==stamp[0] and stage==previous_stage:
                        del value['payload']
                    if last and last[3]==stamp[3]:
                        del value['units']
                    previous_stage = stage
                    yield 'data: '+json.dumps(value,ensure_ascii=False,separators=(',',':'))+'\n\n'
                    last = stamp
                else:
                    yield 'event: heartbeat\ndata: 1\n\n'
                try:
                    await asyncio.wait_for(changed.wait(),timeout=5)
                except TimeoutError:
                    pass
        finally:
            viewers.discard(changed)
            if not viewers:
                subscribers.pop(code,None)

    response = StreamingHttpResponse(stream(),content_type='text/event-stream')
    response['Cache-Control']='no-store'
    response['X-Accel-Buffering']='no'
    return response
