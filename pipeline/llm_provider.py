"""
LLM Provider 抽象层 — 统一接口调用多种大模型
支持的 Provider：
  - anthropic: Claude 系列（anthropic SDK，支持 ANTHROPIC_BASE_URL 对接 Claude 协议兼容端点）
  - openai: GPT 系列 / 兼容接口（openai SDK，支持自定义 base_url）
  - google: Gemini 系列（google-generativeai SDK，支持 GOOGLE_BASE_URL）
  - deepseek: DeepSeek 系列（openai SDK + 自定义 base_url）
  - siliconflow: 硅基流动（openai SDK + 自定义 base_url，支持文生图）

配置方式：
  环境变量 LLM_PROVIDER 决定使用哪个 provider（默认 anthropic）
  各 provider 的 API Key 和 Base URL 通过环境变量配置

自定义 API 地址（对接第三方协议兼容厂商）：
  - Claude / Anthropic 协议兼容端点：LLM_PROVIDER=anthropic + ANTHROPIC_BASE_URL
  - OpenAI / Codex 协议兼容端点：LLM_PROVIDER=openai + OPENAI_BASE_URL
  - 地址需填到协议根路径，SDK 会自动拼接 /v1/messages 或 /chat/completions
    例：ANTHROPIC_BASE_URL=https://your-gateway.com/v1
        OPENAI_BASE_URL=https://your-gateway.com/v1

用法：
  from llm_provider import get_llm_provider
  provider = get_llm_provider(config)
  response_text = provider.chat(prompt, system_prompt, config)
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()

ROOT = Path(__file__).parent.parent


class LLMProvider:
    """LLM Provider 基类"""

    def chat(self, prompt: str, system_prompt: str, config: dict, max_tokens: int = 8000, stream: bool = False) -> str:
        """
        发送对话请求，返回模型响应文本。

        Args:
            prompt: 用户消息
            system_prompt: 系统消息
            config: 频道配置（包含 ai.model 等）
            max_tokens: 最大生成 token 数
            stream: 是否流式输出（暂未实现终端流式，保留接口）

        Returns:
            模型响应的纯文本
        """
        raise NotImplementedError

    def chat_json(self, prompt: str, system_prompt: str, config: dict, max_tokens: int = 8000):
        """
        发送对话请求并解析 JSON 响应。
        自动从响应中提取 JSON 数组或对象。
        """
        response_text = self.chat(prompt, system_prompt, config, max_tokens)
        # 尝试提取 JSON
        try:
            # 直接解析
            return json.loads(response_text)
        except json.JSONDecodeError:
            pass

        # 提取 JSON 数组
        start = response_text.find("[")
        end = response_text.rfind("]") + 1
        if start >= 0 and end > start:
            try:
                return json.loads(response_text[start:end])
            except json.JSONDecodeError:
                pass

        # 提取 JSON 对象
        start = response_text.find("{")
        end = response_text.rfind("}") + 1
        if start >= 0 and end > start:
            try:
                return json.loads(response_text[start:end])
            except json.JSONDecodeError:
                pass

        raise ValueError(f"无法从模型响应中解析 JSON，响应前 500 字符：{response_text[:500]}")


class AnthropicProvider(LLMProvider):
    """
    Claude 系列（anthropic SDK）
    支持 ANTHROPIC_BASE_URL 对接 Claude 协议兼容端点（第三方网关/聚合平台）。
    """

    def chat(self, prompt: str, system_prompt: str, config: dict, max_tokens: int = 8000, stream: bool = False) -> str:
        import anthropic

        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise KeyError("ANTHROPIC_API_KEY 未配置，请在设置中填入")

        base_url = os.environ.get("ANTHROPIC_BASE_URL", "").strip() or None
        client_kwargs = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url

        client = anthropic.Anthropic(**client_kwargs)
        model = config.get("ai", {}).get("model", "claude-opus-4-6")

        with client.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": prompt}],
        ) as msg_stream:
            response = msg_stream.get_final_message()

        return response.content[0].text


class OpenAICompatibleProvider(LLMProvider):
    """
    OpenAI 兼容接口 — 支持 GPT / DeepSeek / 其他兼容模型
    通过 OPENAI_API_KEY + OPENAI_BASE_URL 环境变量配置
    """

    def __init__(self, provider_name: str = "openai"):
        self.provider_name = provider_name

    def _get_credentials(self) -> tuple[str, str]:
        """返回 (api_key, base_url)"""
        if self.provider_name == "deepseek":
            api_key = os.environ.get("DEEPSEEK_API_KEY", "")
            base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
            if not api_key:
                raise KeyError("DEEPSEEK_API_KEY 未配置，请在设置中填入")
            return api_key, base_url
        elif self.provider_name == "siliconflow":
            api_key = os.environ.get("SILICONFLOW_API_KEY", "")
            base_url = os.environ.get("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1")
            if not api_key:
                raise KeyError("SILICONFLOW_API_KEY 未配置，请在设置中填入")
            return api_key, base_url
        else:
            # openai 或其他兼容接口
            api_key = os.environ.get("OPENAI_API_KEY", "")
            base_url = os.environ.get("OPENAI_BASE_URL", "") or None
            if not api_key:
                raise KeyError("OPENAI_API_KEY 未配置，请在设置中填入")
            return api_key, base_url

    def chat(self, prompt: str, system_prompt: str, config: dict, max_tokens: int = 8000, stream: bool = False) -> str:
        import openai

        api_key, base_url = self._get_credentials()
        model = config.get("ai", {}).get("model", "")

        # 如果 model 仍然是 claude 开头，说明用户切换了 provider 但 model 没改，用默认值
        if model.startswith("claude"):
            if self.provider_name == "deepseek":
                model = "deepseek-chat"
            elif self.provider_name == "siliconflow":
                model = "deepseek-ai/DeepSeek-V3"
            else:
                model = "gpt-4o"

        client = openai.OpenAI(api_key=api_key, base_url=base_url)

        response = client.chat.completions.create(
            model=model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        )

        return response.choices[0].message.content


class GoogleProvider(LLMProvider):
    """Google Gemini 系列（google-generativeai SDK）"""

    def chat(self, prompt: str, system_prompt: str, config: dict, max_tokens: int = 8000, stream: bool = False) -> str:
        try:
            import google.generativeai as genai
        except ImportError:
            raise ImportError("请安装 google-generativeai: pip install google-generativeai")

        api_key = os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            raise KeyError("GOOGLE_API_KEY 未配置，请在设置中填入")

        # 支持自定义端点（Google AI / Gemini 协议兼容服务）
        # google-generativeai 的 api_endpoint 不含协议头，如 "my-gateway.com"
        base_url = os.environ.get("GOOGLE_BASE_URL", "").strip()
        if base_url:
            endpoint = base_url.replace("https://", "").replace("http://", "").rstrip("/")
            genai.configure(api_key=api_key, client_options={"api_endpoint": endpoint})
        else:
            genai.configure(api_key=api_key)
        model = config.get("ai", {}).get("model", "gemini-2.0-flash")

        # 如果 model 是 claude 开头，用默认 Gemini 模型
        if model.startswith("claude") or model.startswith("gpt") or model.startswith("deepseek"):
            model = "gemini-2.0-flash"

        generation_config = genai.GenerationConfig(
            max_output_tokens=max_tokens,
            temperature=0.8,
        )

        client = genai.GenerativeModel(
            model_name=model,
            system_instruction=system_prompt,
            generation_config=generation_config,
        )

        response = client.generate_content(prompt)
        return response.text


def get_llm_provider(config: dict = None) -> LLMProvider:
    """
    根据 LLM_PROVIDER 环境变量返回对应的 LLM Provider 实例。
    默认使用 anthropic（保持向后兼容）。

    支持: anthropic / openai / deepseek / siliconflow / google
    """
    provider_name = os.environ.get("LLM_PROVIDER", "anthropic").lower().strip()

    mapping = {
        "anthropic": AnthropicProvider,
        "openai": OpenAICompatibleProvider,
        "deepseek": lambda: OpenAICompatibleProvider("deepseek"),
        "siliconflow": lambda: OpenAICompatibleProvider("siliconflow"),
        "google": GoogleProvider,
        # custom: 自定义 OpenAI 兼容端点（Codex / 第三方网关 / 聚合平台）
        # 与 openai 行为一致，仅作为语义标签，方便配置界面区分
        "custom": lambda: OpenAICompatibleProvider("openai"),
    }

    if provider_name not in mapping:
        raise ValueError(
            f"未知 LLM_PROVIDER: {provider_name}，"
            f"支持: {list(mapping.keys())}"
        )

    factory = mapping[provider_name]
    if callable(factory) and not isinstance(factory, type):
        return factory()
    return factory()


def get_llm_provider_for_config(config: dict) -> LLMProvider:
    """
    根据 config.yaml 中的 ai.provider 字段返回 Provider。
    如果未设置 ai.provider，则回退到环境变量 LLM_PROVIDER。
    """
    cfg_provider = config.get("ai", {}).get("provider", "")
    if cfg_provider:
        os.environ.setdefault("LLM_PROVIDER", cfg_provider)
    return get_llm_provider(config)
