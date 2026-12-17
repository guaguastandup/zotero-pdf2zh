import concurrent.futures
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from utils.hymt_queue import Scheduler, slot
from utils import hymt_runtime as rt


class AdmissionTests(unittest.TestCase):
    def queue(self, count):
        q = Scheduler(count)
        self.addCleanup(q.close)
        return q

    def test_global_cap_three_documents_and_cancel_waiter(self):
        q = self.queue(4)
        cancel = threading.Event()
        jobs = [q.register(4, 1000, False, cancel.is_set if i == 1 else lambda: False)
                ["ZOTERO_HY_TICKET"] for i in range(3)]
        # Hold each group until all four permits are actually in use.
        batch = threading.Barrier(4, timeout=4)
        def send(key):
            try:
                with q.admit(key):
                    batch.wait()
                return True
            except InterruptedError:
                return False
        q.restrict(0)
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            runs = [pool.submit(send, key) for _ in range(4) for key in jobs]
            cancel.set()
            q.restrict(4)
            self.assertEqual([f.result(5) for f in runs], [True, False, True]*4)
        self.assertEqual(q.status()["peak"], 4)
        self.assertEqual(q.active, 0)
        self.assertEqual(q.status()["queued"], 0)

    def test_eof_on_worker_crash_releases_permit(self):
        q = self.queue(1)
        env = q.register(1, 20, False, lambda: False)
        with socket.create_connection(q.server_address, timeout=2) as client:
            client.sendall(env["ZOTERO_HY_TICKET"].encode()+b"\n")
            self.assertEqual(client.recv(1), b"+")
        with patch.dict(os.environ, env):
            with slot(100):
                self.assertEqual(q.active, 1)
            q.remove(env["ZOTERO_HY_TICKET"])
            with self.assertRaises(InterruptedError), slot(1):
                self.fail()

    def wait_queued(self, q, count):
        end = time.monotonic() + 2
        while q.status()["queued"] != count and time.monotonic() < end:
            time.sleep(.005)
        self.assertEqual(q.status()["queued"], count)

    def test_model_loss_wakes_socket_waiters_and_rejects_new_work(self):
        for low_memory in (True, False):
            with self.subTest(low_memory=low_memory), tempfile.TemporaryDirectory() as root:
                runtime = rt.LocalRuntime(root)
                q = runtime.scheduler = self.queue(2)
                token = q.register(2, 10, False, lambda: False)["ZOTERO_HY_TICKET"]
                marker = runtime.users[token] = Path(root) / "pressure"
                proc, event = Mock(), Mock()
                proc.poll.return_value = None if low_memory else 1
                event.wait.side_effect = [False] * 5 + [True]
                event.is_set.return_value = False
                with q.admit(token), socket.create_connection(q.server_address, timeout=2) as client:
                    q.restrict(0)
                    client.sendall(token.encode() + b"\n")
                    self.wait_queued(q, 1)
                    with patch.object(rt, "_available_mib", return_value=900), patch.object(rt, "_stop"):
                        runtime._monitor(proc, event, q)
                    self.assertEqual(client.recv(1), b"")
                    self.assertEqual(marker.exists(), low_memory)
                    self.assertEqual(marker.with_name("stopped").exists(), not low_memory)
                    self.assertEqual(q.status()["queued"], 0)
                    with self.assertRaises(InterruptedError), q.admit(token):
                        self.fail()
                self.assertEqual(q.active, 0)

    def test_manual_and_auto_caps_do_not_block_other_documents(self):
        q = self.queue(5)
        fast = q.register(5, 1000, False, lambda: False)["ZOTERO_HY_TICKET"]
        for automatic, cap in [(False, 1), (True, 2)]:
            key = q.register(5 if automatic else 1, 1000, automatic, lambda: False)["ZOTERO_HY_TICKET"]
            def probe(token):
                with q.admit(token):
                    return q.active
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                from contextlib import ExitStack
                with ExitStack() as busy:
                    for _ in range(cap):
                        busy.enter_context(q.admit(key))
                    blocked = pool.submit(probe, key)
                    self.wait_queued(q, 1)
                    self.assertEqual(pool.submit(probe, fast).result(2), cap + 1)
                    self.assertFalse(blocked.done())
                blocked.result(2)
            q.remove(key)

    def test_qps_per_document_with_a_faster_peer(self):
        q = self.queue(4)
        slow = q.register(4, 4, False, lambda: False)["ZOTERO_HY_TICKET"]
        fast = q.register(4, 100, False, lambda: False)["ZOTERO_HY_TICKET"]
        start = time.monotonic()
        with q.admit(slow), q.admit(fast), q.admit(slow):
            self.assertGreaterEqual(time.monotonic() - start, .25)

    def test_auto_uses_completed_work_and_respects_pressure(self):
        q = self.queue(4)
        q.register(4, 10, True, lambda: False)
        for size, expected in [(100,3), (100,4), (20,3)]:
            q.started = time.monotonic()-10
            q.active = q.budget()
            for _ in range(4):
                q.complete(size)
            self.assertEqual(q.budget(), expected)
        q.restrict(1)
        self.assertEqual(q.budget(),1)
        q.restrict(4)
        self.assertEqual(q.budget(),3)

    def test_official_only_and_verified_proxy(self):
        with patch.dict(os.environ, ZOTERO_HY_OFFICIAL_ONLY="0"), patch.object(rt.platform, "system", return_value="Windows"), patch.object(rt.platform,"machine",return_value="AMD64"):
            pkg = rt.runner_asset(vulkan=True)
            self.assertEqual(pkg.urls[1], "https://gh-proxy.com/"+pkg.urls[0])
            os.environ["ZOTERO_HY_OFFICIAL_ONLY"]="1"
            self.assertEqual(rt.runner_asset(vulkan=True).urls,(pkg.urls[0],))

    def test_windows_commit_can_be_tighter_than_ram(self):
        with patch.dict(sys.modules, psutil=None), patch.object(rt.os,"name","nt"), \
                patch.object(rt,"_windows_memory_mib", return_value=5200) as read:
            self.assertEqual(rt._capacity(rt._available_mib()),2)
            read.return_value=2048
            with self.assertRaises(rt.HyError):
                rt._capacity(rt._available_mib())

    def test_upgrade_without_psutil(self):
        with patch.dict(sys.modules, psutil=None), patch.object(rt.os,"name","posix"), \
                patch.object(rt.platform, "system", return_value="Darwin"), \
                patch.object(rt.subprocess, "check_output") as stats:
            stats.return_value = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
                                  "Pages free: 131072.\nPages inactive: 196608.\n")
            self.assertEqual(rt._available_mib(),5120)
            stats.return_value = "no reading"
            with self.assertRaises(rt.HyError):
                rt._available_mib()

    def test_auto_can_grow_past_four_and_recovers_after_a_pause(self):
        q = self.queue(10)
        q.register(10, 10, True, lambda: False)
        for workers in range(2, 10):
            q.started = time.monotonic() - 10
            q.active = workers
            for _ in range(max(4, workers)):
                q.complete(100)
            self.assertEqual(q.budget(), workers + 1)
        q.restrict(0)
        self.assertEqual(q.budget(), 0)
        q.restrict(10)
        self.assertEqual(q.budget(), 10)
