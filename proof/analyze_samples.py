"""Throwaway evidence check for proof/samples. Not part of the OPIT tool."""
import collections, glob, hashlib, json, os, re, statistics, sys

sys.path.insert(0, os.path.abspath('../..'))
from odoo.tools.speedscope import Speedscope  # Odoo's own reader, as a format check

KEYS = {'name', 'session', 'create_date', 'init_stack_trace', 'duration', 'collectors'}
ENTRY = {'query', 'full_query', 'time', 'start', 'stack', 'exec_context'}


def shape(query):
    query = re.sub(r"'(?:[^']|'')*'|%s|(?<![\w.])\d+(?![\w.])", '?', query)
    query = re.sub(r'\(\?(?:, ?\?)*\)', '(?+)', ' '.join(query.split()))
    query = re.sub(r'\(\?\+\)(?:, \(\?\+\))+', '(?+)', query)
    return re.sub(r'VALUES \?(?:, \?)*', 'VALUES (?+)', query)  # Odoo passes one %s per row


def site(stack):
    for frame in reversed(stack):
        if frame[0] == '<string>':
            return '%s:%s' % (frame[2], frame[1])
    return 'none'


def stats(values):
    return {'median': round(statistics.median(values), 2), 'mean': round(statistics.mean(values), 2),
            'min': round(min(values), 2), 'max': round(max(values), 2),
            'stdev': round(statistics.stdev(values), 2)}


runs, problems, sessions = collections.defaultdict(dict), [], collections.Counter()
paths = sorted(glob.glob('samples/*.json'))
for path in paths:
    name, size, attempt = os.path.basename(path)[:-5].rsplit('_', 2)
    data = json.load(open(path))
    sql = data['collectors']['sql']
    sessions[data['session']] += 1
    if set(data) != KEYS or any(set(q) != ENTRY for q in sql) or not sql:
        problems.append((path, 'keys or empty'))
    if data['name'] != name:
        problems.append((path, 'name mismatch'))
    if any(q['time'] >= 10 or q['time'] < 0 for q in sql):
        problems.append((path, 'bad query time'))
    if any(a['start'] > b['start'] for a, b in zip(sql, sql[1:])):
        problems.append((path, 'start order'))
    if sum(q['time'] for q in sql) > data['duration']:
        problems.append((path, 'sql time above duration'))
    speed = Speedscope(init_stack_trace=data['init_stack_trace'])
    speed.add('sql', json.loads(json.dumps(sql)))
    speed.add_output(['sql'], display_name='sql')
    if not speed.make()['profiles'][0]['events']:
        problems.append((path, 'speedscope gave no events'))
    runs[(name, int(size))][int(attempt)] = data

summary = {}
for (name, size), group in sorted(runs.items()):
    sql_ms, total_ms, counts, shapes = [], [], [], []
    for attempt in sorted(group):
        data = group[attempt]
        sql = data['collectors']['sql']
        counts.append(len(sql))
        total_ms.append(data['duration'] * 1000)
        sql_ms.append(sum(q['time'] for q in sql) * 1000)
        shapes.append(collections.Counter((site(q['stack']), shape(q['query'])) for q in sql))
    first = group[1]['collectors']['sql']
    groups = []
    for (where, text), count in shapes[0].most_common():
        members = [q for q in first if (site(q['stack']), shape(q['query'])) == (where, text)]
        groups.append({
            'site': where, 'id': hashlib.sha256(text.encode()).hexdigest()[:8], 'count': count,
            'distinct_values': len({q['full_query'] for q in members}),
            'sql_ms_run1': round(sum(q['time'] for q in members) * 1000, 2), 'shape': text[:110]})
    summary['%s_%s' % (name, size)] = {
        'runs': len(group), 'query_counts': counts, 'same_groups_in_all_runs': all(s == shapes[0] for s in shapes),
        'total_ms': stats(total_ms), 'sql_ms': stats(sql_ms),
        'non_sql_ms': stats([t - s for t, s in zip(total_ms, sql_ms)]),
        'total_ms_by_run': [round(t, 1) for t in total_ms], 'groups': groups}

json.dump(summary, open('summary.json', 'w'), indent=1, sort_keys=True)
print('files', len(paths), '| workloads', len(summary), '| distinct session values', len(sessions), '| problems', problems)
for key, item in summary.items():
    print('\n##', key, 'counts', item['query_counts'], 'same groups', item['same_groups_in_all_runs'])
    for label in ('total_ms', 'sql_ms', 'non_sql_ms'):
        print('  ', label, ' '.join('%s=%s' % kv for kv in item[label].items()))
    print('   by run', item['total_ms_by_run'])
    for g in item['groups']:
        print('   x%s distinct=%s %sms %s %s | %s' % (g['count'], g['distinct_values'], g['sql_ms_run1'], g['site'], g['id'], g['shape'][:60]))
