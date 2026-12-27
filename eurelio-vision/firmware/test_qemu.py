"""Arranca el firmware compilado en el emulador QEMU de Espressif y recorre el flujo por el puerto serie.

Uso: python firmware/test_qemu.py <carpeta de compilación de PlatformIO>/qemu --qemu <qemu-system-xtensa> --esptool "<python> <esptool.py>"
Comprueba arranque, permiso, captura, respuesta y privacidad con el binario real. NO comprueba cámara, micrófono,
pantalla, botones ni Wi-Fi: el emulador no los tiene.
"""

from __future__ import annotations

import argparse
import queue
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


class Board:
    def __init__(self, qemu: str, flash: Path):
        self.p = subprocess.Popen(
            [qemu, "-nographic", "-machine", "esp32s3", "-drive", f"file={flash},if=mtd,format=raw", "-monitor", "none", "-serial", "stdio"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.lines: queue.Queue[str] = queue.Queue()
        self.log: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for raw in self.p.stdout:
            text = raw.decode("utf-8", "replace").rstrip()
            self.log.append(text)
            self.lines.put(text)

    def wait(self, pattern: str, timeout: float = 30) -> str:
        end = time.time() + timeout
        while time.time() < end:
            try:
                line = self.lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if re.search(pattern, line):
                return line
        raise AssertionError(f"no llegó «{pattern}». Últimas líneas:\n" + "\n".join(self.log[-25:]))

    def send(self, text: str) -> None:
        for _ in range(5):
            self.p.stdin.write((text + "\n").encode())
            self.p.stdin.flush()
            try:
                self.wait(f"^recibido {re.escape(text)}$", 2)
                return
            except AssertionError:
                continue  # el puerto emulado perdió la orden: no llegó a ejecutarse, así que repetirla es seguro
        raise AssertionError(f"la placa no recibió «{text}»")

    def state(self) -> str:
        self.send("estado")
        return self.wait(r"^estado ")

    def until(self, screen: str, timeout: float = 15) -> str:
        end = time.time() + timeout
        while time.time() < end:
            s = self.state()
            if f"pantalla={screen} " in s:
                return s
            time.sleep(0.2)
        raise AssertionError(f"no se llegó a «{screen}»; último estado: {s}")

    def picture(self) -> list[str]:
        self.send("pantalla")
        self.wait(r"^pantalla$")
        return [self.lines.get(timeout=5) for _ in range(32)]


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("build", type=Path)
    a.add_argument("--qemu", required=True)
    a.add_argument("--esptool", required=True)
    a.add_argument("--boot-app0", type=Path, required=True)
    o = a.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        flash = Path(tmp) / "flash.bin"
        subprocess.run([*shlex.split(o.esptool), "--chip", "esp32s3", "merge-bin", "--pad-to-size", "8MB", "--flash-mode", "dio", "--flash-size", "8MB", "-o", str(flash),
                        "0x0", str(o.build / "bootloader.bin"), "0x8000", str(o.build / "partitions.bin"), "0xe000", str(o.boot_app0), "0x10000", str(o.build / "firmware.bin")],
                       check=True, stdout=subprocess.DEVNULL)
        b = Board(o.qemu, flash)
        try:
            b.wait("Eurelio Vision 1")
            print("OK    arranca y se identifica")
            b.until("privado")
            b.send("a")
            assert "pantalla=privado" in b.state() and "led=0" in b.state()
            print("OK    arranca en privado y el botón A no hace nada")
            b.send("privado 0")
            b.until("espera")
            b.send("a")
            s = b.until("permiso")
            assert "led=0 permitido=0" in s
            print("OK    preguntar por voz abre el permiso sin capturar")
            pic = b.picture()
            assert all(len(r) == 64 for r in pic) and sum(r.count("#") for r in pic) > 200
            b.send("a")
            b.until("respuesta")
            print("OK    con permiso: captura, envía y muestra la respuesta")
            pic = b.picture()
            print("\n".join("      " + r.replace(".", " ").replace("#", "█") for r in pic))
            b.send("b")
            b.until("espera")
            b.send("b")
            b.until("permiso")
            b.send("privado 1")
            assert "led=0 permitido=0" in b.until("privado")
            print("OK    cerrar privacidad cancela el permiso")
            b.send("privado 0")
            heaps = []
            for _ in range(8):
                b.until("espera")
                b.send("a"); b.until("permiso"); b.send("a"); s = b.until("respuesta"); b.send("b")
                heaps.append(int(re.search(r"heap=(\d+)", s)[1]))
            assert heaps[1] - heaps[-1] < 512, heaps
            print(f"OK    8 ciclos seguidos sin fuga de memoria (libre: {heaps[-1]} bytes)")
            assert not [x for x in b.log if re.search(r"Guru|abort\(\)|panic|Backtrace", x)]
            print("OK    sin reinicios ni errores")
        except AssertionError as e:
            print("FALLA", e)
            sys.exit(1)
        finally:
            b.p.kill()


if __name__ == "__main__":
    main()
