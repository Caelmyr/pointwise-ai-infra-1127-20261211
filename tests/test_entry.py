import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from replayloom.server import make_server
from support import DeskCase


ROOT = Path(__file__).resolve().parents[1]


class TestEntry(DeskCase):
    def setUp(self):
        self.use_disk()

    def start_http(self):
        server = make_server(self.store, '127.0.0.1', 0)
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 1)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}'

    @staticmethod
    def post(root, command, packet):
        body = json.dumps(packet).encode()
        request = Request(f'{root}/v1/{command}', data=body, headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=2) as response:
            return json.load(response)

    def test_http_reopens_cli_receipt_and_remains_idempotent(self):
        self.sealed()
        args = {'cycle': 'training', 'ordinal': '1', 'request': 'from-cli', 'trainer': 'local'}
        run = subprocess.run([sys.executable, '-m', 'replayloom', '--db', str(self.path),
                              'claim', '--json', json.dumps(args)], text=True, capture_output=True,
                             timeout=4, check=True, env=os.environ | {'PYTHONPATH': str(ROOT / 'src')})
        root = self.start_http()
        with urlopen(root + '/healthz', timeout=2) as response:
            self.assertEqual(json.load(response), {'status': 'ok'})
        receipt = json.loads(run.stdout)
        result = self.post(root, 'pickup', {k: receipt[k] for k in ('cycle', 'request', 'trainer', 'receipt')})
        self.assertEqual(result['state'], 'ready')
        self.assertEqual([clip['key'] for clip in result['clips']], ['A', 'C'])
        self.assertEqual(result['seal'], receipt['seal'])

        with self.assertRaises(HTTPError) as bad_type:
            urlopen(Request(root + '/v1/open', data=b'{}'), timeout=2)
        self.assertEqual(bad_type.exception.code, 415)
        bad_type.exception.close()
        with self.assertRaises(HTTPError) as no_route:
            self.post(root, 'not-a-command', {})
        self.assertEqual(no_route.exception.code, 404)
        no_route.exception.close()

        packet = {'cycle': 'training', 'ordinal': '1', 'request': 'entry', 'trainer': 'rig'}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.post(root, 'claim', packet), range(4)))
        self.assertEqual(sum(result['created'] for result in results), 1)
        self.assertEqual(len({result['receipt'] for result in results}), 1)
        self.assertEqual([row['request'] for row in self.invoke('trace', cycle='training', ordinal=1)['records']],
                         ['entry', 'from-cli'])
