"""Small, credential-scoped catalog for the configured CLIProxyAPI server."""
from dataclasses import dataclass, field
import fcntl
from functools import lru_cache
import getpass
import gzip
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit
import warnings

SKILL = Path(__file__).resolve().parents[1]
URL_ENV = "SWARM_RELAY_BASE_URL"
KEY_ENV = "SWARM_RELAY_API_KEY"
TTL = 30 * 60
EFFORTS = ("xhigh", "high", "medium", "low", "minimal", "none")
TIERS = ("fast", "ultrafast")
MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:/+-]{0,190}")


class RelayError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    host: str
    secret: str = field(repr=False)

    @property
    def base_url(self):
        return f"https://{self.host}/v1"


def parse_host(url):
    message = "请输入 HTTPS 中转地址，可含端口和 /v1，不要附带账号、密钥或查询参数。"
    if not isinstance(url, str) or not re.fullmatch(r"[!-~]+", url):
        raise RelayError(message)
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise RelayError(message) from None
    if (parts.scheme != "https" or not parts.hostname or port == 0 or
            not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?", parts.netloc)
            or parts.path not in ("", "/", "/v1", "/v1/") or "?" in url or "#" in url):
        raise RelayError(message)
    return parts.netloc.lower()


def local_config(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "r", encoding="utf-8") as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise RelayError("请检查 config.local.json 的归属和权限，使用本人所有的普通文件和 600 权限。")
            obj = json.load(f)
    except FileNotFoundError:
        return "", ""
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise RelayError("无法读取 config.local.json，请检查文件及 JSON 格式。") from None
    if not isinstance(obj, dict) or set(obj) != {"base_url", "api_key"} or not all(
            isinstance(value, str) for value in obj.values()):
        raise RelayError("config.local.json 只能包含字符串 base_url 和 api_key。")
    return obj["base_url"], obj["api_key"]


@lru_cache(maxsize=1)
def settings():
    # Pin one pair for this process. Never send a saved key to an environment override.
    if URL_ENV in os.environ or KEY_ENV in os.environ:
        url, secret = os.getenv(URL_ENV, ""), os.getenv(KEY_ENV, "")
        if not url or not secret:
            raise RelayError(f"请同时设置 {URL_ENV} 和 {KEY_ENV}，或同时取消这两个环境变量。")
    else:
        url, secret = local_config(SKILL / "config.local.json")
    if secret and not url:
        raise RelayError("请在同一份私人配置中填写 base_url。")
    if not secret:
        if not sys.stderr.isatty():
            raise RelayError(f"缺少中转配置。请在终端临时输入，或设置 {URL_ENV} 和 {KEY_ENV}。用 config 查看帮助。")
        try:
            # stdin may already carry a JSON plan or the question for 'ask'.
            with open("/dev/tty", "r", encoding="utf-8") as tty:
                if not url:
                    print("中转地址（仅本次使用） ", end="", file=sys.stderr, flush=True)
                    url = tty.readline().strip()
                parse_host(url)
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    secret = getpass.getpass("API 密钥（不显示、不保存） ")
        except (OSError, EOFError, getpass.GetPassWarning, KeyboardInterrupt):
            raise RelayError("已取消或终端不支持隐藏输入，未保存配置。") from None
    if not re.fullmatch(r"[!-~]+", secret):
        raise RelayError("中转密钥格式无效。")
    return Settings(parse_host(url), secret)


def configure(args):
    path = SKILL / "config.local.json"
    if args.init:
        try:
            with path.open("x", encoding="utf-8") as f:
                f.write(json.dumps({"base_url": "", "api_key": ""}, indent=2) + "\n")
        except FileExistsError:
            raise RelayError("config.local.json 已存在，未覆盖。") from None
        print(f"已创建空白配置 {path}。请自行填写 base_url 和 api_key。")
        return
    print("默认临时输入，命令结束即失效。用 config --init 创建空白 config.local.json 供手动填写。")
    print(f"也可在当前终端同时设置 {URL_ENV} 和 {KEY_ENV}，优先于私人配置。")
    if sys.stderr.isatty() or path.exists() or URL_ENV in os.environ or KEY_ENV in os.environ:
        settings()
        print("中转地址与密钥格式正确。本次未联网，也未写入配置。")


def request(secret, path, payload=None):
    # No redirects, remote error bodies, or auth data in logs.
    conn = http.client.HTTPSConnection(settings().host, timeout=55, context=ssl.create_default_context())
    headers = {"Authorization": "Bearer " + secret, "Accept": "application/json",
               "Accept-Encoding": "gzip"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    try:
        conn.request("POST" if body else "GET", "/v1/" + path, body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RelayError(f"中转站返回 HTTP {response.status}。")
        source = gzip.GzipFile(fileobj=response) if response.getheader("Content-Encoding") == "gzip" else response
        content = source.read(16 * 1024 * 1024 + 1)
        if len(content) > 16 * 1024 * 1024:
            raise RelayError("中转响应过大。")
        result = json.loads(content)
        if not isinstance(result, dict) or result.get("error"):
            raise RelayError("中转站未返回有效结果。")
        return result
    except (OSError, http.client.HTTPException, EOFError, json.JSONDecodeError, UnicodeError) as exc:
        raise RelayError(f"中转请求失败（{type(exc).__name__}）。") from None
    finally:
        conn.close()


def allowed(name, owner):
    return (isinstance(name, str) and MODEL_ID.fullmatch(name)
            and isinstance(owner, str) and MODEL_ID.fullmatch(owner)
            and not re.search(r"gpt|codex|openai", name + " " + owner, re.I))


def choices(values, field):
    if not isinstance(values, list):
        return set()
    items = (v.get(field) if isinstance(v, dict) else v for v in values)
    return {v for v in items if isinstance(v, str)}


def capabilities(item, owner):
    """Use the same catalog fields for local Codex and relay models."""
    levels = choices(item.get("supported_reasoning_levels"), "effort")
    tiers = choices(item.get("additional_speed_tiers"), "id") | choices(item.get("service_tiers"), "id")
    if "priority" in tiers:
        tiers.add("fast")
    default = item.get("default_reasoning_level")
    efforts = [e for e in (*reversed(EFFORTS), "max", "ultra", "persistent") if e in levels]
    return dict(owner=owner, efforts=efforts, default=default if default in efforts else None,
                tiers=[t for t in TIERS if t in tiers])


def catalog(regular, extended):
    # Exact-case intersection prevents conflating names such as DeepSeek-Flash and deepseek-flash.
    if not isinstance(regular.get("data"), list) or not isinstance(extended.get("models"), list):
        raise RelayError("模型目录格式不完整。")
    owners = {}
    for item in regular["data"]:
        name, owner = item.get("id"), item.get("owned_by")
        if name in owners:
            raise RelayError("模型目录中有重复 ID，请重新刷新。")
        owners[name] = owner
    models = {}
    for item in extended["models"]:
        name = item.get("slug")
        owner = owners.get(name)
        if not allowed(name, owner) or item.get("supported_in_api") is False:
            continue
        if name in models:
            raise RelayError("详细目录中有重复 ID，请重新刷新。")
        models[name] = capabilities(item, owner)
    if not models:
        raise RelayError("没有可用的非 GPT 模型，请检查中转目录。")
    return dict(updated=time.time(), models=models)


def preferred(efforts):
    return next((e for e in EFFORTS if e in efforts), None)


def preferred_tier(tiers):
    return "fast" if "fast" in tiers else "default"


def resolve_settings(name, item, effort="auto", tier="auto"):
    if effort == "auto":
        effort = preferred(item["efforts"])
    if tier == "auto":
        tier = preferred_tier(item["tiers"])
    if effort not in item["efforts"]:
        raise RelayError(f"{name} 不支持所选推理强度，可选 {', '.join(item['efforts']) or '未声明'}。")
    if tier != "default" and (tier not in TIERS or tier not in item["tiers"]):
        raise RelayError(f"{name} 未声明 {tier} 档位，请使用 default。")
    return dict(model=name, reasoning=effort, service_tier=tier)


def select(data, name, effort="auto", tier="auto"):
    item = data["models"].get(name)
    if not item or not allowed(name, item["owner"]):
        raise RelayError("中转模型不在允许列表中，已禁止 GPT、Codex 和 OpenAI 来源。请刷新并重新选择。")
    return dict(provider="relay", owner=item["owner"], **resolve_settings(name, item, effort, tier))


def load(*, refresh=False, allow_stale=False):
    cfg = settings()
    secret = cfg.secret
    folder = Path.home() / ".cache" / "swarm-models"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise RelayError("请检查中转缓存目录的归属和权限，目录权限应为 700。")
    scope = hashlib.sha256((cfg.base_url + "\0" + secret).encode()).hexdigest()[:24]
    cache = folder / f"{scope}.json"
    with (folder / "refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = None
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            age = time.time() - data["updated"]
            if data["models"] and all(allowed(n, m["owner"]) and isinstance(m["efforts"], list)
                                      and isinstance(m["tiers"], list) for n, m in data["models"].items()):
                old = data
                if not refresh and 0 <= age < TTL:
                    return data
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        try:
            standard = request(secret, "models")
            extended = request(secret, "models?client_version=cpa")
            data = catalog(standard, extended)
        except (RelayError, TypeError, AttributeError, KeyError) as exc:
            if allow_stale and old:
                return dict(old, stale=True)
            if isinstance(exc, RelayError):
                raise
            raise RelayError("中转目录字段无效，已保留上次缓存。") from None
        tmp = tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False)
        path = Path(tmp.name)
        try:
            with tmp:
                json.dump(data, tmp, ensure_ascii=False, sort_keys=True)
            path.replace(cache)
        finally:
            path.unlink(missing_ok=True)
        return data


def recheck(role, *, refresh=False):
    updated = select(load(refresh=refresh), role["model"], role["reasoning"], role["service_tier"])
    if any(updated[k] != role.get(k) for k in ("provider", "owner")):
        raise RelayError("中转来源发生变化，需重新预检并确认。")


def ask(role, prompt, *, test=False):
    recheck(role)
    if role["service_tier"] not in ("default", "fast"):
        raise RelayError("直接提问只支持 default 或 fast。")
    payload = {"model": role["model"], "input": prompt, "stream": False, "store": False,
               "reasoning": {"effort": role["reasoning"]}}
    if test:
        payload["max_output_tokens"] = 256
    if role["service_tier"] == "fast":
        payload["service_tier"] = "priority"
    try:
        result = request(settings().secret, "responses", payload)
        messages = result.get("output") or []
        try:
            text = "".join(c.get("text", "") for m in messages if m.get("type") == "message"
                           for c in m.get("content", []) if c.get("type") == "output_text")
        except (TypeError, AttributeError):
            raise RelayError("中转站返回的消息格式无效。") from None
        if result.get("status") != "completed" or not text.strip():
            raise RelayError("未收到完整文本回复。")
        return text.strip()
    except RelayError as exc:
        try:
            recheck(role, refresh=True)
        except RelayError as refresh_error:
            raise RelayError(f"{exc} 重新核对模型失败。{refresh_error}") from None
        raise RelayError(f"{exc} 已刷新目录，未重试或换模型。") from None


def show(data, name, as_json, *, local=False):
    members = data["models"]
    if name and name not in members:
        raise RelayError("未找到该模型。请刷新或核对模型 ID 的大小写。")
    records = []
    for model in sorted([name] if name else members):
        item = members[model]
        records.append({"model": model, **item, "effort": preferred(item["efforts"]),
                        "fast": "fast" in item["tiers"], "service_tier": preferred_tier(item["tiers"])})
    stamp = time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(data["updated"]))
    if data.get("stale"):
        print("刷新失败，仅展示旧缓存，不作为执行依据。", file=sys.stderr)
    if as_json:
        print(json.dumps(dict(updated=stamp, stale=bool(data.get("stale")), models=records),
                         ensure_ascii=False, indent=2))
        return
    source = "本机 Codex" if local else settings().host
    print(f"{source} · {len(records)} 个候选 · {stamp}")
    print("模型 ID | 来源 | 可选 effort | 目录默认 | 优先 effort | 自动速度")
    for r in records:
        print(" | ".join([r["model"], r["owner"], ", ".join(r["efforts"]) or "未声明",
                          r["default"] or "未声明", r["effort"] or "需指定",
                          "fast" if r["fast"] else "default（未声明 Fast）"]))


def register(sub):
    cmd = sub.add_parser("config", help="查看中转配置方式，或创建空白私人配置")
    cmd.add_argument("--init", action="store_true", help="生成空白 config.local.json，不覆盖已有文件")
    cmd.set_defaults(handler=configure)
    for name, label in [("models", "查看缓存，过期自动刷新"), ("refresh", "强制联网更新模型和档位"),
                        ("info", "核对指定模型的能力")]:
        cmd = sub.add_parser(name, help=label)
        cmd.set_defaults(handler=run)
        if name == "models":
            cmd.add_argument("--local", action="store_true", help="只列出本机 Codex 模型，不连接中转站")
        if name == "info":
            cmd.add_argument("model")
        cmd.add_argument("--json", action="store_true")
    for name, label in [("test", "用一条简短请求验证模型"), ("ask", "从标准输入读取问题")]:
        cmd = sub.add_parser(name, help=label)
        cmd.add_argument("model")
        cmd.set_defaults(handler=run)
        cmd.add_argument("--effort", default="auto")
        speed = cmd.add_mutually_exclusive_group()
        speed.add_argument("--fast", action="store_const", const="fast", dest="tier",
                           help="强制要求 Fast，不支持时报错。默认支持即开启")
        speed.add_argument("--no-fast", action="store_const", const="default", dest="tier",
                           help="本次明确使用普通速度")
        cmd.set_defaults(tier="auto")


def run(args):
    call = args.command in ("test", "ask")
    data = load(refresh=args.command == "refresh", allow_stale=not call and args.command != "refresh")
    if not call:
        show(data, getattr(args, "model", None), getattr(args, "json", False))
        return
    role = select(data, args.model, args.effort, args.tier)
    test = args.command == "test"
    prompt = "Reply with only OK." if test else sys.stdin.read().strip()
    if not prompt:
        raise RelayError("请通过标准输入提供问题。")
    print(f"请求 {role['model']} · effort {role['reasoning']} · 速度 {role['service_tier']}",
          file=sys.stderr, flush=True)
    result = ask(role, prompt, test=test)
    if test:
        if result.strip().upper() != "OK":
            raise RelayError("收到文本，但未通过 OK 检查。")
        print("OK")
    else:
        print(result)
