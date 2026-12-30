# Executed inside the Colab kernel. It contains no secrets: those arrive via ContentsClient.
# The control service is loopback-only; the authenticated Colab kernel carries RPC.
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path


def colabone_boot():
    print_lock = threading.Lock()

    def emit_log(message, source="远端", level="info", stage=None):
        payload = {"message": str(message), "source": source, "level": level}
        if stage:
            payload["stage"] = str(stage)
        line = "\nCOLABONE_LOG=" + json.dumps(payload, ensure_ascii=False)
        with print_lock:
            print(line, flush=True)

    def _has_server_app_cmdline(args):
        clean_args = [part for part in args if part]
        if len(clean_args) < 3:
            return False
        for idx in range(len(clean_args) - 1):
            if clean_args[idx] == b"-m" and clean_args[idx + 1] == b"server.app":
                return True
        return False

    def _read_proc_state_and_starttime(pid_val):
        stat_text = Path(f"/proc/{pid_val}/stat").read_text(
            encoding="utf-8", errors="replace"
        )
        rparen = stat_text.rfind(")")
        if rparen < 0:
            raise OSError("unexpected /proc stat format")
        fields = stat_text[rparen + 2 :].split()
        if len(fields) <= 19:
            raise OSError("unexpected /proc stat fields")
        return fields[0], fields[19]

    def _pid_matches_alive(pid_val, orig_starttime):
        try:
            state, start_ticks = _read_proc_state_and_starttime(pid_val)
            return state != "Z" and start_ticks == orig_starttime
        except OSError:
            return False

    def _stop_existing_processes(args_predicate, env_predicate, label, grace_seconds=10.0):
        my_pid = os.getpid()
        targets = []
        for item in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                pid_val = int(item.parent.name)
                if pid_val == my_pid:
                    continue
                args = item.read_bytes().split(b"\0")
                if not args_predicate(args):
                    continue
                if env_predicate is not None:
                    env = (item.parent / "environ").read_bytes().split(b"\0")
                    if not env_predicate(env):
                        continue
                state, start_ticks = _read_proc_state_and_starttime(pid_val)
                if state != "Z":
                    targets.append((pid_val, start_ticks))
            except (OSError, ProcessLookupError, ValueError):
                pass
        if not targets:
            return
        emit_log(f"检测到已有{label}，正在平滑停止旧进程以完成接管")
        for pid_val, start_ticks in targets:
            if _pid_matches_alive(pid_val, start_ticks):
                try:
                    os.kill(pid_val, signal.SIGTERM)
                except OSError:
                    pass
        deadline = time.monotonic() + float(grace_seconds)
        while time.monotonic() < deadline:
            if not any(_pid_matches_alive(pid_val, start_ticks) for pid_val, start_ticks in targets):
                return
            time.sleep(0.25)
        for pid_val, start_ticks in targets:
            if _pid_matches_alive(pid_val, start_ticks):
                try:
                    if os.getpgid(pid_val) == pid_val and pid_val != os.getpgrp():
                        os.killpg(pid_val, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    os.kill(pid_val, signal.SIGKILL)
                except OSError:
                    pass
        kill_deadline = time.monotonic() + 3.0
        while time.monotonic() < kill_deadline:
            if not any(_pid_matches_alive(pid_val, start_ticks) for pid_val, start_ticks in targets):
                break
            time.sleep(0.2)

    def _is_loopback_port_open(port_val):
        try:
            with socket.create_connection(("127.0.0.1", port_val), timeout=0.3):
                return True
        except OSError:
            return False

    emit_log("远端引导脚本已启动，正在读取启动配置")
    config_path = Path("/content/colabone-boot.json")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    os.chmod(config_path, 0o600)
    # Require the runtime release endpoint before dependency installation or networking.
    addr = os.environ.get("TBE_RUNTIME_ADDR", "")
    if not addr:
        raise RuntimeError(
            "Colab runtime release endpoint unavailable; refusing unprotected startup"
        )
    emit_log("已校验 Colab 运行时释放保护接口")
    guard = (
        "import json,time,urllib.request\n"
        "from pathlib import Path\n"
        "cfg_path=Path(%r)\n"
        "fallback_deadline=%r\n"
        "unassign_url=%r\n"
        "last_logged=None\n"
        "def log(event,**fields):\n"
        " try: print('COLABONE_RELEASE='+json.dumps(dict(event=event,server_time=time.time(),**fields)),flush=True)\n"
        " except (OSError,ValueError): pass\n"
        "while True:\n"
        " dl=fallback_deadline\n"
        " try:\n"
        "  d=json.loads(cfg_path.read_text(encoding='utf-8')).get('deadline')\n"
        "  if d is not None:\n"
        "   dl=float(d)\n"
        "   fallback_deadline=dl\n"
        " except Exception as exc:\n"
        "  log('guard_config_read_failed',error_type=type(exc).__name__,fallback_deadline=fallback_deadline)\n"
        " if dl!=last_logged:\n"
        "  log('guard_deadline',deadline=dl)\n"
        "  last_logged=dl\n"
        " if dl<=0:\n"
        "  time.sleep(30)\n"
        "  continue\n"
        " rem=(dl+40)-time.time()\n"
        " if rem<=0:\n"
        "  log('guard_triggered',deadline=dl,grace_seconds=40)\n"
        "  break\n"
        " time.sleep(min(30,rem))\n"
        "while True:\n"
        " try:\n"
        "  log('guard_unassign_attempt',deadline=dl)\n"
        "  urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(unassign_url,data=b'',method='POST'),timeout=15)\n"
        "  log('guard_unassign_succeeded')\n"
        "  break\n"
        " except Exception as exc:\n"
        "  log('guard_unassign_failed',error_type=type(exc).__name__)\n"
        "  time.sleep(5)\n"
    ) % (
        str(config_path),
        float(config.get("deadline", 0) or 0),
        "http://" + addr + "/unassign",
    )
    _stop_existing_processes(
        lambda args: any(
            b"COLABONE_RELEASE=" in part and b"/content/colabone-boot.json" in part
            for part in args
        ),
        None,
        "远端释放保护守护进程",
        grace_seconds=6.0,
    )
    guard_log = None
    try:
        guard_log_fd = os.open(
            "/content/colabone-release-guard.log",
            os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        try:
            guard_log = os.fdopen(guard_log_fd, "a", encoding="utf-8")
        except BaseException:
            os.close(guard_log_fd)
            raise
    except OSError:
        emit_log("释放保护日志不可写，仍启动独立保护进程", source="GPU", level="warning")
    try:
        subprocess.Popen(
            [sys.executable, "-c", guard],
            stdin=subprocess.DEVNULL,
            stdout=guard_log if guard_log is not None else subprocess.DEVNULL,
            stderr=guard_log if guard_log is not None else subprocess.DEVNULL,
            start_new_session=True,
        )
    finally:
        if guard_log is not None:
            guard_log.close()
    emit_log("已启动远端自动释放保护守护进程")
    # Stop any pre-existing ColabOne management service BEFORE removing
    # /content/colabone so FastAPI lifespan teardown can cleanly stop child
    # inference/ComfyUI/tunnel processes and flush pending Drive state.
    _stop_existing_processes(
        _has_server_app_cmdline,
        lambda env: b"COLABONE_REMOTE_CONFIG=/content/colabone-boot.json" in env,
        "远端管理服务进程",
        grace_seconds=20.0,
    )
    emit_log("正在解压管理服务程序包")
    shutil.rmtree("/content/colabone", ignore_errors=True)
    with zipfile.ZipFile("/content/colabone.zip") as archive:
        archive.extractall("/content")
    boot_root = Path(config["root"])
    boot_root.mkdir(parents=True, exist_ok=True)
    emit_log("管理服务解压完成，工作目录已初始化")
    telemetry_stop = threading.Event()
    telemetry_thread = None
    try:
        if "/content/colabone" not in sys.path:
            sys.path.insert(0, "/content/colabone")
        from server.telemetry import ColabOneResourceSampler

        boot_sampler = ColabOneResourceSampler()

        def _emit_boot_telemetry():
            while not telemetry_stop.is_set():
                try:
                    sample = boot_sampler.sample(boot_root)
                    payload = "\nCOLABONE_TELEMETRY=" + json.dumps(
                        sample, ensure_ascii=False
                    )
                    with print_lock:
                        if telemetry_stop.is_set():
                            break
                        print(payload, flush=True)
                except Exception:
                    pass
                if telemetry_stop.wait(1.5):
                    break

        telemetry_thread = threading.Thread(target=_emit_boot_telemetry, daemon=True)
        telemetry_thread.start()
        emit_log("已启动远端硬件实时监控采样")
    except Exception:
        pass
    try:
        emit_log("正在检查并安装远端服务 Python 依赖", stage="安装远端服务依赖")
        pip_started = time.monotonic()
        pip_last_note = pip_started
        pip_log = Path("/content/colabone-pip.log")
        with pip_log.open("wb") as out:
            pip_proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--quiet",
                    "--require-hashes",
                    "-r",
                    "/content/colabone/server/requirements.txt",
                ],
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        def _kill_proc_group(target_proc):
            if target_proc is None or target_proc.poll() is not None:
                return
            try:
                os.killpg(target_proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                return
            except OSError:
                try:
                    target_proc.terminate()
                except OSError:
                    return
            try:
                target_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(target_proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    return
                except OSError:
                    try:
                        target_proc.kill()
                    except OSError:
                        return
                try:
                    target_proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass

        try:
            while pip_proc.poll() is None:
                now = time.monotonic()
                if now - pip_started > 180:
                    try:
                        os.killpg(pip_proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    except OSError:
                        pip_proc.terminate()
                    try:
                        pip_proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(pip_proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        except OSError:
                            pip_proc.kill()
                        try:
                            pip_proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            pass
                    raise RuntimeError("远端服务依赖安装超时（超过 180 秒）")
                if now - pip_last_note >= 10:
                    pip_last_note = now
                    emit_log(f"仍在安装远端服务依赖（已耗时 {int(now - pip_started)} 秒）")
                time.sleep(0.5)
        except BaseException:
            _kill_proc_group(pip_proc)
            raise
        if pip_proc.returncode != 0:
            tail = ""
            if pip_log.is_file():
                tail = pip_log.read_text(encoding="utf-8", errors="replace")[-600:].strip()
            raise RuntimeError(
                "远端服务依赖安装失败" + (f"：{tail}" if tail else "")
            )
        emit_log(f"远端服务依赖已就绪（耗时 {time.monotonic() - pip_started:.1f} 秒）")
        rc_stage = Path("/content/.colabone_rclone.conf")
        if rc_stage.exists():
            emit_log("正在部署 Google 云盘 rclone 凭据", source="云盘")
            if "/content/colabone" not in sys.path:
                sys.path.insert(0, "/content/colabone")
            from server.drive import stage_rclone_config

            stage_rclone_config(rc_stage, boot_root)
            emit_log("Google 云盘凭据已写入安全权限目录", source="云盘")
        env = dict(
            os.environ,
            PYTHONPATH="/content/colabone",
            COLABONE_REMOTE_CONFIG=str(config_path),
            COLABONE_RUNTIME_ID=config["runtime_id"],
            PYTHONUNBUFFERED="1",
        )
        if _is_loopback_port_open(7860):
            _stop_existing_processes(
                _has_server_app_cmdline,
                lambda env: b"COLABONE_REMOTE_CONFIG=/content/colabone-boot.json" in env,
                "远端管理服务进程",
                grace_seconds=10.0,
            )
            port_deadline = time.monotonic() + 3.0
            while _is_loopback_port_open(7860) and time.monotonic() < port_deadline:
                time.sleep(0.2)
        emit_log("正在启动远端管理服务进程 (127.0.0.1:7860)", stage="启动远端管理服务")
        log_fd = os.open(
            "/content/colabone-server.log",
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(log_fd, 0o600)
            log_file = os.fdopen(log_fd, "w", encoding="utf-8")
        except BaseException:
            os.close(log_fd)
            raise
        with log_file as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", "server.app"],
                cwd="/content/colabone",
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        emit_log("远端管理服务进程已拉起，等待健康检查通过")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        server_log = Path("/content/colabone-server.log")

        def _server_log_tail():
            try:
                if server_log.is_file():
                    return server_log.read_text(encoding="utf-8", errors="replace")[-600:].strip()
            except OSError:
                pass
            return ""

        status_req = urllib.request.Request(
            "http://127.0.0.1:7860/api/v1/status?fast=true",
            headers={"Authorization": "Bearer " + config["token"]},
        )
        health_started = time.monotonic()
        health_last_note = health_started
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    tail = _server_log_tail()
                    raise RuntimeError(
                        "ColabOne service failed to start" + (f": {tail}" if tail else "")
                    )
                try:
                    with opener.open(status_req, timeout=5) as resp:
                        status_payload = json.load(resp)
                    if status_payload.get("id") == config["runtime_id"]:
                        emit_log(
                            f"远端管理服务健康检查通过（耗时 {time.monotonic() - health_started:.1f} 秒）"
                        )
                        break
                except Exception:
                    pass
                now = time.monotonic()
                if now - health_last_note >= 6:
                    health_last_note = now
                    emit_log(
                        f"正在等待远端管理服务就绪（已耗时 {int(now - health_started)} 秒）"
                    )
                time.sleep(0.5)
            else:
                _kill_proc_group(proc)
                tail = _server_log_tail()
                raise RuntimeError(
                    "ColabOne service readiness timeout" + (f": {tail}" if tail else "")
                )
        except BaseException:
            _kill_proc_group(proc)
            raise
    finally:
        with print_lock:
            telemetry_stop.set()
        if telemetry_thread is not None:
            telemetry_thread.join(timeout=4)
    with print_lock:
        print("\nCOLABONE_SERVICE_SUPERVISION=1", flush=True)
        print("\nCOLABONE_READY=1", flush=True)


colabone_boot()
