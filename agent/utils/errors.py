"""统一的异常体系。"""


class AgentError(Exception):
    """所有 agent 错误的基类。"""


class ConfigError(AgentError):
    """配置或凭据错误。"""


class LLMError(AgentError):
    """LLM API 调用错误。"""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class ParseError(AgentError):
    """模型输出解析错误。"""


class ToolError(AgentError):
    """工具定义或执行错误。"""


class SafetyError(AgentError):
    """安全策略拒绝执行。"""


class ContextError(AgentError):
    """上下文超出预算且无法压缩。"""

