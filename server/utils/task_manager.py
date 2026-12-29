import collections
import copy
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime


class TaskCancelledError(Exception):
    """Raised when a worker observes that its task has been cancelled."""


class TaskQueueCancelledError(TaskCancelledError):
    """Raised when a queued task is cancelled before acquiring an execution slot."""


class TaskManager:
    def __init__(self, max_concurrent=1):
        # 停止回调旁路注册表: 任务信息要保持可 JSON 序列化, 运行时句柄放这里。
        self._stoppers = {}
        self._thread_local = threading.local()
        self.active_tasks = {}
        self.lock = threading.RLock()
        self.progress_history = []
        # 串行/限流队列: 默认单并发执行，彻底避免 Windows 多任务共享控制台进度串台及并发 429 突发。
        self._queue_cond = threading.Condition(self.lock)
        self._max_concurrent = max(1, int(max_concurrent or 1))
        self._running_ids = set()
        self._finalizing = set()
        self._waiting_queue = collections.deque()
        self._log_hook = None

    def set_log_hook(self, hook):
        """注册可选的单任务阶段日志回调 hook(task_id, text)。"""
        self._log_hook = hook if callable(hook) else None

    def configure_concurrency(self, max_concurrent):
        with self._queue_cond:
            self._max_concurrent = max(1, int(max_concurrent or 1))
            self._queue_cond.notify_all()

    @property
    def max_concurrent(self):
        with self.lock:
            return self._max_concurrent

    def _emit_stage_log(self, task_id, message):
        hook = self._log_hook
        if hook and task_id and message:
            try:
                hook(task_id, f"[状态] {message}")
            except Exception:
                pass

    def _refresh_waiting_positions_locked(self):
        stopping = any(self.is_cancelled(tid) for tid in self._running_ids)
        for idx, waiting_id in enumerate(self._waiting_queue, start=1):
            task = self.active_tasks.get(waiting_id)
            if task and not task.get("finished"):
                task["status"] = "排队中"
                task["queuePosition"] = idx
                task["message"] = (
                    "正在结束已取消的任务，释放后将自动开始。"
                    if stopping and idx == 1 else f"排队等待中（队列第 {idx} 位）..."
                )

    @contextmanager
    def execution_slot(self, task_id):
        """FIFO 执行槽位：并发超限时自动进入排队状态，支持排队期间秒级取消。"""
        with self._queue_cond:
            if self.is_cancelled(task_id):
                raise TaskQueueCancelledError("用户已取消此任务。")
            self._waiting_queue.append(task_id)
            if len(self._running_ids) >= self._max_concurrent or self._waiting_queue[0] != task_id:
                self._refresh_waiting_positions_locked()
                pos = list(self._waiting_queue).index(task_id) + 1
                self._emit_stage_log(task_id, f"进入执行队列（队列第 {pos} 位）")

            try:
                while True:
                    if self.is_cancelled(task_id):
                        raise TaskQueueCancelledError("用户已取消此任务。")
                    if (
                        self._waiting_queue
                        and self._waiting_queue[0] == task_id
                        and len(self._running_ids) < self._max_concurrent
                    ):
                        self._waiting_queue.popleft()
                        self._running_ids.add(task_id)
                        task = self.active_tasks.get(task_id)
                        if task and not task.get("finished"):
                            task.pop("queuePosition", None)
                            if task.get("status") == "排队中":
                                task["status"] = "开始处理"
                                task["message"] = "已结束排队，正在启动处理..."
                        self._refresh_waiting_positions_locked()
                        self._queue_cond.notify_all()
                        break
                    self._queue_cond.wait(timeout=0.5)
            except BaseException:
                if task_id in self._waiting_queue:
                    self._waiting_queue.remove(task_id)
                    self._refresh_waiting_positions_locked()
                    self._queue_cond.notify_all()
                raise

        try:
            yield
        finally:
            with self._queue_cond:
                self._running_ids.discard(task_id)
                self._refresh_waiting_positions_locked()
                self._queue_cond.notify_all()

    def current_task_id(self):
        return getattr(self._thread_local, "task_id", None)

    @contextmanager
    def bind_current_task(self, task_id):
        previous = getattr(self._thread_local, "task_id", None)
        self._thread_local.task_id = task_id
        try:
            yield task_id
        finally:
            self._thread_local.task_id = previous

    def report_stage(self, message, task_id=None, progress=None):
        target = task_id or self.current_task_id()
        if not target or not message:
            return
        text = str(message)
        updates = {"status": "running", "message": text}
        if progress is not None:
            updates["progress"] = progress
        self.update_task(target, updates)
        self._emit_stage_log(target, text)

    @staticmethod
    def _task_snapshot(task_id, task):
        snapshot = {
            "taskId": task_id,
            "fileName": task.get("fileName"),
            "active": task.get("active"),
            "progress": task.get("progress"),
            "status": task.get("status"),
            "message": task.get("message"),
            "engine": task.get("engine"),
            "service": task.get("service"),
        }
        return json.dumps(snapshot, ensure_ascii=False, sort_keys=True)

    def add_task(self, task_id, info, stopper=None):
        with self.lock:
            self.active_tasks[task_id] = info
            if callable(stopper):
                self._stoppers[task_id] = stopper

    def set_stopper(self, task_id, stopper):
        """为正在运行的任务注册或更新停止回调。

        若任务在注册前已被取消，立即触发 stopper 并返回 False，避免子进程成为孤儿。
        """
        if not task_id or not callable(stopper):
            return True
        already_cancelled = False
        with self.lock:
            task = self.active_tasks.get(task_id)
            if self.is_cancelled(task_id):
                already_cancelled = True
            elif task is not None and not task.get("finished"):
                self._stoppers[task_id] = stopper
        if already_cancelled:
            try:
                stopper()
            except Exception as exc:
                print(f"⚠️ 停止已取消任务 {task_id} 的运行时失败: {exc}")
            return False
        return True

    def clear_stopper(self, task_id, stopper=None):
        """子进程退出后清理停止回调；传入 stopper 时仅清理匹配项。"""
        if not task_id:
            return
        with self.lock:
            if stopper is None or self._stoppers.get(task_id) is stopper:
                self._stoppers.pop(task_id, None)

    def is_cancelled(self, task_id):
        if not task_id:
            return False
        with self.lock:
            task = self.active_tasks.get(task_id)
            if task is not None:
                return task.get("status") == "已取消"
            for item in self.progress_history:
                if item.get("taskId") == task_id:
                    return item.get("status") == "cancelled"
        return False

    def check_cancelled(self, task_id=None):
        if self.is_cancelled(task_id or self.current_task_id()):
            raise TaskCancelledError("用户已取消此任务。")

    def begin_finalization(self, task_id):
        """Choose one winner between cancellation and committing output files.

        Reserve the task under the cancellation lock, then release the lock
        before any file I/O so unrelated jobs and status requests can proceed.
        """
        with self.lock:
            task = self.active_tasks.get(task_id)
            if task is None or task.get("finished"):
                raise TaskCancelledError("任务已结束，不能写入结果。")
            self._finalizing.add(task_id)

    def update_task(self, task_id, updates):
        with self.lock:
            task = self.active_tasks.get(task_id)
            # 已结束(完成/已取消/失败)的任务不接受进度回调回写,
            # 否则取消后的引擎回调会把状态改回 running。
            if task is None or task.get("finished"):
                return
            if "progress" in updates:
                # Engine progress may restart at zero between phases. Only
                # complete_task can signal that the output is ready to import.
                updates = dict(updates)
                try:
                    value = int(updates.pop("progress"))
                except (ValueError, TypeError, OverflowError):
                    pass
                else:
                    updates["progress"] = max(task.get("progress") or 0, min(value, 99))
            task.update(updates)

    def get_task(self, task_id):
        with self.lock:
            task = self.active_tasks.get(task_id)
            return dict(task) if task else None

    def cancel_task(self, task_id, message='Cancelled by user'):
        """标记任务取消并触发注册的停止回调（对排队中和运行中任务均即时生效）。"""
        with self._queue_cond:
            task = self.active_tasks.get(task_id)
            if not task or task.get('finished') or task_id in self._finalizing:
                return False
            stopper = self._stoppers.get(task_id)
            if task_id in self._waiting_queue:
                self._waiting_queue.remove(task_id)
                self._refresh_waiting_positions_locked()
            self.complete_task(task_id, 'cancelled', message=message)
            self._refresh_waiting_positions_locked()
            self._queue_cond.notify_all()
        self._emit_stage_log(task_id, message)
        if callable(stopper):
            try:
                stopper()
            except Exception as exc:
                print(f"⚠️ 停止任务 {task_id} 的运行时失败: {exc}")
        return True

    def complete_task(self, task_id, status, message=None, file_list=None, error=None, file_paths=None, output_dir=None, result=None):
        with self.lock:
            self._finalizing.discard(task_id)
            if task_id not in self.active_tasks:
                self._stoppers.pop(task_id, None)
                return
            task = self.active_tasks[task_id]
            if task.get("finished"):
                return
            task["active"] = False
            task["finished"] = True
            task.pop("retryNotice", None)
            task.pop("engineEvidence", None)
            task.pop("queuePosition", None)
            task["status"] = (
                "已取消" if status == "cancelled"
                else "完成" if status == "success"
                else "失败"
            )
            task["progress"] = 100 if status == "success" else task.get("progress", 0)
            if message:
                task["message"] = message
            task["endTime"] = datetime.now().astimezone().isoformat()
            if file_list:
                task["fileList"] = list(file_list)
            if file_paths:
                task["filePaths"] = list(file_paths)
            if output_dir:
                task["outputDir"] = output_dir
            if result:
                task["result"] = result
            if error:
                task["error"] = str(error)
            if task.get("warnings"):
                task["warnings"] = list(task["warnings"])

            self._stoppers.pop(task_id, None)
            history_item = {
                "taskId": task_id,
                "fileName": task.get("fileName"),
                "status": (
                    "cancelled" if status == "cancelled"
                    else "success" if status == "success"
                    else "failed"
                ),
                "finished": True,
                "active": False,
                "engine": task.get("engine"),
                "service": task.get("service"),
                "modelName": task.get("modelName"),
                "startTime": task.get("startTime"),
                "endTime": task.get("endTime"),
                "config": task.get("config"),
            }
            if file_list:
                history_item["fileList"] = list(file_list)
            if file_paths:
                history_item["filePaths"] = list(file_paths)
            if output_dir:
                history_item["outputDir"] = output_dir
            for key in ("pluginVersion", "endpoint", "hybridRoute", "hybridReason", "hybridStats"):
                if key in task:
                    history_item[key] = task[key]
            if isinstance(result, dict) and isinstance(result.get("translationStats"), dict):
                history_item["translationStats"] = copy.deepcopy(result["translationStats"])
            if result:
                history_item["result"] = result
            if error:
                history_item["error"] = str(error)
            if task.get("effects"):
                history_item["effects"] = copy.deepcopy(task["effects"])
            if task.get("warnings"):
                history_item["warnings"] = list(task["warnings"])

            self.progress_history.insert(0, history_item)
            if len(self.progress_history) > 200:
                self.progress_history = self.progress_history[:200]

            threading.Thread(target=self._delayed_remove, args=(task_id,), daemon=True).start()

    def get_active_tasks_list(self):
        with self.lock:
            tasks = copy.deepcopy(list(self.active_tasks.values()))
            return tasks

    def get_history(self):
        with self.lock:
            return copy.deepcopy(self.progress_history)

    def _delayed_remove(self, task_id):
        time.sleep(30)
        with self._queue_cond:
            # A slow worker must still see cancellation after the 30 s UI
            # grace period, even if its history entry has been evicted.
            self._queue_cond.wait_for(lambda: task_id not in self._running_ids)
            if task_id in self.active_tasks:
                del self.active_tasks[task_id]


# global singleton
task_manager = TaskManager()
