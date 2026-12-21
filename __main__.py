import runpy
import sys

if sys.argv[1:2] in (['setup'], ['doctor']):
    tool = sys.argv.pop(1)
    runpy.run_module('dieshi_trial.'+tool, run_name='__main__')
elif sys.argv[1:] in (['check'],['check','--full']):
    import sqlite3
    import unittest
    from dieshi_trial.version import RELEASE
    full = sys.argv[-1]=='--full'
    print('Dieshi', RELEASE, 'full discovery' if full else 'installation subset', '| Python', sys.version.split()[0],
          '| SQLite', sqlite3.sqlite_version, flush=True)
    from pathlib import Path
    root = Path(__file__).resolve().parent
    suite = unittest.defaultTestLoader.discover(str(root/'tests'), top_level_dir=str(root)) if full else unittest.defaultTestLoader.loadTestsFromNames(
        ['tests.test_setup', 'tests.test_gateway', 'tests.test_boundaries', 'tests.test_freeze', 'tests.test_port', 'tests.test_companion', 'tests.test_transition', 'tests.test_application', 'tests.test_rc21', 'tests.test_rc22', 'tests.test_rc23', 'tests.test_rc24', 'tests.test_rc25', 'tests.test_rc26', 'tests.test_rc27', 'tests.test_rc28', 'tests.test_rc29', 'tests.test_rc30', 'tests.test_rc31', 'tests.test_rc32', 'tests.test_rc33', 'tests.test_rc34', 'tests.test_rc35', 'tests.test_rc36', 'tests.test_rc37'])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
else:
    runpy.run_module('trial', run_name='__main__')
