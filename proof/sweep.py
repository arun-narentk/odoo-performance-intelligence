# Reads every non stored computed field of the models in the given addons, at 10, 50 and 100
# records. Models that cannot be created with default values are listed as skipped.
# All records are rolled back. Run from the Odoo source folder, on a test database:
#   OPIT_SWEEP_ADDONS="addon_one,addon_two"
import os

from odoo.tools.profiler import Profiler

OUT = os.path.abspath('opit/proof/sweep_samples')
os.makedirs(OUT, exist_ok=True)
addons = os.environ['OPIT_SWEEP_ADDONS'].split(',')


def one(model, given, depth=0):
    records = env[model]
    values = records.default_get(list(records._fields))
    values.update(given)
    for name, field in records._fields.items():
        if not field.required or values.get(name) or field.compute or field.related:
            continue
        if field.type in ('char', 'text', 'html'):
            values[name] = 'x %s' % name
        elif field.type == 'selection':
            values[name] = field.get_values(env)[0]
        elif field.type == 'date':
            values[name] = '2027-01-10'
        elif field.type == 'datetime':
            values[name] = '2027-01-10 10:00:00'
        elif field.type in ('integer', 'float', 'monetary'):
            values[name] = 1
        elif field.type == 'many2one' and depth < 4:
            found = env[field.comodel_name].search([], limit=1)
            values[name] = found.id or one(field.comodel_name, {}, depth + 1).id
    return records.create(values)


names = env['ir.model.data'].search(
    [('model', '=', 'ir.model'), ('module', 'in', addons)]).mapped('res_id')
models = [m.model for m in env['ir.model'].browse(names) if m.model in env]
done, skipped, fields_read = [], [], 0
for model in sorted(set(models)):
    records = env[model]
    if records._abstract or records._transient:
        continue
    computed = [n for n, f in records._fields.items()
                if f.compute and not f.store and f.type not in ('binary',)
                and f._modules and set(f._modules) & set(addons)]
    if not computed:
        continue
    try:
        for size in (10, 50, 100):
            env.cr.rollback()
            env.invalidate_all()
            ids = [one(model, {}).id for _ in range(size)]
            env.flush_all()
            env.invalidate_all()
            records = env[model].browse(ids)
            for attempt in (1, 2):
                env.invalidate_all()
                with Profiler(db=None, collectors=['sql'], description=model) as profiler:
                    for name in computed:
                        records.mapped(name)
                    env.flush_all()
            with open(os.path.join(OUT, '%s_%s_1.json' % (model.replace('.', '-'), size)), 'w') as f:
                f.write(profiler.json())
        done.append(model)
        fields_read += len(computed)
    except Exception as error:  # a model that needs special data is reported, not hidden
        skipped.append((model, type(error).__name__))
env.cr.rollback()
print('SWEEP done=%d fields=%d skipped=%d' % (len(done), fields_read, len(skipped)))
for item in skipped:
    print('SWEEP skipped', *item)
