import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('pool_setup',Path(__file__).with_name('configure-allday-node57-pool.py'))
tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)


class PoolSetupTests(unittest.TestCase):
    def test_acl_is_scoped_to_single_pool_and_both_principals(self):
        commands=tool.planned_acl_commands()
        self.assertEqual(2,len(commands))
        for command in commands:
            self.assertEqual(['pveum','acl','modify','/pool/allday-node57'],command[:4])
            self.assertNotIn('Administrator',command);self.assertNotIn('/',command)
        self.assertIn('allday@pve',commands[0]);self.assertIn('allday@pve!manager',commands[1])

    def test_existing_foreign_or_nonempty_pool_is_not_adopted(self):
        for pool in [{'comment':'foreign','members':[]},{'comment':tool.COMMENT,'members':[{'vmid':100}]},
                     {'comment':tool.COMMENT}]:
            with self.subTest(pool=pool),self.assertRaises(RuntimeError):tool.validate_existing_pool(pool)

    def test_expected_empty_pool_is_idempotent(self):
        tool.validate_existing_pool({'comment':tool.COMMENT,'members':[]})


if __name__=='__main__':unittest.main()
