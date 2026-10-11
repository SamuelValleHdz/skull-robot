"""Orquestador del pipeline de habla: LLM -> Buffer -> Emoción -> TTS -> Cola."""
import asyncio
import logging
from typing import Optional, AsyncGenerator, List, Dict
from src.common.config import AppConfig
from src.common.types import AudioChunk, SpeechSentence, Emotion
from src.common.logger import setup_logger, LatencyTracker
from src.brain.llm_client import LMStudioClient
from src.brain.sentence_buffer import SentenceBuffer
from src.brain.tts_engine import TTSEngine


class SpeechPipeline:
    """
    Coordina la generación de habla en streaming:
    1. Envía prompt a LM Studio con historial conversacional
    2. Bufferiza tokens hasta completar oraciones
    3. Extrae la emoción inicial ([feliz], [triste], etc.)
    4. Envía cada oración al TTS de inmediato
    5. Coloca los AudioChunks en la cola de salida para el controlador
    6. Mantiene la memoria de turnos a corto plazo
    """

    def __init__(
        self,
        config: AppConfig,
        output_queue: Optional[asyncio.Queue] = None,
        robot_speaking_event: Optional[asyncio.Event] = None,
        logger: Optional[logging.Logger] = None,
        max_history_messages: int = 12,
    ):
        self.config = config
        self.logger = logger or setup_logger("brain.pipeline")
        self.output_queue = output_queue or asyncio.Queue()
        self.robot_speaking_event = robot_speaking_event or asyncio.Event()

        self.llm = LMStudioClient(config.llm, logger=self.logger)
        self.tts = TTSEngine(config.tts, config.audio, logger=self.logger)
        self.buffer = SentenceBuffer()
        self.latency_tracker = LatencyTracker(logger=self.logger)

        self.conversation_history: List[Dict[str, str]] = []
        self.max_history_messages = max_history_messages

    def reset_history(self) -> None:
        """Limpia el historial de conversación en memoria."""
        self.conversation_history.clear()
        self.logger.info("[INFO] Memoria de conversación reiniciada.")

    def switch_voice_profile(self, profile) -> bool:
        """Cambia el perfil de voz activo en el motor TTS."""
        return self.tts.switch_profile(profile)


    async def initialize(self) -> bool:
        """Verifica la salud de los servicios externos (LM Studio, etc.)."""
        self.logger.info("[INFO] Inicializando componentes del Brain...")
        llm_ok = await self.llm.check_connection()
        if not llm_ok:
            self.logger.warning("[WARNING] LM Studio no respondió. El pipeline puede fallar si no se levanta el servidor.")
        return llm_ok

    async def process_text_prompt(
        self,
        user_prompt: str,
        play_audio_locally: bool = False,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> AsyncGenerator[AudioChunk, None]:
        """
        Procesa una entrada de texto completa, produciendo AudioChunks a medida que el TTS los termina.
        Si play_audio_locally es True, reproduce de inmediato en la bocina.
        Usa chat_history si se especifica; de lo contrario, usa y actualiza su historial interno.
        """
        self.latency_tracker.start_turn(user_prompt)
        self.buffer.reset()
        self.robot_speaking_event.set()

        first_token = True
        sentences_to_synthesize: asyncio.Queue[SpeechSentence] = asyncio.Queue()
        synth_finished = asyncio.Event()
        accumulated_reply_tokens: List[str] = []

        history_context = chat_history if chat_history is not None else list(self.conversation_history)

        # Tarea productora: LLM streaming -> SentenceBuffer -> sentences_to_synthesize
        async def _llm_worker():
            nonlocal first_token
            try:
                async for token in self.llm.stream_tokens(user_prompt, chat_history=history_context):
                    accumulated_reply_tokens.append(token)
                    if first_token:
                        self.latency_tracker.mark_first_token()
                        first_token = False

                    new_sentences = self.buffer.feed(token)
                    for sent in new_sentences:
                        self.latency_tracker.mark_sentence_ready(sent.sentence_index, sent.text)
                        await sentences_to_synthesize.put(sent)

                # Vaciar remanente al final del stream
                final_sentences = self.buffer.flush()
                for sent in final_sentences:
                    self.latency_tracker.mark_sentence_ready(sent.sentence_index, sent.text)
                    await sentences_to_synthesize.put(sent)

            finally:
                synth_finished.set()

        llm_task = asyncio.create_task(_llm_worker())

        # Consumidor: sentences_to_synthesize -> TTSEngine -> AudioChunk
        try:
            while True:
                # Si la tarea del LLM terminó y la cola está vacía, salimos
                if synth_finished.is_set() and sentences_to_synthesize.empty():
                    break

                try:
                    sentence = await asyncio.wait_for(sentences_to_synthesize.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    continue

                chunk = await self.tts.synthesize(sentence)
                sentences_to_synthesize.task_done()

                if chunk:
                    self.latency_tracker.mark_audio_ready(chunk.sentence_index)
                    await self.output_queue.put(chunk)

                    if play_audio_locally:
                        await self.tts.play_chunk(chunk)

                    yield chunk

            await llm_task

            # Si se usa la memoria interna, registrar el turno completado
            if chat_history is None:
                full_reply = "".join(accumulated_reply_tokens).strip()
                if full_reply:
                    self.conversation_history.append({"role": "user", "content": user_prompt})
                    self.conversation_history.append({"role": "assistant", "content": full_reply})
                    if len(self.conversation_history) > self.max_history_messages:
                        self.conversation_history = self.conversation_history[-self.max_history_messages:]

        finally:
            self.robot_speaking_event.clear()
            self.logger.info("[INFO] Turno de habla completado.")
