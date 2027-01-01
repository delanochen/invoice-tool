"""Unit tests for merging same-day repair records of one device in the report list.

没有数据库依赖：只验证归并键、标签和时间提取的口径，供现场维修报告列表使用。
"""
import unittest

from invoice_tool.service_reports.field_repairs import (
    device_report_groups, device_report_label, report_record_time,
)


def record(rid, position='', number='', container='', model='', created_at='2026-12-31 10:23:45'):
    return {'id': rid, 'position_number': position, 'equipment_number': number,
            'container_number': container, 'equipment_model': model, 'created_at': created_at}


class DeviceReportGroupTest(unittest.TestCase):
    def test_same_position_without_number_is_one_device(self):
        rows = [record('a1', position='13A208-A-01'), record('a2', position='13A208-A-01'),
                record('b1', position='13A208-A-02')]
        groups = device_report_groups(rows)
        self.assertEqual([len(group['records']) for group in groups], [2, 1])
        self.assertEqual([device_report_label(group['records']) for group in groups],
                         ['13A208-A-01', '13A208-A-02'])

    def test_same_number_merges_even_when_position_differs(self):
        rows = [record('a1', position='13A208-A-01', number='SN-1'),
                record('a2', position='13A208-A-02', number='sn-1 ')]
        groups = device_report_groups(rows)
        self.assertEqual(len(groups), 1)
        self.assertEqual(device_report_label(groups[0]['records']), '13A208-A-01 / 13A208-A-02')

    def test_same_position_with_different_numbers_stays_apart(self):
        rows = [record('a1', position='13A208-A-01', number='SN-1'),
                record('a2', position='13A208-A-01', number='SN-2')]
        self.assertEqual(len(device_report_groups(rows)), 2)

    def test_numberless_records_split_by_container_and_model(self):
        rows = [record('a1', position='13A208-A-01', container='AB-1', model='LCI-400CR'),
                record('a2', position='13A208-A-01', container='AB-2', model='LCI-400CR')]
        self.assertEqual(len(device_report_groups(rows)), 2)

    def test_label_falls_back_to_number_then_id(self):
        self.assertEqual(device_report_label([record('a1', number='111')]), '111')
        self.assertEqual(device_report_label([record('abcdef123456')]), '位置号未填写 · abcdef12')

    def test_order_follows_first_record(self):
        rows = [record('a1', position='13A208-A-02'), record('a2', position='13A208-A-01'),
                record('a3', position='13A208-A-02')]
        groups = device_report_groups(rows)
        self.assertEqual([group['records'][0]['id'] for group in groups], ['a1', 'a2'])

    def test_record_time_is_hh_mm(self):
        self.assertEqual(report_record_time('2026-12-31 10:23:45'), '10:23')
        self.assertEqual(report_record_time('2026-12-31T10:23:45'), '10:23')
        self.assertEqual(report_record_time(''), '')


if __name__ == '__main__':
    unittest.main()
