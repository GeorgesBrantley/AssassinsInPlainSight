"""Ten-viewer stream checks without opening network sockets or a database."""
import io
import json
import random
import statistics
import threading
import time
import unittest
from unittest.mock import Mock, patch
import zlib

from server import CityServer, EVENT_INTERVAL, Handler, event_compressor


def match(map_id):
    # Exercise the real world and lobby logic without initializing HTTPServer.
    server = CityServer.__new__(CityServer)
    server.lock = threading.RLock()
    server.map_id, server.game_mode, server.world_revision = map_id, 'competitive', 0
    server.phase, server.match_rule, server.deadline = 'lobby', 'time-600', 0
    server.entrants, server.results = [], []
    server.players = {
        i: dict(id=f'p{i}', username=f'User{i}', outfit=i, ready=True, seen=time.monotonic(),
                powers=['smoke', 'disguise'])
        for i in range(10)
    }
    server.start_match(server.players[0])
    return server


class EventFrames(unittest.TestCase):
    def test_handler_delivers_plain_and_compressed_streams(self):
        server = match('betrahold')
        player = server.players[0]
        player['token'] = 'test'
        for encoding in ('identity', 'gzip'):
            response = io.BytesIO()
            handler = Mock(server=server, headers={'Accept-Encoding': encoding}, wfile=response)
            handler.session.return_value = ('test', 0, player['username'])
            # Invalidate the stream after the first write, just like reconnecting.
            with patch('server.time.sleep', side_effect=lambda _: player.update(stream=None)):
                Handler.events(handler)
            raw = response.getvalue()
            if encoding == 'gzip':
                handler.send_header.assert_any_call('Content-Encoding', 'gzip')
                raw = zlib.decompress(raw, 16 + zlib.MAX_WBITS)
            self.assertTrue(raw.startswith(b'data: ') and raw.endswith(b'\n\n'))
            self.assertEqual(json.loads(raw[6:])['self']['id'], player['id'])

    def test_ten_distinct_viewers_share_only_public_crowd_data(self):
        with patch('time.monotonic', return_value=1000):
            server = match('betrahold')
            for i, player in server.players.items():
                player['notice'] = f'private {i}'
                with server.lock:
                    event = server.event_frame(player)
                data = json.loads(event.removeprefix(b'data: '))
                self.assertEqual(data['self']['notice'], f'private {i}')
                self.assertEqual([p['id'] for p in data['lobby']['players'] if 'powers' in p], [player['id']])
                self.assertEqual(len(data['players']), 10)
                self.assertEqual(len(data['npcs']), 150)
                if i == 0:
                    shared = server.crowd_json
                self.assertIs(server.crowd_json, shared)
        with patch('time.monotonic', return_value=1000.1):
            server.event_frame(server.players[0])
            self.assertIsNot(server.crowd_json, shared)

    def test_gzip_is_optional_and_decodable_after_each_event(self):
        self.assertIsNone(event_compressor(''))
        self.assertIsNone(event_compressor('gzip;q=0, br'))
        encoder = event_compressor('br, gzip, deflate')
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        server = match('testa')
        for _ in range(3):
            event = server.event_frame(server.players[0])
            compressed = encoder.compress(event) + encoder.flush(zlib.Z_SYNC_FLUSH)
            self.assertLess(len(compressed), len(event))
            self.assertEqual(decoder.decompress(compressed), event)
            self.assertTrue(event.endswith(b'\n\n'))


def benchmark(map_id, ticks=300):
    random.seed(42)
    now = 1000.
    sizes, timings = [], []
    with patch('time.monotonic', new=lambda: now):
        server = match(map_id)
        streams = [event_compressor('gzip') for _ in server.players]
        for _ in range(ticks):
            now += EVENT_INTERVAL
            start = time.perf_counter()
            raw = compressed = 0
            for player, stream in zip(server.players.values(), streams):
                player.update(seen=now, updated=now, angle=now % 6, phase=now % 6, stride=1)
                with server.lock:
                    event = server.event_frame(player)
                raw += len(event)
                compressed += len(stream.compress(event)) + len(stream.flush(zlib.Z_SYNC_FLUSH))
            timings.append(1000*(time.perf_counter()-start))
            sizes.append((raw, compressed))
    before, after = (statistics.mean(series)/EVENT_INTERVAL/1e6 for series in zip(*sizes))
    print(f'{map_id} · {ticks} simulated ticks, 10 players, {len(server.combat.npcs)} citizens · '
          f'mean {statistics.mean(timings):.2f} ms, p95 {statistics.quantiles(timings,n=20)[18]:.2f} ms '
          f'per tick · {before:.2f} MB/s raw, {after:.2f} MB/s gzip')


if __name__ == '__main__':
    for city in ('testa', 'betrahold'):
        benchmark(city)
