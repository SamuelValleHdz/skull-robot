#!/usr/bin/env python3
"""Script interactivo de pruebas y calibración física para los servos del ESP32."""

import glob
import sys
import time
from typing import Optional
import serial
import yaml


def load_config_port() -> tuple[str, int]:
    """Carga configuración por defecto de config/config.yaml con fallback seguro."""
    port = "/dev/ttyUSB0"
    baud = 115200
    try:
        with open("config/config.yaml", "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            port = cfg.get("servos", {}).get("serial_port", port)
            baud = cfg.get("servos", {}).get("baudrate", baud)
    except Exception:
        pass
    return port, baud


def detect_serial_port(preferred_port: str) -> Optional[str]:
    """Valida el puerto preferido o busca puertos compatibles."""
    ports = glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")
    if preferred_port in ports:
        return preferred_port
    return ports[0] if ports else None


def main() -> None:
    pref_port, baud = load_config_port()
    port = detect_serial_port(pref_port)

    if not port:
        print("[ERROR] No se detecto ningun ESP32 conectado en /dev/ttyUSB* o /dev/ttyACM*")
        print("[INFO] Revisa la conexion USB y permisos con: sudo usermod -a -G dialout $USER")
        sys.exit(1)

    print(f"[INFO] Conectando a {port} a {baud} baudios...")
    try:
        ser = serial.Serial(port, baudrate=baud, timeout=1.0)
        time.sleep(2.0)  # Esperar reinicio tras abrir DTR/RTS
        ser.reset_input_buffer()
        print("[SUCCESS] Conexion serial establecida con el ESP32.")
    except Exception as e:
        print(f"[ERROR] No se pudo abrir el puerto {port}: {e}")
        sys.exit(1)

    try:
        while True:
            print("\n" + "=" * 45)
            print("       BANCO DE PRUEBAS - SKULL SERVOS       ")
            print("=" * 45)
            print("1. Probar Expresiones ([feliz], [triste], etc.)")
            print("2. Test de Boca (M: 0 a 60°)")
            print("3. Test de Cejas (CI / CD: 0 a 180°)")
            print("4. Enviar angulos directos manuales (M,CI,CD)")
            print("5. Detonar Autodiagnostico de hardware (TEST)")
            print("6. Mandar a NEUTRAL")
            print("0. Salir")
            print("=" * 45)

            op = input("Elige una opcion [0-6]: ").strip()

            if op == "0":
                print("[INFO] Regresando a neutral y saliendo...")
                ser.write(b"EXPR:neutral\n")
                time.sleep(0.3)
                break

            elif op == "1":
                print("\nExpresiones disponibles: [neutral], [feliz], [triste], [enojado], [sorprendido]")
                exp = input("Escribe el nombre de la expresion: ").strip().lower()
                cmd = f"EXPR:{exp}\n"
                ser.write(cmd.encode("utf-8"))
                time.sleep(0.1)

            elif op == "2":
                deg = input("Ingresa apertura de boca (0 a 60°): ").strip()
                try:
                    val = max(0, min(60, int(deg)))
                    ser.write(f"M:{val}\n".encode("utf-8"))
                except ValueError:
                    print("[WARNING] Ingresa un numero entero valido.")

            elif op == "3":
                ci = input("Angulo Ceja Izquierda (0 a 180°): ").strip()
                cd = input("Angulo Ceja Derecha (0 a 180°): ").strip()
                try:
                    val_ci = max(0, min(180, int(ci)))
                    val_cd = max(0, min(180, int(cd)))
                    ser.write(f"CI:{val_ci},CD:{val_cd}\n".encode("utf-8"))
                except ValueError:
                    print("[WARNING] Ingresa valores numericos validos.")

            elif op == "4":
                raw = input("Escribe linea de comando (ej. M:30,CI:120,CD:70): ").strip()
                ser.write(f"{raw}\n".encode("utf-8"))

            elif op == "5":
                print("[INFO] Enviando comando de autodiagnostico...")
                ser.write(b"TEST\n")

            elif op == "6":
                ser.write(b"EXPR:neutral\n")

            # Leer respuestas del ESP32 si las hay
            time.sleep(0.1)
            while ser.in_waiting > 0:
                line = ser.readline().decode("utf-8", errors="replace").strip()
                if line:
                    print(f"  [ESP32] -> {line}")

    except KeyboardInterrupt:
        print("\n[INFO] Interrupcion detectada. Regresando a neutral...")
        ser.write(b"EXPR:neutral\n")
        time.sleep(0.2)
    finally:
        ser.close()
        print("[SUCCESS] Puerto cerrado limpiamente.")


if __name__ == "__main__":
    main()
