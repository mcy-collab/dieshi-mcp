import runpy
import sys

if sys.argv[1:] == ['house-smoke']:
    from evaluation.house_smoke import main
    sys.exit(main())
elif sys.argv[1:2] == ['personal']:
    sys.argv.pop(1)
    from dieshi_host.book import main
    sys.exit(main())
elif sys.argv[1:2] == ['personal-readonly']:
    sys.argv.pop(1)
    from dieshi_host.reader import main
    sys.exit(main())
elif sys.argv[1:2] == ['demo']:
    sys.argv.pop(1)
    from dieshi_host.desk import main
    sys.exit(main())
elif sys.argv[1:2] == ['hermes-readonly']:
    from dieshi_trial.guarded_cli import launch
    sys.exit(launch(sys.argv[2:]))
elif sys.argv[1:2] in (['setup'], ['doctor'], ['readonly']):
    tool = sys.argv.pop(1)
    runpy.run_module('dieshi_trial.'+tool, run_name='__main__')
elif (sys.argv[1:] in (['check'],['check','--full']) or
      sys.argv[1:3] == ['check','--hermes'] or sys.argv[1:4] == ['check','--full','--hermes']):
    import sqlite3
    import unittest
    from dieshi_trial.version import RELEASE
    full = sys.argv[2:3] == ['--full']
    integration = sys.argv[2 + int(full):3 + int(full)] == ['--hermes']
    label = 'full discovery' if full else ('host only' if integration else 'installation subset')
    print('Dieshi', RELEASE, label, '| Hermes', 'required' if integration else 'not tested', '| Python', sys.version.split()[0],
          '| SQLite', sqlite3.sqlite_version, flush=True)
    from pathlib import Path
    root = Path(__file__).resolve().parent
    if integration and not full:
        suite = unittest.TestSuite()
    else:
        suite = unittest.defaultTestLoader.discover(str(root/'tests'), top_level_dir=str(root)) if full else unittest.defaultTestLoader.loadTestsFromNames(
            ['tests.test_setup', 'tests.test_gateway', 'tests.test_boundaries', 'tests.test_freeze', 'tests.test_port', 'tests.test_companion', 'tests.test_transition', 'tests.test_application', 'tests.test_rc21', 'tests.test_rc22', 'tests.test_rc23', 'tests.test_rc24', 'tests.test_rc25', 'tests.test_rc26', 'tests.test_rc27', 'tests.test_rc28', 'tests.test_rc29', 'tests.test_rc30', 'tests.test_rc31', 'tests.test_rc32', 'tests.test_rc33', 'tests.test_rc34', 'tests.test_rc35', 'tests.test_rc36', 'tests.test_rc37', 'tests.test_boundaries_host', 'tests.test_guard_drift', 'tests.test_guarded_turn'])
    if integration:
        from tests.host_suite import hermes_suite
        suite.addTests(hermes_suite(sys.argv[3 + int(full):]))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
else:
    runpy.run_module('trial', run_name='__main__')
