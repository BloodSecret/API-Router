from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable

from app.core.models import RouteItem, RouterSettings
from app.core.secrets import SecretStore, redact_secrets

LogCallback = Callable[[str, str], None]


class ServerState:
    STOPPED = "Остановлен"
    STARTING = "Запускается"
    RUNNING = "Работает"
    STOPPING = "Останавливается"
    ERROR = "Ошибка"


def find_litellm_executable() -> str | None:
    executable = shutil.which("litellm")
    if executable:
        return executable
    suffix = ".exe" if os.name == "nt" else ""
    candidates = [
        Path(sys.executable).resolve().parent / f"litellm{suffix}",
        Path(sys.executable).resolve().parent / "Scripts" / f"litellm{suffix}",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    # Frozen-сборка: рядом лежит отдельный консольный SelfCharmRouterProxy.exe.
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        search_dirs = [
            base,
            base / "_internal",
            base.parent / "SelfCharmRouterProxy",
            base.parent,
        ]
        for directory in search_dirs:
            for name in ("SelfCharmRouterProxy.exe", "SelfCharmRouterProxy"):
                candidate = directory / name
                if candidate.exists():
                    return str(candidate)
    return None


def create_kill_on_close_job() -> int | None:
    """Создаёт Windows Job Object, убивающий дочерние процессы при закрытии."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class _BasicLimit(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _ExtendedLimit(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimit),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
            job, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def assign_process_to_job(job_handle: int | None, pid: int) -> bool:
    """Помещает процесс LiteLLM в Job Object с KILL_ON_JOB_CLOSE."""
    if os.name != "nt" or not job_handle:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        process_handle = kernel32.OpenProcess(0x0001 | 0x0100, False, pid)
        if not process_handle:
            return False
        try:
            return bool(
                kernel32.AssignProcessToJobObject(
                    wintypes.HANDLE(job_handle), process_handle
                )
            )
        finally:
            kernel32.CloseHandle(process_handle)
    except Exception:
        return False


def close_win_handle(handle: int | None) -> None:
    if not handle or os.name != "nt":
        return
    try:
        import ctypes

        ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        pass


class RouterServer:
    """Управление процессом LiteLLM Proxy в отдельном потоке."""

    def __init__(
        self,
        root_dir: Path,
        storage,
        secret_store: SecretStore,
        log_callback: LogCallback | None = None,
    ) -> None:
        self.root = Path(root_dir).resolve()
        self.storage = storage
        self.secret_store = secret_store
        self.log_callback = log_callback
        self._process: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._reader_thread: threading.Thread | None = None
        self._state = ServerState.STOPPED
        self._state_lock = threading.RLock()
        self._log_buffer: deque[str] = deque(maxlen=2000)
        self._errors: deque[str] = deque(maxlen=500)
        self._started_at: datetime | None = None
        self._last_exit_code: int | None = None
        self._intentional_stop = False
        self._generation = 0
        self._job_handle: int | None = None
        self._secret_cache: list[str] | None = None
        self._log_version = 0

    # ---------- состояние ----------
    @property
    def state(self) -> str:
        with self._state_lock:
            return self._state

    @property
    def is_running(self) -> bool:
        return self.state in (ServerState.RUNNING, ServerState.STARTING)

    @property
    def pid(self) -> int | None:
        with self._lock:
            return self._process.pid if self._process and self._process.poll() is None else None

    @property
    def started_at(self) -> datetime | None:
        return self._started_at

    @property
    def last_exit_code(self) -> int | None:
        return self._last_exit_code

    def log_lines(self) -> list[str]:
        with self._state_lock:
            return list(self._log_buffer)

    @property
    def log_version(self) -> int:
        with self._state_lock:
            return self._log_version

    def error_lines(self) -> list[str]:
        with self._state_lock:
            return list(self._errors)

    def clear_logs(self) -> None:
        with self._state_lock:
            self._log_buffer.clear()
            self._errors.clear()
            self._log_version += 1

    def invalidate_secret_cache(self) -> None:
        with self._lock:
            self._secret_cache = None

    # ---------- логирование ----------
    def _log(self, level: str, message: str) -> None:
        if level == "STATE":
            if self.log_callback:
                try:
                    self.log_callback("STATE", message)
                except Exception:
                    pass
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        redacted_message = self._redact(message)
        line = f"{stamp} [{level}] {redacted_message}"
        with self._state_lock:
            self._log_buffer.append(line)
            self._log_version += 1
            if level.upper() in ("ERROR", "CRITICAL"):
                self._errors.append(line)
        if self.log_callback:
            try:
                self.log_callback(level, redacted_message)
            except Exception:
                pass

    def _redact(self, text: str) -> str:
        values = self._secret_cache
        if values is None:
            values = [self.secret_store.get_master_key() or ""]
            try:
                for item in self.storage.load_routes():
                    values.append(self.secret_store.get_api_key(item.env_name) or "")
            except Exception:
                pass
            with self._lock:
                self._secret_cache = values
        return redact_secrets(text, values)

    # ---------- управление ----------
    def build_env(self, routes: list[RouteItem], settings: RouterSettings) -> dict[str, str]:
        env = os.environ.copy()
        # LiteLLM печатает баннер и трейбэки в stdout — принудительно UTF-8,
        # иначе на русской локали Windows процесс падает с UnicodeEncodeError.
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env.setdefault("LITELLM_LOG", "INFO")
        missing: list[str] = []
        for item in routes:
            if not item.enabled:
                continue
            value = self.secret_store.get_api_key(item.env_name)
            if not value:
                missing.append(item.env_name)
            else:
                env[item.env_name] = value
        if missing:
            raise RuntimeError(
                "Не найдены секреты в Windows Credential Manager: "
                + ", ".join(missing)
                + ". Удалите эти подключения и добавьте ключи заново."
            )
        env["LITELLM_MASTER_KEY"] = self.secret_store.ensure_master_key()
        return env

    def start(self, routes: list[RouteItem], settings: RouterSettings) -> None:
        with self._lock:
            if self._process and self._process.poll() is None:
                raise RuntimeError("Сервер уже запущен.")

            active = self.storage.resolve_active_routes(routes, settings)
            if not active:
                raise RuntimeError(
                    "Нет активных подключений. Добавьте хотя бы один API-ключ "
                    "или включите отключённое подключение."
                )

            executable = find_litellm_executable()
            if not executable:
                raise RuntimeError(
                    "Команда LiteLLM не найдена в активном Python-окружении. "
                    "Установите пакет: python -m pip install 'litellm[proxy]'"
                )

            self.storage.write_config(routes, settings)
            env = self.build_env(routes, settings)

            cmd = [
                executable,
                "--config",
                str(self.storage.config_file),
                "--host",
                settings.host,
                "--port",
                str(settings.port),
            ]

            generation = self._generation + 1
            self._generation = generation
            self._set_state(ServerState.STARTING)
            self._last_exit_code = None
            self._intentional_stop = False
            self._started_at = datetime.now()
            self._log("INFO", f"Запуск LiteLLM: {' '.join(cmd[1:])}")

            self._wait_for_port_free(settings)

            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.CREATE_NEW_PROCESS_GROUP

            job_handle = create_kill_on_close_job()
            try:
                self._process = subprocess.Popen(
                    cmd,
                    cwd=str(self.root),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creationflags,
                )
            except Exception:
                close_win_handle(job_handle)
                self._set_state(ServerState.ERROR)
                raise

            if job_handle:
                if assign_process_to_job(job_handle, self._process.pid):
                    self._job_handle = job_handle
                else:
                    close_win_handle(job_handle)
                    job_handle = None
                    self._log(
                        "WARN",
                        "Не удалось включить Job Object: LiteLLM не будет "
                        "автоматически завершён при аварийном закрытии GUI.",
                    )

        self._reader_thread = threading.Thread(
            target=self._read_output,
            args=(self._process, generation, job_handle),
            daemon=True,
        )
        self._reader_thread.start()
        self._watcher_thread = threading.Thread(
            target=self._watch_startup,
            args=(settings, generation),
            daemon=True,
        )
        self._watcher_thread.start()

    def _watch_startup(
        self, settings: RouterSettings, generation: int, timeout: float = 90.0
    ) -> None:
        """Переводит сервер в состояние «Работает» после успешного health-check."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if generation != self._generation:
                    return
                process = self._process
            if process is None or process.poll() is not None:
                return
            if self._state == ServerState.STARTING:
                ok, _ = self.check_health(settings, timeout=2.0)
                if ok:
                    with self._lock:
                        if generation != self._generation or self._process is not process:
                            return
                    self._set_state(ServerState.RUNNING)
                    self._log("INFO", "LiteLLM готов принимать запросы.")
                    return
            time.sleep(1.0)
        if self._state == ServerState.STARTING:
            with self._lock:
                if generation != self._generation or self._process is None:
                    return
            self._log("ERROR", "Сервер не ответил на health-check в течение отведённого времени.")
            self._set_state(ServerState.ERROR)

    def _wait_for_port_free(self, settings: RouterSettings, timeout: float = 10.0) -> None:
        """Проверяем, что порт свободен, чтобы не плодить процессы."""
        import socket

        deadline = time.time() + timeout
        while time.time() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.4)
                busy = sock.connect_ex((settings.host, settings.port)) == 0
            if not busy:
                return
            self._log(
                "WARN",
                f"Порт {settings.port} занят другим процессом — "
                "возможно, LiteLLM уже запущен.",
            )
            time.sleep(0.5)

    def _read_output(
        self, process: subprocess.Popen, generation: int, job_handle: int | None
    ) -> None:
        stream = process.stdout
        try:
            if stream is not None:
                for raw in stream:
                    line = raw.rstrip("\n")
                    if not line:
                        continue
                    upper = line.upper()
                    level = "ERROR" if ("ERROR" in upper or "TRACEBACK" in upper) else "INFO"
                    self._log(level, line)
        except Exception as exc:
            self._log("ERROR", f"Ошибка чтения вывода процесса: {exc}")
        finally:
            try:
                code = process.wait()
            except Exception:
                code = process.poll()
            with self._lock:
                current = generation == self._generation and self._process is process
                if current:
                    self._last_exit_code = code
                    self._process = None
                if self._job_handle == job_handle:
                    self._job_handle = None
            close_win_handle(job_handle)
            if not current:
                return
            if self._intentional_stop:
                self._log("INFO", "Процесс LiteLLM остановлен по команде пользователя.")
                self._set_state(ServerState.STOPPED)
            elif code == 0:
                self._log("INFO", "Процесс LiteLLM завершён штатно.")
                self._set_state(ServerState.STOPPED)
            else:
                self._log("ERROR", f"Процесс LiteLLM завершился с кодом {code}.")
                self._set_state(ServerState.ERROR)

    def stop(self, timeout: float = 12.0) -> None:
        with self._lock:
            process = self._process
            if process is None or process.poll() is not None:
                self._set_state(ServerState.STOPPED)
                self._log("INFO", "Сервер не был запущен.")
                return
            self._set_state(ServerState.STOPPING)
            self._intentional_stop = True
            self._log("INFO", "Остановка процесса LiteLLM...")

        try:
            if os.name == "nt":
                # Сначала пробуем мягкое завершение (Ctrl+Break для uvicorn),
                # принудительный taskkill — только как fallback.
                try:
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                except Exception:
                    pass
                graceful_deadline = time.time() + min(5.0, timeout / 2)
                while time.time() < graceful_deadline:
                    if process.poll() is not None:
                        break
                    time.sleep(0.2)
                if process.poll() is None:
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        capture_output=True,
                        timeout=timeout,
                    )
            else:
                process.terminate()
        except Exception as exc:
            self._log("WARN", f"Мягкая остановка не удалась: {exc}")

        deadline = time.time() + timeout
        while time.time() < deadline:
            if process.poll() is not None:
                break
            time.sleep(0.2)

        if process.poll() is None:
            try:
                process.kill()
                process.wait(timeout=5.0)
                self._log("WARN", "Процесс принудительно завершён после таймаута.")
            except Exception as exc:
                self._log("ERROR", f"Не удалось завершить процесс: {exc}")

        with self._lock:
            self._last_exit_code = process.poll()
            if self._process is not None and self._process.pid == process.pid:
                self._process = None
        if self._state != ServerState.STOPPED:
            self._set_state(ServerState.STOPPED)
            self._log("INFO", "LiteLLM остановлен.")

    def restart(self, routes: list[RouteItem], settings: RouterSettings) -> None:
        self.stop()
        time.sleep(0.5)
        self.start(routes, settings)

    def shutdown(self) -> None:
        try:
            self.stop(timeout=8.0)
        except Exception:
            pass

    def _set_state(self, state: str) -> None:
        with self._state_lock:
            self._state = state
        if self.log_callback:
            try:
                self.log_callback("STATE", state)
            except Exception:
                pass

    def api_address(self, settings: RouterSettings) -> str:
        host = settings.host if settings.host not in ("0.0.0.0", "::") else "127.0.0.1"
        return f"http://{host}:{settings.port}"

    def check_health(self, settings: RouterSettings, timeout: float = 3.0) -> tuple[bool, str]:
        import urllib.error
        import urllib.request

        url = f"{self.api_address(settings)}/health/liveliness"
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=timeout) as response:
                if response.status == 200:
                    return True, "Сервер отвечает."
                return False, f"Сервер ответил кодом {response.status}."
        except urllib.error.HTTPError as exc:
            return False, f"Сервер ответил кодом {exc.code}."
        except Exception as exc:
            return False, f"Сервер недоступен: {exc}"
