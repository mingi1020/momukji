"""AI 호출 창구 - 모먹지? AI 식단 추천용 (Claude 또는 GPT)

- API 키는 코드에 쓰지 않아요. 환경변수로 넣어요.
    GPT(OpenAI) : OPENAI_API_KEY        (PowerShell: setx OPENAI_API_KEY "키")
    Claude      : ANTHROPIC_API_KEY  또는 `ant auth login`
- 어느 회사 AI 를 쓸지: 환경변수 MOGMUKJI_AI_PROVIDER = openai / anthropic
  (안 정하면: OPENAI_API_KEY 만 있으면 openai, 그 밖에는 anthropic)
- 모델은 환경변수 MOGMUKJI_AI_MODEL 로 바꿀 수 있어요. 기본은 회사별로 저렴한 모델.
- 응답은 JSON 스키마(구조화 출력)로 받아서, 항상 파싱 가능한 JSON 이에요.
- 테스트에서는 set_fake() 로 가짜 응답을 넣어 실제 호출(=비용) 없이 검사해요.
"""

import json
import os

DEFAULT_MODELS = {"anthropic": "claude-haiku-5-5", "openai": "gpt-5-mini"}
# 1백만 토큰당 가격 (USD): (입력, 출력). 각 회사 공식 가격표 기준 (2026-12 확인)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5.4-nano": (0.20, 1.25),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o-mini": (0.15, 0.60),
}
MAX_TOKENS = 32000

_fake = None     # 테스트용: 함수(system, messages, schema) -> (dict, usage)


# 앱이 쓰는 환경변수 이름 (키 값은 화면·로그에 절대 찍지 않아요)
ENV_NAMES = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE",
             "MOGMUKJI_AI_PROVIDER", "MOGMUKJI_AI_MODEL")


def load_user_env() -> list:
    """Windows 에 저장한 키(setx 나 [Environment]::SetEnvironmentVariable)를 읽어 와요.
    (2026-12-10 고침) 저장한 값이 '지금 창이 물려받은 값'과 다르면 저장한 값을 써요.
    예전에는 이미 있는 이름은 건너뛰어서, 키를 바꾼 뒤에도 미리 열어 둔 PowerShell 에서 켠 앱은 옛 키를 계속 썼어요.
    부를 때마다 다시 읽어서, 키를 바꾸면 앱을 다시 켜지 않아도 다음 AI 호출부터 새 키를 써요.
    반환: 채우거나 바꾼 이름들 (값은 반환하지 않아요)
    (테스트에서는 MOGMUKJI_NO_USER_ENV=1 로 꺼요: 실제 키를 읽지 않게)"""
    if os.name != "nt" or os.environ.get("MOGMUKJI_NO_USER_ENV") == "1":
        return []
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
    except OSError:
        return []
    changed = []
    with key:
        for name in ENV_NAMES:
            try:
                value, _kind = winreg.QueryValueEx(key, name)
            except OSError:
                continue
            if isinstance(value, str) and value.strip() and os.environ.get(name) != value.strip():
                os.environ[name] = value.strip()
                changed.append(name)
    return changed


class AIError(Exception):
    """화면에 그대로 보여줄 수 있는 안내 문구를 담은 오류"""


def provider() -> str:
    load_user_env()
    p = (os.environ.get("MOGMUKJI_AI_PROVIDER") or "").strip().lower()
    if p in ("openai", "gpt"):
        return "openai"
    if p in ("anthropic", "claude"):
        return "anthropic"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai" if not os.environ.get("ANTHROPIC_API_KEY") else "anthropic"
    # (2026-12-10) 키가 하나도 없으면 기본은 GPT (안내도 GPT 키로). Claude 로그인 정보가 있을 때만 Claude
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_PROFILE") or _has_profile():
        return "anthropic"
    return "openai"


def model_name() -> str:
    return (os.environ.get("MOGMUKJI_AI_MODEL") or DEFAULT_MODELS[provider()]).strip()


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """가격표에 없는 모델은 0 (화면에는 토큰 수만 믿어 주세요)"""
    p_in, p_out = PRICES.get(model, (0.0, 0.0))
    return round(input_tokens / 1_000_000 * p_in + output_tokens / 1_000_000 * p_out, 6)


def set_fake(func) -> None:
    """테스트용 가짜 응답 함수를 넣는다 (None 이면 실제 호출로 돌아가요)"""
    global _fake
    _fake = func


def available() -> tuple:
    """(쓸 수 있는지, 안내 문구). 패키지가 없거나 키·로그인 정보를 찾을 수 없으면 False"""
    if _fake is not None:
        return True, ""
    if provider() == "openai":
        try:
            import openai  # noqa: F401
        except ImportError:
            return False, "GPT 를 쓰려면 openai 패키지가 필요해요. (pip install openai)"
        if os.environ.get("OPENAI_API_KEY"):
            return True, ""
        return False, "GPT 키가 설정되지 않았어요. OPENAI_API_KEY 환경변수를 넣어 주세요."
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False, "AI 기능을 쓰려면 anthropic 패키지가 필요해요. (pip install anthropic)"
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True, ""
    if os.environ.get("ANTHROPIC_PROFILE") or _has_profile():
        return True, ""
    return False, ("AI 키가 설정되지 않았어요. GPT 는 OPENAI_API_KEY, Claude 는 'ant auth login' 또는 "
                   "ANTHROPIC_API_KEY 환경변수를 넣어 주세요.")


def _has_profile() -> bool:
    """`ant auth login` 이 저장한 로그인 정보가 있는지 (내용은 읽지 않고 폴더만 확인해요)"""
    folder = os.path.join(os.path.expanduser("~"), ".config", "anthropic")
    return os.path.isdir(folder) and bool(os.listdir(folder))


def image_part(data_b64: str, media_type: str = "image/jpeg") -> dict:
    """사진 한 장을 메시지 content 에 넣는 공통 모양. 보낼 때 회사별(Claude/GPT) 형식으로 바꿔요"""
    return {"type": "image", "media_type": media_type, "data": data_b64}


def text_part(text: str) -> dict:
    return {"type": "text", "text": text}


def _content_anthropic(content):
    if isinstance(content, str):
        return content
    out = []
    for p in content:
        if p.get("type") == "image" and "data" in p:
            out.append({"type": "image", "source": {"type": "base64", "media_type": p["media_type"], "data": p["data"]}})
        elif p.get("type") == "text":
            out.append({"type": "text", "text": p["text"]})
        else:
            out.append(p)
    return out


def _content_openai(content):
    if isinstance(content, str):
        return content
    out = []
    for p in content:
        if p.get("type") == "image" and "data" in p:
            out.append({"type": "input_image", "image_url": f"data:{p['media_type']};base64,{p['data']}"})
        elif p.get("type") == "text":
            out.append({"type": "input_text", "text": p["text"]})
        else:
            out.append(p)
    return out


def call_json(system: str, messages: list, schema: dict, max_tokens: int = MAX_TOKENS) -> tuple:
    """AI 를 한 번 부르고 (JSON 딕셔너리, 사용량, 대화에 다시 넣을 응답) 을 돌려준다.
    messages = [{"role": "user"|"assistant", "content": ...}] / 사용량 = {"model", "input_tokens", "output_tokens", "cost_usd"}
    실패하면 AIError(안내 문구)"""
    model = model_name()
    if _fake is not None:
        data, usage = _fake(system, messages, schema)
        usage = dict({"model": model, "input_tokens": 0, "output_tokens": 0}, **usage)
        usage["cost_usd"] = cost_usd(usage["model"], usage["input_tokens"], usage["output_tokens"])
        return data, usage, json.dumps(data, ensure_ascii=False)
    if provider() == "openai":
        text, usage, content = _call_openai(model, system, messages, schema, max_tokens)
    else:
        text, usage, content = _call_anthropic(model, system, messages, schema, max_tokens)
    usage["cost_usd"] = cost_usd(model, usage["input_tokens"], usage["output_tokens"])
    try:
        data = json.loads(text)
    except ValueError as e:
        raise AIError("AI 응답을 읽지 못했어요. 다시 시도해 주세요.") from e
    return data, usage, content


# ---------------------------------------------------------------- Claude (Anthropic)
def _call_anthropic(model, system, messages, schema, max_tokens) -> tuple:
    try:
        import anthropic
    except ImportError as e:
        raise AIError("AI 기능을 쓰려면 anthropic 패키지가 필요해요. (pip install anthropic)") from e
    client = anthropic.Anthropic()
    try:
        # 출력이 길 수 있어서 스트리밍으로 받고 마지막에 한 번에 모아요 (요청 시간 초과 방지)
        with client.messages.stream(
            model=model, max_tokens=max_tokens, system=system,
            messages=[{"role": m["role"], "content": _content_anthropic(m["content"])} for m in messages],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        ) as stream:
            response = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise AIError("AI 키가 올바르지 않아요. 키를 다시 확인해 주세요.") from e
    except anthropic.PermissionDeniedError as e:
        raise AIError("이 키로는 AI 모델을 쓸 수 없어요. 계정 권한을 확인해 주세요.") from e
    except anthropic.NotFoundError as e:
        raise AIError(f"모델 '{model}'을(를) 찾을 수 없어요. MOGMUKJI_AI_MODEL 값을 확인해 주세요.") from e
    except anthropic.RateLimitError as e:
        raise AIError("AI 요청이 잠시 너무 많아요. 조금 뒤에 다시 시도해 주세요.") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"AI 서버 오류가 났어요 ({e.status_code}). 잠시 뒤 다시 시도해 주세요.") from e
    except anthropic.APIConnectionError as e:
        raise AIError("AI 서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.") from e
    u = response.usage
    usage = {"model": model, "input_tokens": int(u.input_tokens or 0), "output_tokens": int(u.output_tokens or 0)}
    if response.stop_reason == "refusal":
        raise AIError("AI 가 이 요청에 답하지 않았어요. 조건을 바꿔 다시 시도해 주세요.")
    if response.stop_reason == "max_tokens":
        raise AIError("식단이 너무 길어서 AI 응답이 잘렸어요. 기간을 줄여 다시 시도해 주세요.")
    text = next((b.text for b in response.content if b.type == "text"), "")
    return text, usage, response.content


# ---------------------------------------------------------------- GPT (OpenAI, Responses API)
def _call_openai(model, system, messages, schema, max_tokens) -> tuple:
    try:
        import openai
    except ImportError as e:
        raise AIError("GPT 를 쓰려면 openai 패키지가 필요해요. (pip install openai)") from e
    client = openai.OpenAI()
    extra = {"reasoning": {"effort": "low"}} if model.startswith(("gpt-5", "o")) else {}   # 생각을 짧게 (비용 절약)
    try:
        response = client.responses.create(
            model=model,
            instructions=system,
            input=[{"role": m["role"], "content": _content_openai(m["content"])} for m in messages],
            text={"format": {"type": "json_schema", "name": "mogmukji_output", "schema": schema, "strict": True}},
            max_output_tokens=max_tokens,
            store=False,                 # 요청 내용을 OpenAI 쪽에 저장하지 않아요
            **extra,
        )
    except openai.AuthenticationError as e:
        raise AIError("GPT 키가 올바르지 않아요. OPENAI_API_KEY 를 다시 확인해 주세요.") from e
    except openai.PermissionDeniedError as e:
        raise AIError("이 키로는 GPT 모델을 쓸 수 없어요. 계정 권한을 확인해 주세요.") from e
    except openai.NotFoundError as e:
        raise AIError(f"모델 '{model}'을(를) 찾을 수 없어요. MOGMUKJI_AI_MODEL 값을 확인해 주세요.") from e
    except openai.RateLimitError as e:
        raise AIError("GPT 요청이 너무 많거나 크레딧이 부족해요. 잠시 뒤 다시 시도하거나 결제 상태를 확인해 주세요.") from e
    except openai.BadRequestError as e:
        raise AIError(f"GPT 가 요청 형식을 받아들이지 않았어요: {getattr(e, 'message', e)}") from e
    except openai.APIStatusError as e:
        raise AIError(f"GPT 서버 오류가 났어요 ({e.status_code}). 잠시 뒤 다시 시도해 주세요.") from e
    except openai.APIConnectionError as e:
        raise AIError("GPT 서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.") from e
    u = response.usage
    usage = {"model": model, "input_tokens": int(getattr(u, "input_tokens", 0) or 0),
             "output_tokens": int(getattr(u, "output_tokens", 0) or 0)}
    for item in response.output or []:
        for part in getattr(item, "content", None) or []:
            if getattr(part, "type", "") == "refusal":
                raise AIError("GPT 가 이 요청에 답하지 않았어요. 조건을 바꿔 다시 시도해 주세요.")
    if response.status == "incomplete":
        reason = getattr(response.incomplete_details, "reason", "")
        if reason == "max_output_tokens":
            raise AIError("식단이 너무 길어서 GPT 응답이 잘렸어요. 기간을 줄여 다시 시도해 주세요.")
        raise AIError(f"GPT 응답이 끝나지 않았어요 ({reason}). 다시 시도해 주세요.")
    text = response.output_text or ""
    return text, usage, text      # 다시 요청할 때는 받은 JSON 글자를 assistant 메시지로 넣어요
