# Records computed count fields of your own addons, at 10, 50 and 100 records.
# Each model must be creatable with only a name. All test records are rolled back.
# Run from the Odoo source folder, on a test database, with the cases in an environment variable:
#   OPIT_BENCH_CASES="name=model.name:field_name,other=model.two:field_two"
import os

from odoo.tools.profiler import Profiler

OUT = os.path.abspath('opit/proof/bench_samples')
CASES = {
    name: tuple(target.split(':'))
    for name, target in (
        case.split('=') for case in os.environ['OPIT_BENCH_CASES'].split(',')
    )
}

for operation, (model, field) in CASES.items():
    for size in (10, 50, 100):
        for attempt in (1, 2, 3):
            env.cr.rollback()
            env.invalidate_all()
            records = env[model].create([{'name': 'bench %s' % i} for i in range(size)])
            env.flush_all()
            env.invalidate_all()
            records.mapped(field)  # warm-up
            env.invalidate_all()
            with Profiler(db=None, collectors=['sql'], description=operation) as profiler:
                records.mapped(field)
                env.flush_all()
            with open(os.path.join(OUT, '%s_%s_%s.json' % (operation, size, attempt)), 'w') as f:
                f.write(profiler.json())
env.cr.rollback()
print('DONE')
