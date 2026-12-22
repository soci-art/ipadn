#!/usr/bin/env python3
"""Trigger the fork's Build iPadn workflow, cancel + retry if it stays queued
for more than 60 seconds, and report the IPA artifact when it succeeds."""
import json, os, time, urllib.request, urllib.error

TOKEN = os.environ['DSH_SECRET_GITHUB_TOKEN_V2']
REPO = 'soci-art/ipadn'
WF = 'ios-build.yml'
QUEUE_LIMIT = 60  # seconds

def api(method, path, body=None):
    url = 'https://api.github.com' + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header('Authorization', 'Bearer ' + TOKEN)
    req.add_header('Accept', 'application/vnd.github+json')
    if data:
        req.add_header('Content-Type', 'application/json')
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code >= 500 and attempt < 4:
                time.sleep(3); continue
            print('HTTP', e.code, path, e.read()[:200], flush=True)
            raise
        except Exception as e:
            if attempt < 4:
                time.sleep(3); continue
            raise

def latest_run_id():
    d = api('GET', f'/repos/{REPO}/actions/runs?per_page=5&event=workflow_dispatch')
    for r in d.get('workflow_runs', []):
        if r['name'] == 'Build iPadn' and r.get('event') == 'workflow_dispatch':
            return r['id']
    return None

def dispatch():
    api('POST', f'/repos/{REPO}/actions/workflows/{WF}/dispatches', {
        'ref': 'main',
        'inputs': {
            'run_tests': 'false',
            'publish_release': 'false',
            'run_ui_tests': 'false',
            'ui_test_scope': 'full',
        }
    })

attempt = 0
while attempt < 40:
    attempt += 1
    print(f'=== dispatch #{attempt} {time.strftime("%H:%M:%S")}', flush=True)
    dispatch()
    time.sleep(4)
    rid = latest_run_id()
    if not rid:
        print('  no run id; retry', flush=True); continue
    print('  run', rid, flush=True)
    queued_since = time.time()
    started = False
    t_last = 0
    while True:
        try:
            r = api('GET', f'/repos/{REPO}/actions/runs/{rid}')
        except Exception as e:
            print('  poll err', e, flush=True); time.sleep(5); continue
        st, cc = r.get('status'), r.get('conclusion')
        now = time.time()
        if st == 'completed':
            print(f'  {time.strftime("%H:%M:%S")} completed conclusion={cc}', flush=True)
            if cc == 'success':
                arts = api('GET', f'/repos/{REPO}/actions/runs/{rid}/artifacts')
                for a in arts.get('artifacts', []):
                    print('ARTIFACT', a['id'], a['name'], a['size_in_bytes'], a['archive_download_url'], flush=True)
                print('RUN_OK', rid, flush=True)
                raise SystemExit(0)
            break  # retry with a new dispatch
        if st == 'in_progress' and not started:
            started = True
            print(f'  {time.strftime("%H:%M:%S")} IN PROGRESS (runner acquired after {int(now-queued_since)}s)', flush=True)
        if not started and now - queued_since > QUEUE_LIMIT:
            print(f'  {time.strftime("%H:%M:%S")} queued > {QUEUE_LIMIT}s -> cancel and retry', flush=True)
            try:
                api('POST', f'/repos/{REPO}/actions/runs/{rid}/cancel')
            except Exception as e:
                print('  cancel err', e, flush=True)
            time.sleep(3)
            break
        if now - t_last > 30:
            print(f'  {time.strftime("%H:%M:%S")} status={st}', flush=True)
            t_last = now
        time.sleep(5)

print('NO_SUCCESS', flush=True)
