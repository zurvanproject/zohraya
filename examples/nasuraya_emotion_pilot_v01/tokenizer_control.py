"""Reproduce the Persian-tokenization control independently of the pilot."""
import json

import memory_adapter as memory
from jiuwen_memory.api import Context, Scope, assemble_runtime, internal_context
from jiuwen_memory.common.security.authentication.authentication_impl.dev_authenticator import DevAuthenticator
from jiuwen_memory.common.tokenizer.tokenizer_impl.whitespace_tokenizer import WhitespaceTokenizer


def run():
    query = "اسم گلدان داستان آزمایشی"
    scope = Scope(org="synthetic-tokenizer-control", user="synthetic-user")
    security = internal_context(DevAuthenticator(actor=scope))
    memory._register_tokenizer()
    result = {"synthetic": True, "query": query, "jiuwen_version": memory._package_version(), "cases": {}}
    for name, config, tokens in [
        ("upstream_default", {"globals": {"log_level": "ERROR"}}, WhitespaceTokenizer().tokenize(query)),
        ("unicode_extension", {"globals": {"log_level": "ERROR"}, "tokenizer": {"default": {"target": memory.TOKENIZER_NAME}}}, memory.unicode_tokens(query)),
    ]:
        runtime = assemble_runtime(config=config)
        try:
            runtime.api.add("اسم گلدان داستان آزمایشی سپیدار است.", scope, security=security)
            recalled = runtime.api.search(query, Context(scope=scope), security=security, top_k=3)
            result["cases"][name] = {"tokens": tokens, "hits": len(recalled.items), "contents": [i.content for i in recalled.items]}
        finally:
            runtime.close()
    return result


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
