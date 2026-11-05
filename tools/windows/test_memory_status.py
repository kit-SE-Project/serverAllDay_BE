import unittest
from memory_status import memory_issues


class MemoryWarningTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {'ok': True, 'commitAvailableBytes': 3 * 1024**3,
                         'physicalAvailableBytes': 1024**3,
                         'frontend': {'privateBytes': 50 * 1024**2}}

    def test_normal_static_frontend_does_not_warn(self):
        self.assertEqual([], memory_issues(self.snapshot))

    def test_commit_pressure_warns_before_process_creation_fails(self):
        self.snapshot['commitAvailableBytes'] = 500 * 1024**2
        self.assertEqual(['HOST_MEMORY_PRESSURE'], [i['code'] for i in memory_issues(self.snapshot)])

    def test_runaway_frontend_warns_independently_of_remaining_ram(self):
        self.snapshot['frontend']['privateBytes'] = 2 * 1024**3
        self.assertEqual(['FRONTEND_MEMORY_HIGH'], [i['code'] for i in memory_issues(self.snapshot)])
