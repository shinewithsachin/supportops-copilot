"""A deterministic, rule-based chat model with tool calling.

It lets the whole product (UI, API, graph, tools, evals, CI) run with no API key and no cost,
and makes tests deterministic. Swap to a real provider with LLM_PROVIDER=google_genai.
"""

from __future__ import annotations

import itertools
import re
import uuid
from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

ORDER_RE = re.compile(r"\b([A-Za-z]{2,4}-\d{3,6})\b")
LAST4_RE = re.compile(r"(?<![\w-])(\d{4})(?![\w-])")
REFUND_WORDS = (
    "refund",
    "cracked",
    "broken",
    "damaged",
    "damage",
    "wrong item",
    "money back",
    "toota",
    "tuta",
    "return",
)
ESCALATE_WORDS = (
    "human",
    "manager",
    "real person",
    "complaint",
    "angry",
    "worst",
    "fraud",
    "bulk",
    "corporate",
    "wholesale",
    "talk to someone",
    "call me",
)
ORDER_WORDS = (
    "where is",
    "status",
    "track",
    "kab aayega",
    "kab aaega",
    "delivery",
    "shipped",
    "order",
)
YES_WORDS = ("yes", "yeah", "haan", "sent", "shared", "bhej", "done")
NEGATIONS = (" no ", " not ", "n't", "nahi", "nahin")
GREETINGS = {"hi", "hello", "hey", "namaste", "hii", "helo"}
WORD_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "the",
    "a",
    "an",
    "is",
    "are",
    "do",
    "does",
    "i",
    "my",
    "me",
    "you",
    "your",
    "to",
    "of",
    "for",
    "on",
    "in",
    "it",
    "can",
    "how",
    "what",
    "when",
    "and",
    "or",
    "with",
    "this",
    "that",
    "be",
    "we",
    "our",
    "us",
    "ki",
    "ka",
    "ke",
    "hai",
    "kya",
    "use",
}


GENERAL_QUESTION_STARTS = (
    "how ",
    "what ",
    "when ",
    "which ",
    "is ",
    "are ",
    "can ",
    "do ",
    "does ",
    "will ",
    "kitne ",
    "kitna ",
)


def _stem(word: str) -> str:
    for suffix in ("ing", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> list[str]:
    return [_stem(w) for w in WORD_RE.findall(text.lower()) if w not in STOPWORDS]


def _text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return " ".join(
        part.get("text", "") if isinstance(part, dict) else str(part) for part in content
    )


def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class ScriptedChatModel(BaseChatModel):
    tool_names: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> ScriptedChatModel:
        names = [convert_to_openai_tool(t)["function"]["name"] for t in tools]
        return self.model_copy(update={"tool_names": names})

    # --- decision logic -------------------------------------------------------------
    def _call(self, name: str, args: dict[str, Any]) -> AIMessage:
        if name not in self.tool_names:
            return AIMessage(content="Sorry, I can't help with that right now.")
        return AIMessage(
            content="",
            tool_calls=[{"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}"}],
        )

    @staticmethod
    def _best_passage(content: str, question: str) -> tuple[str, str] | None:
        """Pick the paragraph (across all retrieved chunks) that best overlaps the question."""
        q_tokens = _tokens(question)
        wanted, q_bigrams = set(q_tokens), set(itertools.pairwise(q_tokens))
        best: tuple[tuple[int, int, int], str, str] | None = None
        for rank, block in enumerate(content.split("\n\n-----\n\n")):
            header, _, body = block.partition("\n")
            title = re.sub(r"^\[\d+\]\s*", "", header).strip()
            for paragraph in body.split("\n\n"):
                lines = [ln for ln in paragraph.splitlines() if ln.strip()]
                text = " ".join(ln.lstrip("#- ").strip() for ln in lines)
                prose = " ".join(ln.lstrip("- ").strip() for ln in lines if not ln.startswith("#"))
                p_tokens = _tokens(text)
                overlap = wanted & set(p_tokens)
                if not prose or not overlap:
                    continue
                phrase_hits = len(q_bigrams & set(itertools.pairwise(p_tokens)))
                # Rank by matched words + matched phrases, then by informativeness, then rank.
                key = (len(overlap) + phrase_hits, sum(len(w) for w in overlap), -rank)
                if best is None or key > best[0]:
                    best = (key, title, prose)
        return (best[1], best[2]) if best else None

    def _after_tool(self, tool_msg: ToolMessage, question: str) -> AIMessage:
        content = _text(tool_msg)
        if tool_msg.name == "search_knowledge_base":
            passage = None
            if not content.startswith("No relevant information"):
                passage = self._best_passage(content, question)
            if passage is None:
                return AIMessage(
                    content="I'm not sure about that one. Would you like me to connect you "
                    "with our team?"
                )
            title, snippet = passage
            if len(snippet) > 420:
                snippet = snippet[:420].rsplit(" ", 1)[0] + "..."
            return AIMessage(content=f"{snippet} (Source: {title})")
        if content.startswith("Verification failed"):
            return AIMessage(
                content="I couldn't find an order with those details. Could you re-check the "
                "order number and the last 4 digits of the phone number used at checkout?"
            )
        if content.startswith("Refund not created yet"):
            return AIMessage(
                content="As per our policy, please share the unboxing video on WhatsApp first "
                "and let me know once it's sent."
            )
        return AIMessage(content=content)

    def _decide(self, messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        human_texts = [_text(m) for m in messages if isinstance(m, HumanMessage)][-4:]
        if isinstance(last, ToolMessage):
            return self._after_tool(last, human_texts[-1] if human_texts else "")

        latest = human_texts[-1] if human_texts else ""
        lower = latest.lower()
        recent = " ".join(human_texts).lower()
        tool_history = {m.name for m in messages if isinstance(m, ToolMessage)}

        order_no = next(
            (m.group(1).upper() for t in reversed(human_texts) for m in [ORDER_RE.search(t)] if m),
            None,
        )
        last4 = next(
            (m.group(1) for t in reversed(human_texts) for m in [LAST4_RE.search(t)] if m), None
        )
        masked = re.search(r"\[phone ending (\d{4})\]", recent)
        if not last4 and masked:
            last4 = masked.group(1)

        if lower.strip(" !.?") in GREETINGS:
            return AIMessage(
                content="Hi! I can help with product questions, order status, shipping and "
                "refunds. What do you need help with?"
            )

        if any(w in lower for w in ESCALATE_WORDS):
            return self._call(
                "escalate_to_human",
                {
                    "subject": latest[:80],
                    "summary": f"Customer wrote: {latest[:400]}",
                    "priority": "high"
                    if any(w in lower for w in ("angry", "worst", "fraud"))
                    else "normal",
                },
            )

        # "How long does a refund take?" is a policy question, not a refund request.
        general_question = lower.lstrip().startswith(GENERAL_QUESTION_STARTS) and not order_no
        refund_intent = (
            any(w in recent for w in REFUND_WORDS)
            and "request_refund" not in tool_history
            and not general_question
        )
        if refund_intent:
            if not order_no or not last4:
                return AIMessage(
                    content="I'm sorry to hear that. To start a refund, please share your order "
                    "number and the last 4 digits of the phone number used at checkout."
                )
            video_mentioned = "video" in recent or any(w in lower for w in YES_WORDS)
            negated = any(n in f" {lower} " for n in NEGATIONS)
            confirmed = video_mentioned and not negated and any(w in recent for w in YES_WORDS)
            if not video_mentioned:
                return AIMessage(
                    content="Thanks. Our policy needs an unboxing video for damage claims. Have "
                    "you shared it with us on WhatsApp?"
                )
            if not confirmed:
                return AIMessage(
                    content="Please share the unboxing video on WhatsApp and tell me once it's "
                    "sent, then I'll raise the refund request."
                )
            reason = next(
                (t for t in human_texts if any(w in t.lower() for w in REFUND_WORDS)), latest
            )
            return self._call(
                "request_refund",
                {
                    "order_number": order_no,
                    "phone_last4": last4,
                    "reason": reason[:300],
                    "video_confirmed": True,
                },
            )

        order_intent = order_no is not None or any(w in lower for w in ORDER_WORDS[:5])
        if order_intent and "get_order_status" not in tool_history:
            if not order_no:
                return AIMessage(content="Sure! Please share your order number (like RC-1042).")
            if not last4:
                return AIMessage(
                    content=f"Thanks! To verify, please share the last 4 digits of the phone "
                    f"number used for order {order_no}."
                )
            return self._call("get_order_status", {"order_number": order_no, "phone_last4": last4})

        return self._call("search_knowledge_base", {"query": latest[:300]})

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        message = self._decide(messages)
        prompt_tokens = sum(_approx_tokens(_text(m)) for m in messages)
        output_tokens = _approx_tokens(_text(message)) if message.content else 12
        message.usage_metadata = {
            "input_tokens": prompt_tokens,
            "output_tokens": output_tokens,
            "total_tokens": prompt_tokens + output_tokens,
        }
        message.response_metadata = {"model_name": "scripted"}
        return ChatResult(generations=[ChatGeneration(message=message)])
