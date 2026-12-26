# Run: odoo-bin shell -c odoo.conf --no-http < opit/proof/record.py
import os
from odoo.tools.profiler import Profiler

OUT = os.path.join(os.getcwd(), 'opit/proof/samples')


def make_partners(env, size):
    countries = env['res.country'].search([], limit=size)
    return env['res.partner'].create([
        {'name': 'opit %s' % i, 'country_id': countries[i % len(countries)].id}
        for i in range(size)
    ]).ids


def search_in_loop(env, ids):
    for partner_id in ids:
        env['res.partner'].search_count([('parent_id', '=', partner_id)])


def browse_one_by_one(env, ids):
    for partner_id in ids:
        env['res.partner'].browse(partner_id).name


def batch_read(env, ids):
    env['res.partner'].browse(ids).mapped('country_id.name')


def batch_create(env, ids):
    env['res.partner'].create([{'name': 'new %s' % i} for i in range(len(ids))])


def run(operation, size, attempt):
    env.cr.rollback()
    env.invalidate_all()
    ids = make_partners(env, size)
    env.flush_all()
    with env.cr.savepoint() as savepoint:  # warm-up
        operation(env, ids)
        env.flush_all()
        savepoint.rollback()
    env.invalidate_all()
    with Profiler(db=None, collectors=['sql'], description=operation.__name__) as profiler:
        operation(env, ids)
        env.flush_all()
    name = '%s_%s_%s.json' % (operation.__name__, size, attempt)
    with open(os.path.join(OUT, name), 'w') as handle:
        handle.write(profiler.json())


for operation in (search_in_loop, browse_one_by_one, batch_read, batch_create):
    for size in (10, 100):
        for attempt in range(1, 6):
            run(operation, size, attempt)
env.cr.rollback()
print('DONE')
