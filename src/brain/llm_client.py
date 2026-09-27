"""Cliente asíncrono para LM Studio usando la API compatible con OpenAI."""
import asyncio
import logging
from typing import AsyncGenerator, List, Dict, Optional
from openai import AsyncOpenAI

from src.common.config import LLMConfig
from src.common.logger import setup_logger

SYSTEM_PROMPT = """Eres la cabeza de un robot animatrónico parlanchín y carismático.
REGLA CRÍTICA Y OBLIGATORIA:
Tu respuesta DEBE iniciar EXACTAMENTE con una sola etiqueta de emoción entre corchetes, elegida entre:
[feliz], [triste], [enojado], [sorprendido] o [neutral].

Ejemplo:
[feliz] ¡Hola humano! Qué gusto verte hoy. ¿En qué nos vamos a divertir?

Instrucciones de estilo:
- Responde siempre en español.
- Mantén respuestas ágiles, conversacionales y directas (1 a 3 oraciones máximo por turno).
- No uses emojis ni formatos extraños de markdown.
"""


class LMStudioClient:
    """Cliente para interactuar con modelos locales alojados en LM Studio."""

    def __init__(self, config: LLMConfig, logger: Optional[logging.Logger] = None):
        self.config = config
        self.logger = logger or setup_logger("brain.llm")
        self.client = AsyncOpenAI(
            base_url=self.config.base_url,
            api_key=self.config.api_key,
            timeout=float(self.config.timeout_seconds),
        )

    async def check_connection(self) -> bool:
        """Verifica si el servidor de LM Studio está activo y lista los modelos cargados."""
        try:
            models_response = await self.client.models.list()
            model_ids = [m.id for m in models_response.data]
            self.logger.info(f"[SUCCESS] Conexión exitosa con LM Studio ({self.config.base_url})")
            self.logger.info(f"[INFO] Modelos detectados en LM Studio: {model_ids}")

            if self.config.model not in model_ids:
                self.logger.warning(
                    f"[WARNING] El modelo '{self.config.model}' configurado en config.yaml no está cargado. "
                    f"LM Studio usará el modelo activo por defecto o fallará."
                )
            return True
        except Exception as e:
            self.logger.error(
                f"[ERROR] No se pudo conectar con LM Studio en '{self.config.base_url}'. "
                f"Asegúrate de que LM Studio esté abierto y con el servidor local iniciado. Detalle: {e}"
            )
            return False

    async def stream_tokens(
        self,
        user_message: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> AsyncGenerator[str, None]:
        """
        Envía el mensaje a LM Studio y produce un generador asíncrono con los tokens del stream.
        """
        prompt = self.config.system_prompt if self.config.system_prompt else SYSTEM_PROMPT
        messages = [{"role": "system", "content": prompt}]

        if chat_history:
            messages.extend(chat_history)

        messages.append({"role": "user", "content": user_message})

        try:
            response = await self.client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
                stream=True,
            )

            async for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except Exception as e:
            self.logger.error(f"[ERROR] Excepción durante el streaming de LM Studio: {e}")
            # Si falla la llamada, emitir fallback para no dejar al robot congelado
            yield "[neutral] Lo siento, tuve un problema de conexión con mi modelo interno."
