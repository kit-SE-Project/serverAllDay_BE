"""Regressions for the nftables 1.1.3 JSON returned by the real pve01 node."""
from dataclasses import replace
from pathlib import Path
import unittest

from node_helper.config import Config
from node_helper.errors import HelperError
from node_helper.rules import inspect_rules, simulated_listing


class DnsRulesTests(unittest.TestCase):
    def setUp(self):
        config = Config.load(Path(__file__).resolve().parents[1] / 'config/dev.json')
        self.config = replace(config, nameservers=('168.126.63.1',))

    def observed_listing(self, config=None):
        config = config or self.config
        listing = simulated_listing(config)
        for item in listing['nftables']:
            if item.get('rule', {}).get('comment') == 'allday:approved-dns':
                # Captured from pve01: nftables v1.1.3 collapses a singleton DNS set.
                item['rule']['expr'] = [
                    {'match': {'op': '==', 'left': {'meta': {'key': 'iifname'}}, 'right': 'vmbr1'}},
                    {'match': {'op': '==', 'left': {'meta': {'key': 'oifname'}}, 'right': 'vmbr0'}},
                    {'match': {'op': '==', 'left': {'payload': {'protocol': 'ip', 'field': 'daddr'}}, 'right': '168.126.63.1'}},
                    {'match': {'op': '==', 'left': {'meta': {'key': 'l4proto'}}, 'right': {'set': ['tcp', 'udp']}}},
                    {'match': {'op': '==', 'left': {'payload': {'protocol': 'th', 'field': 'dport'}}, 'right': 53}},
                    {'accept': None},
                ]
        return listing

    def dns_rule(self, listing):
        return next(item['rule'] for item in listing['nftables']
                    if item.get('rule', {}).get('comment') == 'allday:approved-dns')

    def assert_drift(self, config, listing):
        with self.assertRaises(HelperError) as raised:
            inspect_rules(config, listing)
        self.assertEqual('RULES_DRIFT', raised.exception.code)

    def test_reported_nft113_single_dns_output_passes_closed_rule_check(self):
        observed = inspect_rules(self.config, self.observed_listing())
        self.assertIsNone(observed['target'])
        self.assertFalse(observed['leaseValid'])

    def test_different_dns_address_is_still_rejected(self):
        listing = self.observed_listing()
        self.dns_rule(listing)['expr'][2]['match']['right'] = '8.8.8.8'
        self.assert_drift(self.config, listing)

    def test_multi_dns_rules_keep_all_configured_resolvers(self):
        config = replace(self.config, nameservers=('168.126.63.1', '1.1.1.1'))
        listing = simulated_listing(config)
        self.assertEqual({'set': ['168.126.63.1', '1.1.1.1']},
                         self.dns_rule(listing)['expr'][2]['match']['right'])
        inspect_rules(config, listing)
        self.assert_drift(config, self.observed_listing(config))

    def test_dns_port_protocol_and_verdict_are_still_enforced(self):
        changes = [
            (4, {'match': {'op': '==', 'left': {'payload': {'protocol': 'th', 'field': 'dport'}}, 'right': 5353}}),
            (3, {'match': {'op': '==', 'left': {'meta': {'key': 'l4proto'}}, 'right': 'udp'}}),
            (5, {'drop': None}),
        ]
        for index, expression in changes:
            with self.subTest(index=index):
                listing = self.observed_listing()
                self.dns_rule(listing)['expr'][index] = expression
                self.assert_drift(self.config, listing)

    def test_inactive_and_expired_source_drops_cannot_be_removed(self):
        for comment in ('allday:inactive-source', 'allday:expired-source'):
            with self.subTest(comment=comment):
                listing = self.observed_listing()
                listing['nftables'] = [item for item in listing['nftables']
                                       if item.get('rule', {}).get('comment') != comment]
                self.assert_drift(self.config, listing)
