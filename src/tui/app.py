"""
Orquestador central de la TUI interactiva para Skull Robot.
Gestiona el bucle de eventos, navegación entre vistas y coordinación de los motores.
"""
import asyncio
import os
import sys
from typing import Optional

from src.common.config import AppConfig, load_config
from src.common.types import ServoCommand, SingTelemetry, VoiceChatTelemetry
from src.common.logger import configure_tui_logging, get_tui_logs
from src.brain.mic_listener import MicListener
from src.brain.speech_pipeline import SpeechPipeline
from src.brain.stt_engine import STTEngine
from src.brain.voice_catalog import VOICE_CATALOG, VoiceProfile, get_next_profile
from src.controller.sing_engine import SingEngine
from src.controller.skull_controller import SkullRobotController
from src.controller.transport import MockTransport
from src.tui.layout import GlobalLayout
from src.tui.terminal import RawTerminal
from src.tui.views.sing_view import render_sing_lines
from src.tui.views.voice_chat_view import render_voice_chat_lines
from src.tui.views.voices_view import render_voices_lines


class SkullTUIApp:
    """Aplicación principal de consola unificada."""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or load_config("config/config.yaml")
        self.active_view = 1            # 1: Voice Chat, 2: Canto, 3: Voces
        self.voices_cursor = 0
        self.running = False
        self._last_frame: str = ""


        # Estado de perfil de voz
        self.active_profile = VOICE_CATALOG[0]
        # Si config tiene edge_tts o piper configurado, buscar perfil afín
        for p in VOICE_CATALOG:
            if p.engine == self.config.tts.engine:
                self.active_profile = p
                break

        # Telemetría de vistas
        self.sing_telemetry = SingTelemetry()
        self.voice_telemetry = VoiceChatTelemetry(
            tts_engine=self.active_profile.engine,
            tts_profile=self.active_profile.name,
            llm_model=self.config.llm.model,
            mic_energy_threshold=self.config.mic.energy_threshold,
            max_mouth=self.config.servos.mouth.max,
        )

        # Subsistemas
        self.controller: Optional[SkullRobotController] = None
        self.sing_engine: Optional[SingEngine] = None
        self.stt: Optional[STTEngine] = None
        self.mic: Optional[MicListener] = None
        self.pipeline: Optional[SpeechPipeline] = None

        # Tareas en segundo plano
        self._sing_task: Optional[asyncio.Task] = None
        self._voice_task: Optional[asyncio.Task] = None
        self._hw_status = "Iniciando..."

    async def initialize(self) -> None:
        """Inicializa hardware compartido y subsistemas conversacionales."""
        configure_tui_logging("logs/skull.log")

        self.controller = SkullRobotController(self.config)
        await self.controller.initialize()

        is_mock = isinstance(self.controller.transport, MockTransport)
        self._hw_status = "MOCK" if is_mock else f"SERIAL ({self.config.servos.serial_port})"
        self.voice_telemetry.transport_status = self._hw_status

        # Inicializar cerebro de voz
        self.stt = STTEngine(self.config.stt)
        self.mic = MicListener(self.config.mic)
        self.pipeline = SpeechPipeline(self.config)
        await self.pipeline.initialize()

        # Iniciar captura de micrófono
        await self.mic.start()

        # Inicializar motor de canto desacoplado
        self.sing_engine = SingEngine(
            config=self.config,
            enable_bench=True,
            on_telemetry=self._on_sing_telemetry,
        )
        self.sing_engine.controller = self.controller

    def _on_sing_telemetry(self, t: SingTelemetry) -> None:
        """Callback de telemetría emitido a 50 Hz por SingEngine."""
        self.sing_telemetry = t

    def switch_voice(self, profile: VoiceProfile) -> None:
        """Cambia el perfil de voz en caliente en el motor TTS."""
        self.active_profile = profile
        if self.pipeline:
            self.pipeline.switch_voice_profile(profile)
        self.voice_telemetry.tts_engine = profile.engine
        self.voice_telemetry.tts_profile = profile.name

    async def _voice_chat_worker(self) -> None:
        """Bucle en background para la conversación interactiva con Dr. Bones."""
        if not self.mic or not self.stt or not self.pipeline or not self.controller:
            return

        exit_words = {"salir", "exit", "adiós", "adios", "bye", "quit"}

        try:
            while self.running:
                if self.active_view != 1 or self.voice_telemetry.is_muted:
                    await asyncio.sleep(0.1)
                    continue

                # 1. Escuchando
                self.voice_telemetry.state_label = "ESCUCHANDO"
                try:
                    audio = await self.mic.listen_sentence()
                except asyncio.CancelledError:
                    break

                if audio is None or len(audio) == 0:
                    continue

                # Pausar captura mientras procesamos (anti-eco)
                self.mic.pause_listening()

                try:
                    # 2. Transcribiendo (STT)
                    self.voice_telemetry.state_label = "PROCESANDO_STT"
                    t0 = asyncio.get_running_loop().time()
                    user_text = await self.stt.transcribe(audio)

                    if not user_text or not user_text.strip():
                        continue

                    self.voice_telemetry.last_user_prompt = user_text
                    stt_ms = (asyncio.get_running_loop().time() - t0) * 1000.0

                    cleaned = user_text.strip().lower().rstrip(".,!?")
                    if cleaned in exit_words:
                        self.running = False
                        break
                    if cleaned in {"reiniciar", "olvida todo", "olvidalo", "nueva charla"}:
                        self.pipeline.reset_history()
                        self.voice_telemetry.last_robot_reply = "(Memoria reiniciada por el usuario)"
                        continue

                    # 3. Pensando respuesta (LLM)
                    self.voice_telemetry.state_label = "PENSANDO_LLM"
                    full_reply_parts = []
                    playback_task: Optional[asyncio.Task] = None

                    # 4. Síntesis y streaming de oraciones (TTS + Servos)
                    async for chunk in self.pipeline.process_text_prompt(user_text, play_audio_locally=False):
                        self.voice_telemetry.state_label = "HABLANDO"
                        self.voice_telemetry.current_emotion = chunk.emotion.value

                        # Esperar que la frase anterior termine
                        if playback_task and not playback_task.done():
                            await playback_task

                        # Articular servos y reproducir frase
                        playback_task = asyncio.create_task(self.controller.play_audio_and_move(chunk))

                    if playback_task and not playback_task.done():
                        await playback_task

                    # Resumen de respuesta
                    if self.pipeline.conversation_history:
                        last_msg = self.pipeline.conversation_history[-1]
                        if last_msg.get("role") == "assistant":
                            self.voice_telemetry.last_robot_reply = last_msg.get("content", "")

                    self.voice_telemetry.latency_summary = f"Whisper: {stt_ms:.0f}ms | Turno completado"

                except asyncio.CancelledError:
                    break
                except Exception as e:
                    self.voice_telemetry.last_robot_reply = f"[Error en turno: {e}]"
                finally:
                    await asyncio.sleep(0.2)
                    if not self.voice_telemetry.is_muted and self.active_view == 1:
                        self.mic.resume_listening()
                    self.voice_telemetry.state_label = "ESCUCHANDO"
                    self.voice_telemetry.mouth = 0
        except asyncio.CancelledError:
            pass

    async def _start_active_mode(self) -> None:
        """Activa o suspende los motores según la vista seleccionada."""
        if self.active_view == 2:
            # Modo Canto activo: apagar/pausar completamente el chat de voz
            if self._voice_task and not self._voice_task.done():
                self._voice_task.cancel()
                self._voice_task = None
            if self.mic:
                self.mic.pause_listening()
            if self.controller:
                await self.controller.to_neutral()
            self.voice_telemetry.state_label = "EN PAUSA"
            if self._sing_task is None or self._sing_task.done():
                self._sing_task = asyncio.create_task(self.sing_engine.run())
        elif self.active_view == 1:
            # Modo Voice Chat activo: apagar canto y reanudar chat
            if self.sing_engine:
                self.sing_engine.stop()
            if self._sing_task and not self._sing_task.done():
                self._sing_task.cancel()
                self._sing_task = None
            if self.controller:
                await self.controller.to_neutral()
            if self.mic:
                self.mic.resume_listening()
            if self._voice_task is None or self._voice_task.done():
                self._voice_task = asyncio.create_task(self._voice_chat_worker())
        else:
            # Vista Voces: pausar ambos
            if self.sing_engine:
                self.sing_engine.stop()
            if self._sing_task and not self._sing_task.done():
                self._sing_task.cancel()
                self._sing_task = None
            if self._voice_task and not self._voice_task.done():
                self._voice_task.cancel()
                self._voice_task = None
            if self.mic:
                self.mic.pause_listening()
            if self.controller:
                await self.controller.to_neutral()

    async def run(self) -> None:
        """Bucle visual a 10 FPS y procesamiento de entradas de teclado."""
        self.running = True
        await self.initialize()

        # Iniciar modo por defecto (Voice Chat)
        await self._start_active_mode()

        with RawTerminal() as term:
            # Entrar en alternate screen y limpiar pantalla
            sys.stdout.write("\033[?1049h\033[2J\033[H")
            sys.stdout.flush()

            try:
                while self.running:
                    # 1. Leer teclado
                    key = term.get_key()
                    if key:
                        if key in ("q", "Q", "\x03"):
                            self.running = False
                            break
                        elif key == "1" and self.active_view != 1:
                            self.active_view = 1
                            self._last_frame = ""
                            sys.stdout.write("\033[2J\033[H")
                            await self._start_active_mode()
                        elif key == "2" and self.active_view != 2:
                            self.active_view = 2
                            self._last_frame = ""
                            sys.stdout.write("\033[2J\033[H")
                            await self._start_active_mode()
                        elif key == "3" and self.active_view != 3:
                            self.active_view = 3
                            self._last_frame = ""
                            sys.stdout.write("\033[2J\033[H")
                            await self._start_active_mode()
                        elif key in ("c", "C", "\x0c"):
                            self._last_frame = ""
                            sys.stdout.write("\033[2J\033[H")
                        elif key in ("v", "V"):
                            next_prof = get_next_profile(self.active_profile.id)
                            self.switch_voice(next_prof)
                            self._last_frame = ""



                        # Atajos contextuales
                        if self.active_view == 1:
                            if key in ("m", "M"):
                                self.voice_telemetry.is_muted = not self.voice_telemetry.is_muted
                                if self.voice_telemetry.is_muted:
                                    if self.mic:
                                        self.mic.pause_listening()
                                else:
                                    if self.mic:
                                        self.mic.resume_listening()
                            elif key in ("r", "R") and self.pipeline:
                                self.pipeline.reset_history()
                                self.voice_telemetry.last_robot_reply = "(Memoria reiniciada)"
                        elif self.active_view == 2 and self.sing_engine:
                            if key in ("d", "D", "\t"):
                                self.sing_engine.cycle_device()
                            elif key in ("b", "B"):
                                self.sing_engine.toggle_bench()
                            elif key == "V":
                                self.sing_engine.adjust_voice_threshold(0.0005)
                            elif key == "v":
                                self.sing_engine.adjust_voice_threshold(-0.0005)
                            elif key == "A":
                                self.sing_engine.adjust_vad_threshold(0.05)
                            elif key == "a":
                                self.sing_engine.adjust_vad_threshold(-0.05)
                            elif key == "C":
                                self.sing_engine.adjust_side_cancel(0.05)
                            elif key == "c":
                                self.sing_engine.adjust_side_cancel(-0.05)
                            elif key == "S":
                                self.sing_engine.adjust_mouth_curve(0.05)
                            elif key == "s":
                                self.sing_engine.adjust_mouth_curve(-0.05)
                            elif key == "M":
                                self.sing_engine.adjust_vibrato_depth(0.02)
                            elif key == "m":
                                self.sing_engine.adjust_vibrato_depth(-0.02)
                        elif self.active_view == 3:
                            if key in ("UP", "k", "K"):
                                self.voices_cursor = max(0, self.voices_cursor - 1)
                            elif key in ("DOWN", "j", "J"):
                                self.voices_cursor = min(len(VOICE_CATALOG) - 1, self.voices_cursor + 1)
                            elif key in ("\n", "\r", " "):
                                self.switch_voice(VOICE_CATALOG[self.voices_cursor])

                    # 2. Renderizar panel central según vista
                    if self.active_view == 1:
                        view_title = "Dr. Bones Voice Chat"
                        center_lines = render_voice_chat_lines(self.voice_telemetry)
                        footer = " Controles: [1-3] Vistas | [V] Cambiar Voz | [M] Mute Mic | [R] Reset Memoria | [Q] Salir"
                    elif self.active_view == 2:
                        view_title = "Modo Canto (DSP/LRC)"
                        center_lines = render_sing_lines(self.sing_telemetry)
                        footer = " Controles: [1-3] Vistas | [D] Salida Audio | [B] Bench | [V/A/C/S/M] Ajustes | [Q] Salir"
                    else:
                        view_title = "Catálogo de Voces"
                        center_lines = render_voices_lines(self.active_profile.id, self.voices_cursor)
                        footer = " Controles: [1-3] Vistas | [↑/↓] Navegar | [ENTER] Activar Perfil | [Q] Salir"

                    # 3. Dibujar marco global con logs del sistema
                    recent_logs = get_tui_logs(max_lines=3)
                    frame = GlobalLayout.render(
                        active_view_idx=self.active_view,
                        view_title=view_title,
                        hw_status=self._hw_status,
                        active_voice_name=self.active_profile.name,
                        center_lines=center_lines,
                        custom_footer=footer,
                        log_lines=recent_logs,
                    )

                    # Redibujado inteligente: solo emitir si el contenido cambió
                    if frame != self._last_frame:
                        sys.stdout.write(frame)
                        sys.stdout.flush()
                        self._last_frame = frame

                    await asyncio.sleep(0.10)  # 10 FPS (100 ms)


            finally:
                # Salir de alternate screen y mostrar cursor
                sys.stdout.write("\033[?1049l\033[?25h\n")
                sys.stdout.flush()

                if self.sing_engine:
                    self.sing_engine.stop()
                if self._sing_task and not self._sing_task.done():
                    self._sing_task.cancel()
                if self._voice_task and not self._voice_task.done():
                    self._voice_task.cancel()
                if self.mic:
                    await self.mic.stop()
                if self.controller:
                    await self.controller.to_neutral()
                    await self.controller.shutdown()

                print("[SUCCESS] Sistema cerrado limpiamente. Servos en posición neutral.")
