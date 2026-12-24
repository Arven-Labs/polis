"""Configurações do polis.

Tudo que varia entre ambientes vem de variáveis de ambiente (ver `.env.example`).
Falha fechada: sem `DJANGO_SECRET_KEY` o projeto não sobe, e `DEBUG` é falso
a menos que `DJANGO_DEBUG` seja definido explicitamente.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    raise ImproperlyConfigured("A variável de ambiente DJANGO_SECRET_KEY é obrigatória.")

DEBUG = os.environ.get("DJANGO_DEBUG", "").lower() in {"1", "true"}

ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h]

INSTALLED_APPS = [
    "config.apps.PolisAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "apps.sources",
    "apps.elections",
    "apps.legislature",
    "apps.operators",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "polis"),
        "USER": os.environ.get("POSTGRES_USER", "polis"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Nome que o app autenticador mostra para o TOTP (ADR 0019).
OTP_TOTP_ISSUER = "polis"

# Normalizador de cada conjunto coletado, que o agendador chama depois de cada coleta
# bem-sucedida (ADR 0023): "fonte/conjunto" -> caminho da função `normalize_latest(dataset)`.
# Fica aqui para `apps.sources` não importar os apps que normalizam.
NORMALIZERS = {
    "tse/consulta-cand-2026": "apps.elections.normalization.normalize_latest",
    # Os votos por candidato e turno ligam-se às candidaturas já normalizadas (ADR 0039).
    "tse/votacao-candidato-munzona-2026": "apps.elections.votes_normalization.normalize_latest",
    "camara/deputados": "apps.legislature.normalization.normalize_latest",
    # A identidade dos deputados do arquivo em massa (ADR 0047) só preenche campos internos do
    # `Deputy` já existente; tem normalizador próprio para não acoplar o roster ao CSV.
    "camara/deputados-identidade": (
        "apps.legislature.deputy_identity_normalization.normalize_latest"
    ),
    # Os dois conjuntos de votações da Câmara têm uma normalização só, que lê a carga mais
    # recente de cada um (ADR 0031).
    "camara/votacoes-2026": "apps.legislature.camara_voting_normalization.normalize_latest",
    "camara/votos-2026": "apps.legislature.camara_voting_normalization.normalize_latest",
    # Cada arquivo de proposições das votações é normalizado sozinho (ADR 0033).
    "camara/votacoes-proposicoes-2026": (
        "apps.legislature.camara_proposition_normalization.normalize_latest"
    ),
    "camara/votacoes-objetos-2026": (
        "apps.legislature.camara_proposition_normalization.normalize_latest"
    ),
    # As tramitações das proposições da Câmara têm normalização própria (ADR 0034).
    "camara/proposicoes-tramitacoes-2026": (
        "apps.legislature.camara_tramitacao_normalization.normalize_latest"
    ),
    "senado/senadores": "apps.legislature.senate_normalization.normalize_latest",
    # A identidade dos senadores (ADR 0047): o detalhe por código preenche os 3 campos internos
    # do `Senator` existente; normalizador próprio para não acoplar a lista ao detalhe.
    "senado/senadores-identidade": (
        "apps.legislature.senator_identity_normalization.normalize_latest"
    ),
    "senado/votacoes": "apps.legislature.senate_voting_normalization.normalize_latest",
    "senado/processos": "apps.legislature.senate_process_normalization.normalize_latest",
    # Os informes dos processos têm normalização própria, chave (processo, informe) (ADR 0037).
    "senado/informes": "apps.legislature.senate_step_normalization.normalize_latest",
}

# Conjuntos cuja normalização efetiva retiradas pedidas pela fonte (ADR 0026). Se a normalização
# deles é recusada, as retiradas ficam paradas, e o alerta (`apps.sources.alerts`) diz isso.
# Chave como em `NORMALIZERS` ("fonte/conjunto"); fica aqui pelo mesmo motivo.
RETIREMENT_DATASETS = frozenset({"tse/consulta-cand-2026", "camara/deputados-identidade"})

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# Onde o `collectstatic` junta os arquivos do admin para o proxy servir (imagem de produção).
STATIC_ROOT = BASE_DIR / "staticfiles"

# Produção atrás de um proxy com TLS (ADR 0011). Tudo por variável de ambiente e, sem variável,
# o comportamento é o de desenvolvimento. Valor inválido recusa subir, como a SECRET_KEY vazia.
_LIGADO = {"1", "true"}
_HTTPS = os.environ.get("DJANGO_HTTPS", "").lower() in _LIGADO
SESSION_COOKIE_SECURE = _HTTPS
CSRF_COOKIE_SECURE = _HTTPS

# Só com o proxy na frente: ele precisa SOBRESCREVER `X-Forwarded-Proto` e ser o único caminho
# até o Django, senão um cliente forja o cabeçalho e finge falar HTTPS.
SECURE_PROXY_SSL_HEADER = None
if os.environ.get("DJANGO_BEHIND_PROXY", "").lower() in _LIGADO:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# HSTS "gruda" no navegador: fica 0 (desligado) até o dono decidir.
_HSTS = os.environ.get("DJANGO_HSTS_SECONDS", "0")
if not _HSTS.isascii() or not _HSTS.isdigit():
    raise ImproperlyConfigured("DJANGO_HSTS_SECONDS deve ser um inteiro não negativo.")
SECURE_HSTS_SECONDS = int(_HSTS)

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]
if not all(o.startswith(("https://", "http://")) for o in CSRF_TRUSTED_ORIGINS):
    raise ImproperlyConfigured(
        "DJANGO_CSRF_TRUSTED_ORIGINS: cada origem precisa começar com https:// ou http://."
    )

# Webhook do alerta ativo (Sessão 76). Vazio = alerta desligado. A URL costuma carregar o segredo
# (token, tópico), então a mensagem de erro não a mostra.
ALERT_WEBHOOK_URL = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
if ALERT_WEBHOOK_URL:
    _alert_url = urlsplit(ALERT_WEBHOOK_URL)
    if _alert_url.scheme != "https" or not _alert_url.hostname:
        raise ImproperlyConfigured(
            "ALERT_WEBHOOK_URL: precisa ser uma URL https com host (o valor não é mostrado)."
        )

# Ping externo do agendador (P-29, ADR 0043). Vazio = desligado. A URL é o segredo: quem a tem
# mantém o aviso verde com o servidor caído. Valor inválido NÃO impede subir (diferente do
# webhook): a coleta inteira pararia por um erro de digitação, com o agendador ainda `healthy`;
# quem recusa o formato é `apps/sources/heartbeat.py`, a cada volta, com aviso no log.
HEARTBEAT_PING_URL = os.environ.get("HEARTBEAT_PING_URL", "").strip()

# Arquivo de batimento do backup, que o laço do `backup` renova após cada sucesso e o agendador lê
# (volume compartilhado, só leitura aqui; `apps/sources/backup_alert.py`). Vazio = o aviso do
# backup parado fica DESLIGADO (desenvolvimento e testes); o `compose.prod.yaml` o fixa.
BACKUP_HEARTBEAT_PATH = os.environ.get("BACKUP_BATIMENTO", "").strip()

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}
