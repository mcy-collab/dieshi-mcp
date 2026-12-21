import runpy
import sys

if sys.argv[1:2] == ['setup']:
    del sys.argv[1]
    runpy.run_module('dieshi_trial.setup', run_name='__main__')
elif sys.argv[1:] == ['check']:
    import sqlite3
    import unittest
    print('Dieshi RC19 public | synthetic offline checks | Python', sys.version.split()[0],
          '| SQLite', sqlite3.sqlite_version, flush=True)
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ['tests.test_setup', 'tests.test_gateway', 'tests.test_boundaries', 'tests.test_freeze', 'tests.test_port', 'tests.test_companion'])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() and not result.skipped else 1)
else:
    runpy.run_module('trial', run_name='__main__')
