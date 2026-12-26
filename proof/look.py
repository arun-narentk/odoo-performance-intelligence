import collections, glob, json, os, re

def app_frame(stack):
    skip = ('/odoo/orm/', '/odoo/tools/', '/odoo/sql_db.py', '/odoo/service/')
    for frame in reversed(stack):
        if not any(part in frame[0] for part in skip):
            return (os.path.basename(frame[0]), frame[1], frame[2], frame[3].strip())

def shape(query):
    query = re.sub(r"'(?:[^']|'')*'|\b\d+\b|%s", '?', query)
    return ' '.join(query.split())

totals = collections.defaultdict(list)
for path in sorted(glob.glob('samples/*.json')):
    totals[os.path.basename(path).rsplit('_', 1)[0]].append(len(json.load(open(path))['collectors']['sql']))
for key, counts in sorted(totals.items()):
    print('TOTAL', key, counts)

for name in ('search_in_loop', 'browse_one_by_one', 'batch_read', 'batch_create'):
    for size in (10, 100):
        data = json.load(open('samples/%s_%s_1.json' % (name, size)))
        sql = data['collectors']['sql']
        groups = collections.Counter((app_frame(q['stack']), shape(q['query'])[:70]) for q in sql)
        print('==', name, size, 'bytes-queries:', sum(q['query'].startswith(("b'", 'b"')) for q in sql))
        for (frame, text), count in groups.most_common(3):
            print('  ', count, frame, '|', text)
print(sorted(data), '| entry keys', sorted(sql[0]), '| first frame', sql[0]['stack'][0][:3])
