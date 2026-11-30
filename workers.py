from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(str)


class Task(QRunnable):
    """Фоновая задача: результат возвращается сигналом в GUI-поток.

    AutoDelete отключён: PySide6 не должен уничтожать C++-обёрку QRunnable
    до доставки queued-сигналов. Ссылка на задачу хранится в TaskRunner.
    """

    def __init__(self, fn: Callable[..., object], *args, inject_progress: bool = False, **kwargs) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.inject_progress = inject_progress
        self.signals = TaskSignals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            if self.inject_progress:
                self.kwargs.setdefault("progress", self.signals.progress.emit)
            result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:
            detail = str(exc) or exc.__class__.__name__
            # Не печатаем traceback в консоль: сторонние HTTP-клиенты иногда
            # включают заголовки авторизации в тело исключения.
            self.signals.failed.emit(detail)
            return
        self.signals.finished.emit(result)


class TaskRunner(QObject):
    """QThreadPool + удержание активных задач до доставки всех сигналов."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pool = QThreadPool.globalInstance()
        self._tasks: set[Task] = set()

    @property
    def active_count(self) -> int:
        return len(self._tasks)

    def submit(
        self,
        fn: Callable[..., object],
        on_success: Callable[[object], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_progress: Callable[[str], None] | None = None,
        *args,
        **kwargs,
    ) -> Task:
        task = Task(fn, *args, inject_progress=on_progress is not None, **kwargs)
        self._tasks.add(task)

        def finish(result: object) -> None:
            try:
                if on_success is not None:
                    on_success(result)
            finally:
                self._tasks.discard(task)

        def fail(message: str) -> None:
            try:
                if on_error is not None:
                    on_error(message)
            finally:
                self._tasks.discard(task)

        task.signals.finished.connect(finish)
        task.signals.failed.connect(fail)
        if on_progress is not None:
            task.signals.progress.connect(on_progress)
        self.pool.start(task)
        return task
