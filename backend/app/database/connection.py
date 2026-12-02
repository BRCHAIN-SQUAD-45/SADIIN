
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

# Localiza o arquivo .env dentro da pasta backend
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"

# Carrega as variáveis de ambiente (desabilitado nos testes via SADIIN_DISABLE_DOTENV=1)
if os.getenv("SADIIN_DISABLE_DOTENV") != "1":
    load_dotenv(ENV_PATH)

DB_CONNECT_TIMEOUT_SECONDS = 5


def conectar_banco():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "A variável DATABASE_URL não foi configurada."
        )

    # Limita o tempo de espera para estabelecer a conexão
    return psycopg.connect(database_url, connect_timeout=DB_CONNECT_TIMEOUT_SECONDS)
