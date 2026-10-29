import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('measure_tool', Path(__file__).with_name('measure-allday-template100.py'))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class MeasureTests(unittest.TestCase):
    def report(self, attr='Vri---tz-k', active='', **extra):
        row = dict(vg_name='pve', lv_name='base-100-disk-0', lv_attr=attr, lv_active=active)
        row.update(extra)
        return json.dumps({'report': [{'lv': [row]}], 'log': []})

    def test_actual_report_inactive_empty_value(self):
        self.assertEqual((False, True), tool.parse_lv_report(self.report()))

    def test_active_and_numeric_reports(self):
        for marker in ['active', '1']:
            self.assertEqual((True, True), tool.parse_lv_report(self.report('Vri-a-tz-k', marker)))
        for marker in ['', 'inactive', '0']:
            self.assertEqual((False, True), tool.parse_lv_report(self.report(active=marker)))

    def test_inconsistent_unknown_or_missing_activation_is_rejected(self):
        for attr, marker in [('Vri-a-tz-k', ''), ('Vri---tz-k', 'active'), ('Vri---tz-k', 'unknown'),
                             ('Vri---tz-k', '-1'), ('Vri---tz-k', None)]:
            with self.assertRaises(AssertionError):
                tool.parse_lv_report(self.report(attr, marker))

    def test_wrong_lv_and_writable_or_unhealthy_are_rejected(self):
        for value in [self.report(vg_name='other'), self.report(lv_name='base-101-disk-0'),
                      self.report('Vwi---tz-k'), self.report('Vri-s-tz-k', 'active'), self.report('Vri---tzFk')]:
            with self.assertRaises(AssertionError):
                tool.parse_lv_report(value)

    def test_empty_and_duplicate_reports_are_rejected(self):
        with self.assertRaises(AssertionError):
            tool.parse_lv_report('{"report": [{"lv": []}]}')
        data = json.loads(self.report())
        data['report'][0]['lv'] *= 2
        with self.assertRaises(AssertionError):
            tool.parse_lv_report(json.dumps(data))

    def test_activation_ignores_skip_for_this_lv_only(self):
        with patch.object(tool, 'command') as call:
            tool.activate_base(True)
            call.assert_called_once_with('lvchange', '-ay', '--ignoreactivationskip', tool.DEVICE)
        with patch.object(tool, 'command') as call:
            tool.activate_base(False)
            call.assert_called_once_with('lvchange', '-ay', tool.DEVICE)

    def setUp(self):
        self.cfg = {'template': '1', 'scsi0': 'local-lvm:base-100-disk-0,iothread=1,size=32G',
            'ide2': 'local-lvm:vm-100-cloudinit,media=cdrom', 'net0': 'virtio=00:11:22:33:44:55,bridge=vmbr1',
            'ciuser': 'student', 'onboot': '0'}

    def test_reported_template_config_passes(self):
        tool.validate_config(self.cfg, 'status: stopped')

    def test_running_template_is_rejected(self):
        with self.assertRaises(AssertionError):
            tool.validate_config(self.cfg, 'status: running')

    def test_unconverted_or_wrong_disk_is_rejected(self):
        for change in [{'template': '0'}, {'scsi0': 'local-lvm:vm-100-disk-0'}, {'scsi0': 'local-lvm:base-101-disk-0'}]:
            with self.assertRaises(AssertionError):
                tool.validate_config(dict(self.cfg, **change), 'status: stopped')

    def test_locked_or_extra_disk_is_rejected(self):
        for change in [{'lock': 'snapshot'}, {'scsi1': 'local-lvm:vm-100-disk-1'}]:
            with self.assertRaises(AssertionError):
                tool.validate_config(dict(self.cfg, **change), 'status: stopped')

    def test_inherited_auth_and_pci_are_rejected(self):
        for change in [{'sshkeys': 'public'}, {'cipassword': 'placeholder'}, {'cicustom': 'user=local:snippets/x'}, {'hostpci0': 'mapping=example'}]:
            with self.assertRaises(AssertionError):
                tool.validate_config(dict(self.cfg, **change), 'status: stopped')

    def test_wrong_student_or_bridge_is_rejected(self):
        for change in [{'ciuser': 'capstone'}, {'net0': 'bridge=vmbr0'}, {'onboot': '1'}]:
            with self.assertRaises(AssertionError):
                tool.validate_config(dict(self.cfg, **change), 'status: stopped')


if __name__ == '__main__':
    unittest.main()
