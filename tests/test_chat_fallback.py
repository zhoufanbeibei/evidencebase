from unittest.mock import Mock

import httpx
import pytest
from openai import APIStatusError

from evidencebase.generation import QwenChatProvider


def failure(status, code):
    response = httpx.Response(status, request=httpx.Request("POST", "https://example.org"))
    return APIStatusError(code, response=response, body={"code": code})


@pytest.mark.parametrize("status,code", [(429, "insufficient_quota"), (404, "ModelNotFound"),
                                         (400, "FreeTierOnly"), (503, "Unavailable")])
def test_fallback_only_after_failure(status, code):
    client = Mock()
    answer = Mock()
    answer.choices = [Mock()]
    answer.choices[0].message.content = "ok"
    create = client.chat.completions.create
    create.side_effect = [failure(status, code), answer]
    provider = QwenChatProvider(client, "qwen4-max", "glm-5.4")
    assert provider.complete("system", "question") == "ok"
    assert [call.kwargs["model"] for call in create.call_args_list] == ["qwen4-max", "glm-5.4"]
    assert create.call_args_list[0].kwargs["messages"] == create.call_args_list[1].kwargs["messages"]


@pytest.mark.parametrize("status,code", [(400, "Arrearage"), (401, "InvalidApiKey"),
                                         (400, "InvalidParameter"), (403, "DataInspectionFailed")])
def test_account_and_request_errors_stop(status, code):
    client = Mock()
    client.chat.completions.create.side_effect = failure(status, code)
    with pytest.raises(APIStatusError):
        QwenChatProvider(client, "qwen4-max", "glm-5.4").complete("s", "q")
    assert client.chat.completions.create.call_count == 1


def test_no_third_model():
    client = Mock()
    client.chat.completions.create.side_effect = failure(429, "insufficient_quota")
    with pytest.raises(APIStatusError):
        QwenChatProvider(client, "qwen4-max", "glm-5.4").complete("s", "q")
    assert client.chat.completions.create.call_count == 2
