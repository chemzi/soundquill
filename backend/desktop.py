"""Owned desktop backend protocol: inherited stdin shutdown, stdout readiness.

No filesystem rendezvous, saved session key, foreign-service reuse or downloads.
"""
import argparse
import asyncio
import json
import os
import socket
import sys
import threading
import time
import uuid
from .startup_diagnostics import record

def emit(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)

async def serve(listener, instance):
    ready=False
    record('api_import','starting')
    import uvicorn
    from .app import app, health
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=listener.getsockname()[1],
                                        access_log=False, log_level='warning', timeout_graceful_shutdown=15))
    def control():
        # EOF means the owning desktop pipe is gone; never leave a detached API.
        for line in sys.stdin:
            if line.strip() == 'shutdown':
                break
        server.should_exit = True
    threading.Thread(target=control, daemon=True).start()
    task = asyncio.create_task(server.serve(sockets=[listener]))
    record('lifespan_start','starting')
    deadline = time.monotonic()+10
    while not server.started and not task.done() and not server.should_exit:
        if time.monotonic() > deadline:
            server.should_exit = True
            emit(event='error', code='startup_timeout', message='本地后端启动超时，请检查运行环境后重试。')
            record('lifespan_start','startup_timeout',2)
            break
        await asyncio.sleep(.03)
    if server.started and not server.should_exit:
        record('runtime_configuration','starting')
        readiness=health()
        if not readiness.get('service_ready'):
            server.should_exit = True
            emit(event='error', code='runtime_unavailable', message=readiness.get('error','本地转写环境尚未就绪，请重新检测。'))
            record('runtime_configuration','runtime_unavailable',2)
        else:
            if not readiness['ready']:
                record('runtime_configuration','runtime_unavailable')
            emit(event='ready', protocol=1, url=f'http://127.0.0.1:{listener.getsockname()[1]}', instance=instance)
            record('ready','ready')
            ready=True
    elif task.done() and not server.started:
        emit(event='error',code='lifespan_start_failed',message='本地服务或数据库初始化失败。诊断类别：lifespan_start_failed，请重新检测。')
        record('lifespan_start','lifespan_start_failed',2)
    await task
    return ready

def main():
    record('owner_handshake','starting')
    if sys.stdin.readline().strip() != 'start':
        emit(event='error',code='owner_missing',message='后端缺少桌面进程归属握手，已停止启动。')
        record('owner_handshake','owner_missing',2)
        return 2
    parser=argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    args=parser.parse_args()
    if not 0 <= args.port <= 65535:
        emit(event='error',code='invalid_port',message='本地端口配置无效。')
        return 2
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    record('binding','starting')
    try:
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        listener.bind(('127.0.0.1',args.port))
        listener.listen(128)
    except OSError:
        listener.close()
        emit(event='error',code='port_in_use',message='本地端口已被占用。请先停止项目网页服务或另一桌面实例，再重试；不会接入已有服务。')
        record('binding','port_in_use',2)
        return 2
    instance=uuid.uuid4().hex
    os.environ['SOUNDQUILL_DESKTOP_INSTANCE']=instance
    try:
        ready=asyncio.run(serve(listener,instance))
        code=0 if ready else 2
        record('shutdown','normal_exit' if ready else 'backend_start_failed',code)
        return code
    except Exception as error:
        record('exception',type(error).__name__,2)
        emit(event='error',code='backend_start_failed',message='本地后端启动失败。诊断类别：backend_start_failed，请重新检测。')
        return 2
    finally:
        listener.close()

if __name__ == '__main__':
    raise SystemExit(main())
