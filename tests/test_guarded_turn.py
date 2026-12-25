"""Offline checks for request, dispatch and response boundaries."""
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from dieshi_trial.guarded_turn import complete, endpoint, turn


def call(name='mcp__dieshi__recall', **args):
    tool = dict(id='c1', type='function', function=dict(name=name, arguments=json.dumps(args)))
    return dict(finish_reason='tool_calls', message=dict(role='assistant', tool_calls=[tool]))


class GuardedTurn(TestCase):
    def setUp(self):
        self.check = Mock(return_value=[])
        self.dispatch = Mock(return_value='synthetic')
        self.send = Mock()

    def run_turn(self):
        return turn('test', {'prompt':'编号？'}, self.check, self.dispatch, self.send)

    def test_no_request_on_preflight_error(self):
        self.check.side_effect = RuntimeError
        self.assertRaises(RuntimeError, self.run_turn)
        self.send.assert_not_called()

    def test_no_dispatch_or_resend_after_drift(self):
        for checks, count in [([[], RuntimeError], 0), ([[], [], RuntimeError], 1)]:
            self.send.reset_mock()
            self.dispatch.reset_mock()
            self.send.return_value = call(query='风铃')
            self.check.side_effect = checks
            self.assertRaises(RuntimeError, self.run_turn)
            self.assertEqual(self.dispatch.call_count, count)
            self.assertEqual(self.send.call_count, 1)

    def test_no_answers_after_drift(self):
        self.send.return_value = dict(finish_reason='stop', message=dict(role='assistant', content='答'))
        self.check.side_effect = [[], RuntimeError]
        self.assertRaises(RuntimeError, self.run_turn)

    def test_no_unknown_or_compound_dispatch(self):
        mixed = call(query='风铃')
        mixed['message']['tool_calls'].append(call('memory')['message']['tool_calls'][0])
        for bad in [mixed, call('memory'), call('mcp__other__recall'), call('mcp__dieshi__propose'),
                    call('tool_call'), call(query='风铃', write=True), call(query=['风铃']),
                    call('mcp__dieshi__status', query='风铃')]:
            self.send.return_value = bad
            self.assertRaises(ValueError, self.run_turn)
        self.dispatch.assert_not_called()

    def test_tool_loop_has_a_budget(self):
        self.send.return_value = call('mcp__dieshi__status')
        self.assertRaises(ValueError, self.run_turn)
        self.assertEqual(self.send.call_count, 4)
        self.assertEqual(self.dispatch.call_count, 3)

    def test_endpoint_restrictions(self):
        for prefix in ['http://localhost', 'http://127.0.0.1.evil', 'https://user:pass@example.org',
                       'file:///tmp', 'https://example.org?', 'https://example.org/#x']:
            self.assertRaises(ValueError, endpoint, prefix+'/v1/chat/completions')
        with patch('http.client.HTTPConnection') as http:
            self.assertRaises(ValueError, complete, 'http://127.0.0.1/v1/chat/completions', 'key', {})
            http.assert_not_called()

    def test_no_redirect_or_retry(self):
        with patch('http.client.HTTPSConnection') as https:
            conn = https.return_value
            conn.getresponse.return_value.status = 307
            self.assertRaises(ValueError, complete, 'https://example.org/v1/chat/completions', 'key', {})
            conn.request.assert_called_once()
            conn.close.assert_called_once()
