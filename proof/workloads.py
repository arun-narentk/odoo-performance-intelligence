# Controlled cases for the detector. Needs only the base module. All changes are rolled back.
# Run from the Odoo source folder:
#   echo "p='opit/proof/workloads.py'; exec(compile(open(p).read(), p, 'exec'))" |
#   odoo-bin shell -c odoo.conf --no-http --log-level=warn
import json
import os
import statistics
import time

from odoo.tools.profiler import Profiler

OUT = os.path.abspath('opit/proof/workload_samples')


def make(env, size):
    countries = env['res.country'].search([], limit=3)
    return env['res.partner'].create([
        {'name': 'wl %s' % i, 'country_id': countries[i % 3].id} for i in range(size)
    ]).ids


# inefficient: one read per record
def read_one_by_one(env, ids):
    for partner_id in ids:
        env['res.partner'].browse(partner_id).name


# inefficient: one search per record
def search_per_record(env, ids):
    for partner_id in ids:
        env['res.partner'].search([('parent_id', '=', partner_id)])


# inefficient: one update per record
def write_per_record(env, ids):
    for partner in env['res.partner'].browse(ids):
        partner.ref = 'r%s' % partner.id
        env.flush_all()


# good: a normal loop, Odoo prefetches
def read_prefetched(env, ids):
    for partner in env['res.partner'].browse(ids):
        partner.name
        partner.country_id.name


# repeated, but the same question every time
def same_question(env, ids):
    for _ in ids:
        env['res.partner'].search_count([('active', '=', True)])


# per record lookups whose values repeat (only 3 countries)
def lookup_shared_value(env, ids):
    for partner in env['res.partner'].browse(ids):
        env['res.partner'].search_count([('country_id', '=', partner.country_id.id)])


# several different, heavier queries, not per record
def report_totals(env, ids):
    partners = env['res.partner']
    partners._read_group([], ['country_id'], ['__count'])
    partners._read_group([], ['create_date:day'], ['__count'])
    partners.search_count([('name', 'ilike', 'wl')])


# grows with data as it should: inserts go in batches of 100
def create_batched(env, ids):
    env['res.partner'].create([{'name': 'new %s' % i} for i in range(len(ids))])


def prepare(operation, size):
    env.cr.rollback()
    env.invalidate_all()
    ids = make(env, size)
    env.flush_all()
    with env.cr.savepoint() as savepoint:  # warm-up
        operation(env, ids)
        env.flush_all()
        savepoint.rollback()
    env.invalidate_all()
    return ids


def timed(operation, ids, profile):
    env.invalidate_all()
    with env.cr.savepoint() as savepoint:
        if profile:
            with Profiler(db=None, collectors=['sql']) as profiler:
                operation(env, ids)
                env.flush_all()
            elapsed = profiler.duration
        else:
            start = time.perf_counter()
            operation(env, ids)
            env.flush_all()
            elapsed = time.perf_counter() - start
        savepoint.rollback()
    return elapsed


overhead = {}
CASES = [read_one_by_one, search_per_record, write_per_record, read_prefetched,
         same_question, lookup_shared_value, report_totals, create_batched]
for operation in CASES:
    for size in ((100, 300, 500) if operation is create_batched else (10, 50, 100)):
        for attempt in (1, 2, 3):
            ids = prepare(operation, size)
            with Profiler(db=None, collectors=['sql'], description=operation.__name__) as profiler:
                operation(env, ids)
                env.flush_all()
            with open(os.path.join(OUT, '%s_%s_%s.json' % (operation.__name__, size, attempt)), 'w') as f:
                f.write(profiler.json())
        ids = prepare(operation, size)
        plain, profiled = [], []
        for _ in range(9):
            plain.append(timed(operation, ids, False))
            profiled.append(timed(operation, ids, True))
        overhead['%s_%s' % (operation.__name__, size)] = [
            round(statistics.median(plain) * 1000, 2), round(statistics.median(profiled) * 1000, 2)]
env.cr.rollback()
with open(os.path.abspath('opit/docs/evidence/recording-overhead.json'), 'w') as f:
    json.dump(overhead, f, indent=1, sort_keys=True)
print('DONE')
